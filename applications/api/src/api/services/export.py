import asyncio
import copy
import logging
import pathlib
from typing import Any
from urllib.parse import parse_qs, urlparse

from fastapi import HTTPException
from jats_classes import Front, JATSDocument
from jats_exporters import HtmlExporter, JatsExporter, MarkdownExporter, PdfExporter, ZipExporter
from jats_storage_adapters.errors import (
    DuplicateException,
    PathNotFoundExpection,
)
from jats_storage_adapters.interface import GetJATSDocumentOptions, StorageAdapter
from lxml import etree
from prometheus_client import Histogram, Summary

from api.auth import APIKeyLevel
from api.models import (
    DEFAULT_PDF_VARIANT,
    HtmlDocumentResponse,
    JatsDocumentResponse,
    MarkdownDocumentResponse,
    MetadataResponse,
    PdfVariantEnum,
)
from api.services.cache import EXPORT_CACHE
from api.services.cache.CacheInterface import ExportType
from api.services.common import (
    build_get_jats_document_options,
    delete_dguv_hint,
    get_adapter_instance,
    get_audience_api_key_levels,
    get_media_downloader,
    pdf_replace_media_links_callback,
)

JATS_EXPORTER = JatsExporter()
HTML_EXPORTER = HtmlExporter()
MARKDOWN_EXPORTER = MarkdownExporter()
PDF_EXPORTER = PdfExporter()
ZIP_EXPORTER = ZipExporter()

logger = logging.getLogger(__name__)


async def __load_document(
    path: str, options: GetJATSDocumentOptions | None = None, adapter: StorageAdapter | None = None
) -> tuple[JATSDocument, dict[str, Any]]:
    try:
        adapter = adapter or get_adapter_instance()
        return await asyncio.to_thread(adapter.get_jats_document, path, options)
    except PathNotFoundExpection as e:
        raise HTTPException(status_code=404, detail=f"Document not found: {e}")
    except DuplicateException as e:
        raise HTTPException(status_code=409, detail=f"More than one document found for {e}")
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error loading document: {e}")


async def __load_metadata(path: str, adapter: StorageAdapter | None = None) -> Front:
    try:
        adapter = adapter or get_adapter_instance()
        return await asyncio.to_thread(adapter.get_metadata, path)
    except PathNotFoundExpection as e:
        raise HTTPException(status_code=404, detail=f"Document not found: {e}")
    except DuplicateException as e:
        raise HTTPException(status_code=409, detail=f"More than one document found for {e}")
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error loading document: {e}")


async def __load_structure_tree(path: str, adapter: StorageAdapter | None = None) -> list[dict]:
    try:
        adapter = adapter or get_adapter_instance()
        return await asyncio.to_thread(adapter.get_structure_tree, path)
    except PathNotFoundExpection as e:
        raise HTTPException(status_code=404, detail=f"Document not found: {e}")
    except DuplicateException as e:
        raise HTTPException(status_code=409, detail=f"More than one document found for {e}")
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error loading document: {e}")


def _crop_structure_tree(tree_entries: list[dict], max_level: int | None, current_level: int = 1) -> list[dict]:
    if max_level is None:
        return tree_entries
    if current_level > max_level:
        return []
    return [
        {
            **entry,
            "children": _crop_structure_tree(entry.get("children", []), max_level, current_level + 1),
        }
        for entry in tree_entries
    ]


async def _replace_related_articles_webcode_with_url(doc: JATSDocument, adapter: StorageAdapter) -> None:
    related_articles_webcode = doc.article.front.related_articles_map
    if related_articles_webcode:
        related_articles_url = {}
        for webcode, title in related_articles_webcode.items():
            try:
                url = adapter.get_public_url_from_path(await asyncio.to_thread(adapter.get_path_from_webcode, webcode))
                related_articles_url[url] = title
            except Exception as e:
                logger.warning(f"Failed to get URL for related article with webcode {webcode}, error: {e}")
                continue
        doc.article.front.related_articles_map = related_articles_url

    related_articles_translations_webcode = doc.article.front.related_articles_translations_map
    if related_articles_translations_webcode:
        related_articles_translations_url = {}
        for webcode, title_lang in related_articles_translations_webcode.items():
            try:
                url = adapter.get_public_url_from_path(await asyncio.to_thread(adapter.get_path_from_webcode, webcode))
                related_articles_translations_url[url] = title_lang
            except Exception as e:
                logger.warning(f"Failed to get URL for related article translation with webcode {webcode}, error: {e}")
                continue
        doc.article.front.related_articles_translations_map = related_articles_translations_url


