import logging

import prometheus_client
from fastapi import BackgroundTasks

from api.auth import APIKeyLevel
from api.models import HtmlDocumentResponse, JatsDocumentResponse, MarkdownDocumentResponse
from api.services.cache import EXPORT_CACHE, EXPORT_STATE_CACHE
from api.services.cache.CacheInterface import ExportState, ExportType
from api.services.export import html_export, jats_export, md_export, pdf_export, zip_export

logger = logging.getLogger(__name__)

FAILED_ASYNC_EXPORTS = prometheus_client.Counter(
    "failed_async_exports", "Number of failed async exports", labelnames=["export_type"]
)


async def _export_and_write_jats(path: str, api_key_level: APIKeyLevel):
    try:
        await jats_export(path, api_key_level)
        await EXPORT_STATE_CACHE.set(path, [api_key_level], ExportType.JATS, ExportState.COMPLETE.value)
        logger.info(f"JATS exported and written to {path}")
    except Exception as e:
        await EXPORT_STATE_CACHE.set(path, [api_key_level], ExportType.JATS, ExportState.FAILED.value)
        FAILED_ASYNC_EXPORTS.labels(export_type=ExportType.JATS.value).inc()
        logger.error(f"An error occurred while exporting JATS: {e}")


async def jats_export_async(path: str, api_key_level: APIKeyLevel, bt: BackgroundTasks) -> JatsDocumentResponse | None:
    cached_jats = await EXPORT_CACHE.get(path, api_key_level, ExportType.JATS)
    if cached_jats:
        return JatsDocumentResponse(jats=cached_jats)
    state = await EXPORT_STATE_CACHE.get(path, api_key_level, ExportType.JATS)
    if state == ExportState.RUNNING.value:
        return None
    await EXPORT_STATE_CACHE.set(path, [api_key_level], ExportType.JATS, ExportState.RUNNING.value)
    bt.add_task(_export_and_write_jats, path, api_key_level)
    return None


async def _export_and_write_html(path: str, api_key_level: APIKeyLevel, include_edit_links: bool = False):
    export_type = ExportType.HTML_EDIT_LINKS if include_edit_links else ExportType.HTML
    try:
        await html_export(path, api_key_level, include_edit_links)
        await EXPORT_STATE_CACHE.set(path, [api_key_level], export_type, ExportState.COMPLETE.value)
        logger.info(f"HTML exported and written to {path}")
    except Exception as e:
        await EXPORT_STATE_CACHE.set(path, [api_key_level], export_type, ExportState.FAILED.value)
        FAILED_ASYNC_EXPORTS.labels(export_type=export_type.value).inc()
        logger.error(f"An error occurred while exporting HTML: {e}")
        return


async def html_export_async(
    path: str, api_key_level: APIKeyLevel, bt: BackgroundTasks, include_edit_links: bool = False
) -> HtmlDocumentResponse | None:
    export_type = ExportType.HTML_EDIT_LINKS if include_edit_links else ExportType.HTML
    cached_html = await EXPORT_CACHE.get_html(path, api_key_level, include_edit_links)
    if cached_html:
        return HtmlDocumentResponse(**cached_html)
    state = await EXPORT_STATE_CACHE.get(path, api_key_level, export_type)
    if state == ExportState.RUNNING.value:
        return None
    else:
        await EXPORT_STATE_CACHE.set(path, [api_key_level], export_type, ExportState.RUNNING.value)
        bt.add_task(_export_and_write_html, path, api_key_level, include_edit_links)
        return None


async def _export_and_write_md(path: str, api_key_level: APIKeyLevel, include_edit_links: bool = False):
    export_type = ExportType.MD_EDIT_LINKS if include_edit_links else ExportType.MD
    try:
        await md_export(path, api_key_level, include_edit_links)
        await EXPORT_STATE_CACHE.set(path, [api_key_level], export_type, ExportState.COMPLETE.value)
        logger.info(f"Markdown exported and written to {path}")
    except Exception as e:
        await EXPORT_STATE_CACHE.set(path, [api_key_level], export_type, ExportState.FAILED.value)
        FAILED_ASYNC_EXPORTS.labels(export_type=export_type.value).inc()
        logger.error(f"An error occurred while exporting Markdown: {e}")


