import asyncio
import base64
import logging
import mimetypes
from email.message import Message
from urllib.parse import urlsplit
from warnings import deprecated

import httpx

from api.auth import APIKeyLevel
from api.config import StorageConfig
from api.services.cache.CacheInterface import CacheInterface, CacheStatus, ExportType
from api.services.cache.Common import (
    get_cache_key,
    get_path_and_export_type_prefix,
    get_path_prefix,
    is_cache_key_for_level,
)

logger = logging.getLogger(__name__)


def _get_path_subject(cache_key: str) -> str:
    _, path_hash, _ = cache_key.split("-", 2)
    return f"cache-path-{path_hash}"


@deprecated("PloneFilecache is deprecated and untested. Use with caution.")
class PloneFilecache(CacheInterface):
    user: str
    password: str
    path: str
    base_url: str
    full_url: str

    @property
    def implementation_name(self) -> str:
        return "PloneFilecache"

    httpx_client: httpx.Client

    async def _init(self):
        logger.warning("PloneFilecache is deprecated and untested. Use with caution.")
        if (
            StorageConfig.PLONE_CACHE_USER is None
            or StorageConfig.PLONE_CACHE_PASSWORD is None
            or StorageConfig.PLONE_CACHE_PATH is None
            or StorageConfig.PLONE_CACHE_BASE_URL is None
        ):
            raise ValueError("PloneFilecache configuration is incomplete")

        self.user = StorageConfig.PLONE_CACHE_USER
        self.password = StorageConfig.PLONE_CACHE_PASSWORD
        self.path = StorageConfig.PLONE_CACHE_PATH.strip("/")
        self.base_url = StorageConfig.PLONE_CACHE_BASE_URL.rstrip("/")
        parent_url = f"{self.base_url}/{self.path}" if self.path else self.base_url
        self.full_url = f"{parent_url}/{self.cache_name}/"

        self.httpx_client = httpx.Client(
            timeout=60,
            auth=(self.user, self.password),
            headers={"Accept": "application/json", "X-UVNXS-Suppress-Cache-Invalidation": "1"},
            base_url=self.base_url,
        )

        try:
            response = self.httpx_client.get(self.full_url, params={"include_items": "false"})
            if response.status_code == httpx.codes.NOT_FOUND:
                response = self.httpx_client.post(
                    parent_url,
                    json={"@type": "Folder", "id": self.cache_name, "title": self.cache_name},
                )
            response.raise_for_status()
        except Exception:
            self.httpx_client.close()
            raise

    async def _close(self) -> None:
        self.httpx_client.close()

    async def _get(
        self, path: str, api_key_level: APIKeyLevel, export_type: ExportType, sub_path: str = ""
    ) -> str | None:
        logger.warning("Plone cache is not meant for non-file content. Please use hybrid cache to improve performance.")
        plone_id = await self._find_plone_id(path, api_key_level, export_type, sub_path)
        if plone_id is None:
            return None
        response = await self._download(plone_id, "text/plain")
        return None if response is None else response.content.decode("ascii")

    async def _get_file(
        self, path: str, api_key_level: APIKeyLevel, export_type: ExportType, sub_path: str = ""
    ) -> tuple[bytes, str] | None:
        plone_id = await self._find_plone_id(path, api_key_level, export_type, sub_path)
        if plone_id is None:
            return None
        response = await self._download(plone_id, "*/*")
        if response is None:
            return None

        disposition = Message()
        disposition["Content-Disposition"] = response.headers.get("Content-Disposition", "")
        filename = disposition.get_filename()
        if filename is None:
            raise ValueError("Plone cache download is missing its filename")
        return response.content, filename

    async def _find_plone_id(
        self, path: str, api_key_level: APIKeyLevel, export_type: ExportType, sub_path: str
    ) -> str | None:
        query = {
            "Subject": _get_path_subject(get_path_and_export_type_prefix(path, export_type)),
            "portal_type": "File",
            "path.depth": "1",
        }
        for plone_id in await self._search_plone_ids(f"{self.full_url}@search", query):
            if is_cache_key_for_level(plone_id, path, export_type, api_key_level, sub_path):
                return plone_id
        return None

    async def _download(self, plone_id: str, accept: str) -> httpx.Response | None:
        response = await asyncio.to_thread(
            self.httpx_client.get,
            f"{self.full_url}{plone_id}/@@download/file",
            headers={"Accept": accept},
        )
        if response.status_code == httpx.codes.NOT_FOUND:
            return None
        response.raise_for_status()
        return response

    async def _set(
        self, path: str, api_key_levels: list[APIKeyLevel], export_type: ExportType, value: str, sub_path: str = ""
    ) -> None:
        logger.warning("Plone cache is not meant for non-file content. Please use hybrid cache to improve performance.")
        plone_id = get_cache_key(path, export_type, APIKeyLevel.get_bit_flags(api_key_levels), sub_path)
        await self._store_file(plone_id, value.encode("ascii"), f"{plone_id}.txt", "text/plain")

    async def _set_file(
        self,
        path: str,
        api_key_levels: list[APIKeyLevel],
        export_type: ExportType,
        content: bytes,
        filename: str,
        sub_path: str = "",
    ) -> None:
        plone_id = get_cache_key(path, export_type, APIKeyLevel.get_bit_flags(api_key_levels), sub_path)
        content_type, _ = mimetypes.guess_type(filename)
        await self._store_file(plone_id, content, filename, content_type or "application/octet-stream")

    async def _store_file(self, plone_id: str, content: bytes, filename: str, content_type: str) -> None:
        file_url = f"{self.full_url}{plone_id}"
        payload = {
            "subjects": [_get_path_subject(plone_id)],
            "file": {
                "data": base64.b64encode(content).decode("ascii"),
                "encoding": "base64",
                "filename": filename,
                "content-type": content_type,
            },
        }
        response = await asyncio.to_thread(self.httpx_client.patch, file_url, json=payload)
        if response.status_code != httpx.codes.NOT_FOUND:
            response.raise_for_status()
            return

        response = await asyncio.to_thread(
            self.httpx_client.post,
            self.full_url,
            json={"@type": "File", "id": plone_id, "title": plone_id, **payload},
        )
        if response.status_code in (httpx.codes.BAD_REQUEST, httpx.codes.CONFLICT):
            # Another writer may have created the file after the initial PATCH.
            update = await asyncio.to_thread(self.httpx_client.patch, file_url, json=payload)
            if update.status_code != httpx.codes.NOT_FOUND:
                update.raise_for_status()
                return
        response.raise_for_status()

    async def _delete(self, path: str, export_type: ExportType | None) -> None:
        if export_type is None:
            prefix = get_path_prefix(path)
        else:
            prefix = get_path_and_export_type_prefix(path, export_type)
        await self._delete_matching(
            f"{self.full_url}@search",
            prefix,
            {"Subject": _get_path_subject(prefix), "portal_type": "File", "path.depth": "1"},
        )

    async def _delete_all(self) -> None:
        await self._delete_matching(self.full_url, "", {})

    async def _delete_matching(self, url: str, prefix: str, query: dict[str, str]) -> None:
        cache_ids = [plone_id for plone_id in await self._search_plone_ids(url, query) if plone_id.startswith(prefix)]
        for plone_id in cache_ids:
            response = await asyncio.to_thread(self.httpx_client.delete, f"{self.full_url}{plone_id}")
            if response.status_code != httpx.codes.NOT_FOUND:
                response.raise_for_status()

    async def _search_plone_ids(self, url: str, query: dict[str, str]) -> list[str]:
        plone_ids: list[str] = []
        batch_start = 0
        while True:
            response = await asyncio.to_thread(
                self.httpx_client.get, url, params={**query, "b_start": batch_start, "b_size": 100}
            )
            if response.status_code == httpx.codes.NOT_FOUND:
                return []
            response.raise_for_status()
            folder = response.json()
            items = folder["items"]
            plone_ids.extend(urlsplit(item["@id"]).path.rstrip("/").rsplit("/", 1)[-1] for item in items)
            if not items or not folder.get("batching", {}).get("next"):
                return plone_ids
            batch_start += len(items)

    async def get_cache_status(self) -> CacheStatus:
        response = await asyncio.to_thread(self.httpx_client.get, f"{self.full_url}@search")
        response.raise_for_status()
        number_of_items = response.json()["items_total"] - 1
        return CacheStatus(implementation=self.implementation_name, items_in_cache=number_of_items)
