import asyncio
import base64
import logging
import os
from collections.abc import Callable
from typing import Any
from urllib.parse import parse_qs, urlparse

from fastapi import Depends, HTTPException
from jats_classes import JATSClassInterface, JATSDocument
from jats_storage_adapters.errors import DuplicateException, PathNotFoundExpection
from jats_storage_adapters.interface import AvailableStorageAdapters, GetJATSDocumentOptions, StorageAdapter
from lxml import etree
from shared.media.copyright_restricted import get_copyright_restricted_image

from api.auth import APIKeyLevel, Permission
from api.config import APIConfig, StorageConfig

logger = logging.getLogger(__name__)

STORAGE_ADAPTER = StorageConfig.STORAGE_ADAPTER


def get_adapter_instance() -> StorageAdapter:
    try:
        return AvailableStorageAdapters.create_instance_by_name(STORAGE_ADAPTER)
    except ValueError:
        logger.error("Could not connect to the storage adapter.", exc_info=True)
        raise HTTPException(status_code=500, detail="Could not connect to the storage adapter.")


async def get_path_from_webcode(webcode: str, adapter: StorageAdapter | None = None) -> str:
    try:
        adapter = adapter or get_adapter_instance()
        path = await asyncio.to_thread(adapter.get_path_from_webcode, webcode)
        if not path:
            raise HTTPException(status_code=404, detail=f"Document not found for webcode: {webcode}")
        return path
    except HTTPException:
        raise
    except PathNotFoundExpection:
        raise HTTPException(status_code=404, detail=f"Document not found for webcode: {webcode}")
    except DuplicateException:
        raise HTTPException(status_code=409, detail=f"Multiple documents found for webcode: {webcode}")
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error loading document: {e}")


async def resolve_path(path: str | None = None, webcode: str | None = None) -> str:
    def exists(param: str | None) -> bool:
        if param is not None and param != "":
            return True
        return False

    if exists(path) == exists(webcode):
        raise HTTPException(status_code=422, detail="Exactly one of 'path' or 'webcode' must be provided.")
    if path:
        return path
    if webcode:
        return await get_path_from_webcode(webcode)
    return ""  # unreachable code, but to ensure type checker knows a string is returned


async def ensure_export_allowed(path: str, api_key_level: APIKeyLevel) -> None:
    """Reject exports of articles whose JATS state is not allowed for external API keys.

    The state is fetched live (never cached) because it can change in Plone without going through this API.
    Articles that are not allowed are reported as not found, mirroring how ``/list`` hides them.
    """
    if api_key_level.satisfies(APIKeyLevel.MANAGER_INTERNAL):
        return
    allowed_statuses = APIConfig.API_EXTERNAL_EXPORT_ALLOWED_STATUSES
    not_found = HTTPException(status_code=404, detail=f"Document not found: {path}")
    if not allowed_statuses:
        raise not_found
    adapter = get_adapter_instance()
    try:
        state = await asyncio.to_thread(adapter.get_state, path)
    except PathNotFoundExpection:
        raise not_found
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error checking document status: {e}")
    if state not in allowed_statuses:
        raise not_found


async def resolve_export_path(
    path: str | None = None,
    webcode: str | None = None,
    api_key_level: APIKeyLevel = Depends(Permission.READ.check),
) -> str:
    resolved_path = await resolve_path(path, webcode)
    await ensure_export_allowed(resolved_path, api_key_level)
    return resolved_path


async def resolve_export_path_with_sub_path(
    path: str | None = None,
    webcode: str | None = None,
    sub_path: str = "",
    api_key_level: APIKeyLevel = Depends(Permission.READ.check),
) -> tuple[str, str]:
    resolved_path, resolved_sub_path = await resolve_path_with_sub_path(path, webcode, sub_path)
    await ensure_export_allowed(resolved_path, api_key_level)
    return resolved_path, resolved_sub_path


async def resolve_path_with_sub_path(
    path: str | None = None, webcode: str | None = None, sub_path: str = ""
) -> tuple[str, str]:
    resolved_path = await resolve_path(path, webcode)
    if not sub_path:
        raise HTTPException(status_code=422, detail="Sub-path must be provided and non-empty.")
    return resolved_path, sub_path


def build_get_jats_document_options(
    api_key_level: APIKeyLevel,
    include_edit_links: bool | None = None,
    link_replacements: dict[str, str] | None = None,
) -> GetJATSDocumentOptions:
    return {
        "include_edit_links": include_edit_links,
        "replace_copyright_restricted_images": not api_key_level.satisfies(APIKeyLevel.MANAGER_INTERNAL),
        "link_replacements": link_replacements,
    }


def delete_dguv_hint(jats_class: JATSClassInterface, api_key_level: APIKeyLevel) -> None:
    """Delete the dguv hint from the document if api key level allows."""
    if api_key_level.satisfies(APIKeyLevel.MANAGER_INTERNAL):
        if isinstance(jats_class, JATSDocument):
            jats_class.delete_dguv_hint()


def get_audience_api_key_levels(api_key_level: APIKeyLevel, fetch_metadata: dict[str, Any]) -> list[APIKeyLevel]:
    if not fetch_metadata.get("has_copyright_restricted_images") and not fetch_metadata.get("has_dguv_hint"):
        return [APIKeyLevel.API_KEY, APIKeyLevel.MANAGER_INTERNAL, APIKeyLevel.MANAGER_EXTERNAL]
    else:
        if api_key_level.satisfies(APIKeyLevel.MANAGER_INTERNAL) or api_key_level.satisfies(APIKeyLevel.API_KEY):
            return [APIKeyLevel.API_KEY, APIKeyLevel.MANAGER_INTERNAL]
        else:
            return [APIKeyLevel.MANAGER_EXTERNAL]


def get_media_downloader(storage_adapter: StorageAdapter) -> Callable[[str], tuple[bytes, str]]:
    """Returns a callable that downloads media from the signed API URL."""
    IEH_BASE_URL = os.environ.get("IEH_BASE_URL")
    if IEH_BASE_URL is None:
        raise OSError("IEH_BASE_URL environment variable is not set.")
    parsed_base_url = urlparse(IEH_BASE_URL)

    def downloader(url: str) -> tuple[bytes, str]:
        parsed_url = urlparse(url)
        if (
            parsed_url.scheme == parsed_base_url.scheme
            and parsed_url.netloc == parsed_base_url.netloc
            and parsed_url.path.startswith(parsed_base_url.path)
        ):
            if parsed_url.path.rstrip("/") == f"{parsed_base_url.path.rstrip('/')}/media/copyright-restricted":
                return get_copyright_restricted_image()

            query = parse_qs(parsed_url.query)
            required = ("path", "filename", "signature")
            values = {key: query.get(key, []) for key in required}
            if any(len(value) != 1 or not value[0] for value in values.values()):
                raise ValueError(f"Media URL is missing required signed parameters: {url}")
            return storage_adapter.get_media(
                values["path"][0],
                values["filename"][0],
                values["signature"][0],
            )
        else:
            raise ValueError(f"Unsupported media URL: {url}")

    return downloader


def pdf_replace_media_links_callback(element: etree.Element, url: str, media: tuple[bytes, str] | None = None) -> str:
    """Replaces media links in PDF exports with base64-encoded data URLs."""
    if media is None:
        logger.warning(f"No media content available for URL: {url}")
        return url
    content, content_type = media
    mime_type = content_type.split(";", 1)[0].strip()
    encoded = base64.b64encode(content).decode("utf-8")
    return f"data:{mime_type};base64,{encoded}"