def _jats_replace_media_links_callback(element: etree.Element, url: str, media: tuple[bytes, str] | None = None) -> str:
    if media is None:
        logger.warning(f"No media content available for URL: {url}")
        return url
    parsed_url = urlparse(url)
    query = parse_qs(parsed_url.query)
    query_filename = query.get("filename", [None])[0]
    if query_filename is not None:
        filename = pathlib.PurePosixPath(query_filename)
    else:
        filename = (pathlib.PurePosixPath(urlparse(url).path).name).replace("\\", "/")
    return f"media/{filename}"


exp_metric = Histogram(
    "jats_export_duration_seconds",
    "Time spent exporting JATS documents",
    labelnames=["export_type"],
    buckets=[0.1, 0.25, 0.5, 1, 2.5, 5, 10, 20, 30, 60],
)

exp_document_metric = Summary(
    "jats_export_document_duration_seconds",
    "Time spent exporting JATS documents per document",
    labelnames=["export_type", "path"],
)


async def jats_export(path: str, api_key_level: APIKeyLevel, link_replacements: dict[str, str] | None = None):
    use_cache = not link_replacements
    cached = await EXPORT_CACHE.get(path, api_key_level, ExportType.JATS) if use_cache else None
    if cached:
        return JatsDocumentResponse(jats=cached)
    with exp_metric.labels("jats").time(), exp_document_metric.labels("jats", path).time():
        document, fetch_meta = await __load_document(
            path, build_get_jats_document_options(api_key_level, link_replacements=link_replacements)
        )
        jats = await asyncio.to_thread(JATS_EXPORTER.export, document)
        if use_cache:
            await EXPORT_CACHE.set(path, get_audience_api_key_levels(api_key_level, fetch_meta), ExportType.JATS, jats)
        return JatsDocumentResponse(jats=jats)


async def html_export(
    path: str,
    api_key_level: APIKeyLevel,
    include_edit_links: bool = False,
    link_replacements: dict[str, str] | None = None,
):
    use_cache = not link_replacements
    cached = await EXPORT_CACHE.get_html(path, api_key_level, include_edit_links) if use_cache else None
    if cached:
        return HtmlDocumentResponse(**cached)
    with exp_metric.labels("html").time(), exp_document_metric.labels("html", path).time():
        document, fetch_meta = await __load_document(
            path, build_get_jats_document_options(api_key_level, include_edit_links, link_replacements)
        )
        delete_dguv_hint(document, api_key_level)
        await _replace_related_articles_webcode_with_url(document, get_adapter_instance())
        try:
            toc, header, metadata, content = await asyncio.to_thread(HTML_EXPORTER.export_parts, document)
        except ValueError as e:
            raise HTTPException(status_code=500, detail=f"HTML export failed: {str(e)}")
        if use_cache:
            await EXPORT_CACHE.set_html(
                path,
                get_audience_api_key_levels(api_key_level, fetch_meta),
                include_edit_links,
                toc,
                header,
                metadata,
                content,
            )
        return HtmlDocumentResponse(toc=toc, header=header, metadata=metadata, content=content)


async def md_export(
    path: str,
    api_key_level: APIKeyLevel,
    include_edit_links: bool = False,
    link_replacements: dict[str, str] | None = None,
):
    use_cache = not link_replacements
    if use_cache:
        if include_edit_links:
            cached = await EXPORT_CACHE.get(path, api_key_level, ExportType.MD_EDIT_LINKS)
        else:
            cached = await EXPORT_CACHE.get(path, api_key_level, ExportType.MD)
        if cached:
            return MarkdownDocumentResponse(md=cached)
    with exp_metric.labels("md").time(), exp_document_metric.labels("md", path).time():
        document, fetch_meta = await __load_document(
            path, build_get_jats_document_options(api_key_level, include_edit_links, link_replacements)
        )
        delete_dguv_hint(document, api_key_level)
        await _replace_related_articles_webcode_with_url(document, get_adapter_instance())
        md_content = await asyncio.to_thread(MARKDOWN_EXPORTER.export, document)
        if use_cache:
            if include_edit_links:
                await EXPORT_CACHE.set(
                    path, get_audience_api_key_levels(api_key_level, fetch_meta), ExportType.MD_EDIT_LINKS, md_content
                )
            else:
                await EXPORT_CACHE.set(
                    path, get_audience_api_key_levels(api_key_level, fetch_meta), ExportType.MD, md_content
                )
        return MarkdownDocumentResponse(md=md_content)


