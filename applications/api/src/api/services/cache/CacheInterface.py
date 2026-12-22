import abc
import base64
import json
import logging
from enum import Enum
from typing import TypedDict

from jats_classes import Front
from prometheus_client import Counter
from pydantic import BaseModel, TypeAdapter

from api.auth import APIKeyLevel

logger = logging.getLogger(__name__)

EXPORT_CACHE_REQUESTS = Counter(
    "vur_hub_export_cache_requests_total",
    "Completed export cache requests by export type, cache result, and cache ID.",
    ["type", "result", "cache"],
)


_FRONT_ADAPTER = TypeAdapter(Front)


class ExportState(Enum):
    RUNNING = "running"
    COMPLETE = "complete"
    FAILED = "failed"


class ExportType(Enum):
    HTML = "html"
    HTML_EDIT_LINKS = "html_edit_links"
    MD = "md"
    MD_EDIT_LINKS = "md_edit_links"
    JATS = "jats"
    PDF = "pdf"
    ZIP = "zip"
    METADATA = "metadata"
    STRUCTURE_TREE = "structure_tree"


class HtmlData(TypedDict):
    toc: str
    header: str
    metadata: str
    content: str


class CacheStatus(BaseModel):
    implementation: str
    items_in_cache: int


class CacheInterface(abc.ABC):
    cache_id: int
    cache_name: str
    clean_on_restart: bool

    @property
    @abc.abstractmethod
    def implementation_name(self) -> str:
        raise NotImplementedError

    def __init__(self, cache_id: int, cache_name: str, clean_on_restart: bool = False):
        self.cache_id = cache_id
        self.cache_name = cache_name
        self.clean_on_restart = clean_on_restart

    @staticmethod
    def __clean_path(path: str):
        return path.strip("/")

    async def get(
        self, path: str, api_key_level: APIKeyLevel, export_type: ExportType, sub_path: str = ""
    ) -> str | None:
        data = await self._get(self.__clean_path(path), api_key_level, export_type, self.__clean_path(sub_path))
        result = "hit" if data is not None else "miss"
        EXPORT_CACHE_REQUESTS.labels(type=export_type.value, result=result, cache=self.cache_name).inc()
        return data

    async def get_file(
        self, path: str, api_key_level: APIKeyLevel, export_type: ExportType, sub_path: str = ""
    ) -> tuple[bytes, str] | None:
        data = await self._get_file(self.__clean_path(path), api_key_level, export_type, self.__clean_path(sub_path))
        result = "hit" if data is not None else "miss"
        EXPORT_CACHE_REQUESTS.labels(type=export_type.value, result=result, cache=self.cache_name).inc()
        return data

    @abc.abstractmethod
    async def _get(
        self, path: str, api_key_level: APIKeyLevel, export_type: ExportType, sub_path: str = ""
    ) -> str | None:
        raise NotImplementedError

    async def _get_file(
        self, path: str, api_key_level: APIKeyLevel, export_type: ExportType, sub_path: str = ""
    ) -> tuple[bytes, str] | None:
        value = await self._get(path, api_key_level, export_type, sub_path)
        if value is None:
            return None
        data = json.loads(value)
        return base64.b64decode(data["content"]), data["filename"]

    async def set(
        self, path: str, api_key_levels: list[APIKeyLevel], export_type: ExportType, value: str, sub_path: str = ""
    ) -> None:
        await self._set(self.__clean_path(path), api_key_levels, export_type, value, self.__clean_path(sub_path))

    async def set_file(
        self,
        path: str,
        api_key_levels: list[APIKeyLevel],
        export_type: ExportType,
        content: bytes,
        filename: str,
        sub_path: str = "",
    ) -> None:
        await self._set_file(
            self.__clean_path(path), api_key_levels, export_type, content, filename, self.__clean_path(sub_path)
        )

    @abc.abstractmethod
    async def _set(
        self, path: str, api_key_levels: list[APIKeyLevel], export_type: ExportType, value: str, sub_path: str = ""
    ) -> None:
        raise NotImplementedError

    async def _set_file(
        self,
        path: str,
        api_key_levels: list[APIKeyLevel],
        export_type: ExportType,
        content: bytes,
        filename: str,
        sub_path: str = "",
    ) -> None:
        value = json.dumps({"content": base64.b64encode(content).decode("ascii"), "filename": filename})
        await self._set(path, api_key_levels, export_type, value, sub_path)

    async def delete(self, path: str, export_type: ExportType | None) -> None:
        await self._delete(self.__clean_path(path), export_type)

    @abc.abstractmethod
    async def _delete(self, path: str, export_type: ExportType | None) -> None:
        raise NotImplementedError

    async def delete_all(self) -> None:
        await self._delete_all()

    @abc.abstractmethod
    async def _delete_all(self) -> None:
        raise NotImplementedError

    @abc.abstractmethod
    async def get_cache_status(self) -> CacheStatus:
        raise NotImplementedError

    async def init(self) -> None:
        await self._init()
        if self.clean_on_restart:
            await self._delete_all()

    @abc.abstractmethod
    async def _init(self):
        raise NotImplementedError

    async def close(self) -> None:
        try:
            if self.clean_on_restart:
                await self._delete_all()
        except Exception:
            logger.exception("Failed to clean up cache entries")
        finally:
            await self._close()

    @abc.abstractmethod
    async def _close(self):
        raise NotImplementedError

    async def get_html(
        self, path: str, api_key_level: APIKeyLevel, edit_links: bool, sub_path: str = ""
    ) -> HtmlData | None:
        export_type = ExportType.HTML_EDIT_LINKS if edit_links else ExportType.HTML
        cache_string = await self.get(path, api_key_level, export_type, sub_path)
        if cache_string is None:
            return None
        return json.loads(cache_string)

    async def set_html(
        self,
        path: str,
        api_key_levels: list[APIKeyLevel],
        edit_links: bool,
        toc: str,
        header: str,
        metadata: str,
        content: str,
        sub_path: str = "",
    ) -> None:
        export_type = ExportType.HTML_EDIT_LINKS if edit_links else ExportType.HTML
        await self.set(
            path,
            api_key_levels,
            export_type,
            json.dumps({"toc": toc, "header": header, "metadata": metadata, "content": content}),
            sub_path,
        )

    async def get_md(self, path: str, api_key_level: APIKeyLevel, edit_links: bool, sub_path: str = "") -> str | None:
        export_type = ExportType.MD_EDIT_LINKS if edit_links else ExportType.MD
        return await self.get(path, api_key_level, export_type, sub_path)

    async def set_md(
        self, path: str, api_key_levels: list[APIKeyLevel], edit_links: bool, md: str, sub_path: str = ""
    ) -> None:
        export_type = ExportType.MD_EDIT_LINKS if edit_links else ExportType.MD
        await self.set(path, api_key_levels, export_type, md, sub_path)

    async def get_pdf(self, path: str, api_key_level: APIKeyLevel, sub_path: str = "") -> tuple[bytes, str] | None:
        return await self.get_file(path, api_key_level, ExportType.PDF, sub_path)

    async def set_pdf(
        self, path: str, api_key_levels: list[APIKeyLevel], content: bytes, filename: str, sub_path: str = ""
    ) -> None:
        await self.set_file(path, api_key_levels, ExportType.PDF, content, filename, sub_path)

    async def get_zip(self, path: str, api_key_level: APIKeyLevel) -> tuple[bytes, str] | None:
        return await self.get_file(path, api_key_level, ExportType.ZIP)

    async def set_zip(self, path: str, api_key_levels: list[APIKeyLevel], content: bytes, filename: str) -> None:
        await self.set_file(path, api_key_levels, ExportType.ZIP, content, filename)

    async def get_metadata(self, path: str, api_key_level: APIKeyLevel) -> Front | None:
        value = await self.get(path, api_key_level, ExportType.METADATA)
        if value is None:
            return None
        return _FRONT_ADAPTER.validate_json(value)

    async def set_metadata(self, path: str, api_key_levels: list[APIKeyLevel], metadata: Front) -> None:
        value = _FRONT_ADAPTER.dump_json(metadata).decode("utf-8")
        await self.set(path, api_key_levels, ExportType.METADATA, value)

    async def get_structure_tree(self, path: str, api_key_level: APIKeyLevel) -> list[dict] | None:
        value = await self.get(path, api_key_level, ExportType.STRUCTURE_TREE)
        if value is None:
            return None
        return json.loads(value)

    async def set_structure_tree(self, path: str, api_key_levels: list[APIKeyLevel], tree: list[dict]) -> None:
        value = json.dumps(tree)
        await self.set(path, api_key_levels, ExportType.STRUCTURE_TREE, value)