async def md_export_async(
    path: str, api_key_level: APIKeyLevel, bt: BackgroundTasks, include_edit_links: bool = False
) -> MarkdownDocumentResponse | None:
    export_type = ExportType.MD_EDIT_LINKS if include_edit_links else ExportType.MD
    cached_md = await EXPORT_CACHE.get_md(path, api_key_level, include_edit_links)
    if cached_md:
        return MarkdownDocumentResponse(md=cached_md)
    state = await EXPORT_STATE_CACHE.get(path, api_key_level, export_type)
    if state == ExportState.RUNNING.value:
        return None
    await EXPORT_STATE_CACHE.set(path, [api_key_level], export_type, ExportState.RUNNING.value)
    bt.add_task(_export_and_write_md, path, api_key_level, include_edit_links)
    return None


async def _export_and_write_pdf(path: str, api_key_level: APIKeyLevel):
    try:
        await pdf_export(path, api_key_level)
        await EXPORT_STATE_CACHE.set(path, [api_key_level], ExportType.PDF, ExportState.COMPLETE.value)
        logger.info(f"PDF exported and written to {path}")
    except Exception as e:
        await EXPORT_STATE_CACHE.set(path, [api_key_level], ExportType.PDF, ExportState.FAILED.value)
        FAILED_ASYNC_EXPORTS.labels(export_type=ExportType.PDF.value).inc()
        logger.error(f"An error occurred while exporting PDF: {e}")


async def pdf_export_async(path: str, api_key_level: APIKeyLevel, bt: BackgroundTasks) -> tuple[bytes, str] | None:
    cached_pdf = await EXPORT_CACHE.get_pdf(path, api_key_level)
    if cached_pdf is not None:
        return cached_pdf
    state = await EXPORT_STATE_CACHE.get(path, api_key_level, ExportType.PDF)
    if state == ExportState.RUNNING.value:
        return None
    await EXPORT_STATE_CACHE.set(path, [api_key_level], ExportType.PDF, ExportState.RUNNING.value)
    bt.add_task(_export_and_write_pdf, path, api_key_level)
    return None


async def _export_and_write_zip(path: str, api_key_level: APIKeyLevel):
    try:
        await zip_export(path, api_key_level)
        await EXPORT_STATE_CACHE.set(path, [api_key_level], ExportType.ZIP, ExportState.COMPLETE.value)
        logger.info(f"ZIP exported and written to {path}")
    except Exception as e:
        await EXPORT_STATE_CACHE.set(path, [api_key_level], ExportType.ZIP, ExportState.FAILED.value)
        FAILED_ASYNC_EXPORTS.labels(export_type=ExportType.ZIP.value).inc()
        logger.error(f"An error occurred while exporting ZIP: {e}")


async def zip_export_async(path: str, api_key_level: APIKeyLevel, bt: BackgroundTasks) -> tuple[bytes, str] | None:
    cached_zip = await EXPORT_CACHE.get_zip(path, api_key_level)
    if cached_zip is not None:
        return cached_zip
    state = await EXPORT_STATE_CACHE.get(path, api_key_level, ExportType.ZIP)
    if state == ExportState.RUNNING.value:
        return None
    await EXPORT_STATE_CACHE.set(path, [api_key_level], ExportType.ZIP, ExportState.RUNNING.value)
    bt.add_task(_export_and_write_zip, path, api_key_level)
    return None


async def async_export_status(path: str, api_key_level: APIKeyLevel, export_type: ExportType) -> ExportState | None:
    state = await EXPORT_STATE_CACHE.get(path, api_key_level, export_type)
    if not state:
        return None
    estate = ExportState(state)
    return estate