async def pdf_export(
    path: str,
    api_key_level: APIKeyLevel,
    pdf_variant: PdfVariantEnum = DEFAULT_PDF_VARIANT,
    link_replacements: dict[str, str] | None = None,
):
    use_cache = not link_replacements and pdf_variant == DEFAULT_PDF_VARIANT
    if use_cache:
        cached = await EXPORT_CACHE.get_pdf(path, api_key_level)
        if cached is not None:
            return cached
    with exp_metric.labels("pdf").time(), exp_document_metric.labels("pdf", path).time():
        adapter = get_adapter_instance()
        document, fetch_meta = await __load_document(
            path, build_get_jats_document_options(api_key_level, link_replacements=link_replacements), adapter=adapter
        )
        delete_dguv_hint(document, api_key_level)
        media_downloader = get_media_downloader(adapter)
        await asyncio.to_thread(document.replace_media_links, pdf_replace_media_links_callback, media_downloader)
        pdf_content, filename = await asyncio.to_thread(
            PDF_EXPORTER.export,
            document,
            pdf_variant.value,
            adapter.get_own_webcode_url(document.article.front.webcode),
        )
        if use_cache:
            await EXPORT_CACHE.set_pdf(
                path, get_audience_api_key_levels(api_key_level, fetch_meta), pdf_content, filename
            )
        return pdf_content, filename


async def zip_export(path: str, api_key_level: APIKeyLevel, link_replacements: dict[str, str] | None = None):
    use_cache = not link_replacements
    cached = await EXPORT_CACHE.get_zip(path, api_key_level) if use_cache else None
    if cached is not None:
        return cached
    with exp_metric.labels("zip").time(), exp_document_metric.labels("zip", path).time():
        adapter = get_adapter_instance()
        document_for_jats, fetch_meta = await __load_document(
            path, build_get_jats_document_options(api_key_level, link_replacements=link_replacements), adapter=adapter
        )
        document_for_pdf = copy.deepcopy(document_for_jats)
        delete_dguv_hint(document_for_pdf, api_key_level)
        media_downloader = get_media_downloader(adapter)

        media = await asyncio.to_thread(
            document_for_jats.replace_media_links, _jats_replace_media_links_callback, media_downloader
        )
        if media is None:
            logger.warning("Media replacement returned None, defaulting to empty dictionary")
            media = {}

        document_for_html = copy.deepcopy(document_for_jats)
        delete_dguv_hint(document_for_html, api_key_level)
        await _replace_related_articles_webcode_with_url(document_for_html, adapter)

        await asyncio.to_thread(
            document_for_pdf.replace_media_links, pdf_replace_media_links_callback, media_downloader
        )

        metadata = MetadataResponse(metadata=document_for_jats.article.front).model_dump(mode="json")
        zip_content, filename = await asyncio.to_thread(
            ZIP_EXPORTER.export,
            document_for_jats,
            document_for_html,
            document_for_pdf,
            media,
            metadata,
            adapter.get_own_webcode_url(document_for_jats.article.front.webcode),
        )
        if use_cache:
            await EXPORT_CACHE.set_zip(
                path, get_audience_api_key_levels(api_key_level, fetch_meta), zip_content, filename
            )
        return zip_content, filename


async def metadata_export(path: str, api_key_level: APIKeyLevel):
    cached = await EXPORT_CACHE.get_metadata(path, api_key_level)
    if cached is not None:
        return cached
    with exp_metric.labels("metadata").time(), exp_document_metric.labels("metadata", path).time():
        adapter = get_adapter_instance()
        front = await __load_metadata(path, adapter=adapter)
        await EXPORT_CACHE.set_metadata(path, APIKeyLevel.get_all(), front)
        return front


async def structure_tree_export(path: str, api_key_level: APIKeyLevel, max_level: int | None = None):
    cached = await EXPORT_CACHE.get_structure_tree(path, api_key_level)
    if cached is not None:
        return _crop_structure_tree(cached, max_level)
    with exp_metric.labels("structure_tree").time(), exp_document_metric.labels("structure_tree", path).time():
        tree_entries = await __load_structure_tree(path)
        await EXPORT_CACHE.set_structure_tree(path, APIKeyLevel.get_all(), tree_entries)
        return _crop_structure_tree(tree_entries, max_level)
