import asyncio
import logging
from typing import Any

from fastapi import HTTPException
from jats_classes import Front, JATSClassInterface
from jats_exporters import HtmlExporter, JatsExporter, MarkdownExporter, PdfExporter
from jats_storage_adapters.errors import (
    DuplicateException,
    PathNotFoundExpection,
)
from jats_storage_adapters.interface import GetJATSDocumentOptions, StorageAdapter

from api.auth import APIKeyLevel
from api.models import (
    DEFAULT_PDF_VARIANT,
    HtmlDocumentPartialResponse,
    JatsDocumentResponse,
    MarkdownDocumentResponse,
    PdfVariantEnum,
)
from api.services.cache import PARTIAL_EXPORT_CACHE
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

logger = logging.getLogger(__name__)


async def __load_document_part(
    path: str, sub_path: str, options: GetJATSDocumentOptions | None = None, adapter: StorageAdapter | None = None
) -> tuple[JATSClassInterface, Front, int, dict[str, Any]]:
    try:
        adapter = adapter or get_adapter_instance()
        return await asyncio.to_thread(adapter.get_jats_document_part, path, sub_path, options)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=f"Bad request: {e}")
    except PathNotFoundExpection as e:
        raise HTTPException(status_code=404, detail=f"Document not found: {e}")
    except DuplicateException as e:
        raise HTTPException(status_code=409, detail=f"More than one document found for {e}")
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error loading document: {e}")


async def jats_export(path: str, api_key_level: APIKeyLevel, sub_path: str):
    cached = await PARTIAL_EXPORT_CACHE.get(path, api_key_level, ExportType.JATS, sub_path)
    if cached is not None:
        return JatsDocumentResponse(jats=cached)
    document_part, _, _, fetch_meta = await __load_document_part(
        path, sub_path, build_get_jats_document_options(api_key_level)
    )
    jats = await asyncio.to_thread(JATS_EXPORTER.export_partial, document_part)
    await PARTIAL_EXPORT_CACHE.set(
        path, get_audience_api_key_levels(api_key_level, fetch_meta), ExportType.JATS, jats, sub_path
    )
    return JatsDocumentResponse(jats=jats)


async def html_export(path: str, api_key_level: APIKeyLevel, sub_path: str, include_edit_links: bool = False):
    cached = await PARTIAL_EXPORT_CACHE.get_html(path, api_key_level, include_edit_links, sub_path)
    if cached is not None:
        return HtmlDocumentPartialResponse(html=cached["content"])
    document_part, _, extra_level, fetch_meta = await __load_document_part(
        path, sub_path, build_get_jats_document_options(api_key_level, include_edit_links)
    )
    delete_dguv_hint(document_part, api_key_level)
    html_content = await asyncio.to_thread(HTML_EXPORTER.export_partial, document_part, extra_level)
    await PARTIAL_EXPORT_CACHE.set_html(
        path,
        get_audience_api_key_levels(api_key_level, fetch_meta),
        include_edit_links,
        "",
        "",
        "",
        html_content,
        sub_path,
    )
    return HtmlDocumentPartialResponse(html=html_content)


async def md_export(path: str, api_key_level: APIKeyLevel, sub_path: str, include_edit_links: bool = False):
    cached = await PARTIAL_EXPORT_CACHE.get_md(path, api_key_level, include_edit_links, sub_path)
    if cached is not None:
        return MarkdownDocumentResponse(md=cached)
    document_part, _, extra_level, fetch_meta = await __load_document_part(
        path, sub_path, build_get_jats_document_options(api_key_level, include_edit_links)
    )
    delete_dguv_hint(document_part, api_key_level)
    md_content = await asyncio.to_thread(MARKDOWN_EXPORTER.export_partial, document_part, extra_level)
    await PARTIAL_EXPORT_CACHE.set_md(
        path, get_audience_api_key_levels(api_key_level, fetch_meta), include_edit_links, md_content, sub_path
    )
    return MarkdownDocumentResponse(md=md_content)


async def pdf_export(
    path: str, api_key_level: APIKeyLevel, sub_path: str, pdf_variant: PdfVariantEnum = DEFAULT_PDF_VARIANT
):
    if pdf_variant == DEFAULT_PDF_VARIANT:
        cached = await PARTIAL_EXPORT_CACHE.get_pdf(path, api_key_level, sub_path)
        if cached is not None:
            return cached
    adapter = get_adapter_instance()
    document_part, front, extra_level, fetch_meta = await __load_document_part(
        path, sub_path, build_get_jats_document_options(api_key_level), adapter=adapter
    )
    delete_dguv_hint(document_part, api_key_level)
    media_downloader = get_media_downloader(adapter)
    await asyncio.to_thread(document_part.replace_media_links, pdf_replace_media_links_callback, media_downloader)
    pdf_content, filename = await asyncio.to_thread(
        PDF_EXPORTER.export_partial,
        document_part,
        front,
        pdf_variant.value,
        adapter.get_own_webcode_url(front.webcode),
        extra_level,
    )
    if pdf_variant == DEFAULT_PDF_VARIANT:
        await PARTIAL_EXPORT_CACHE.set_pdf(
            path, get_audience_api_key_levels(api_key_level, fetch_meta), pdf_content, filename, sub_path
        )
    return pdf_content, filename
