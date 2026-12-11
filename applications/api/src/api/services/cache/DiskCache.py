import asyncio
import logging
import os
from pathlib import Path

from api.config import StorageConfig
from api.services.cache.CacheInterface import CacheInterface, CacheStatus, ExportType
from api.services.cache.Common import get_cache_key, get_path_and_export_type_prefix, get_path_prefix

logger = logging.getLogger(__name__)


class DiskCache(CacheInterface):
    implementation_name = "DiskCache"
    cache_dir: str
    files_cache_dir: str

    def _get_file_path(self, path: str, export_type: ExportType, sub_path: str = "", is_file: bool = False):
        prefix = get_path_prefix(path)
        digest = get_cache_key(path, export_type, sub_path).removeprefix(prefix)
        key = f"{prefix}{export_type.value}-{digest}"
        if is_file:
            return os.path.join(self.files_cache_dir, key)
        return os.path.join(self.cache_dir, key + ".txt")

    async def init(self):
        if not StorageConfig.DISK_CACHE_DIR:
            raise ValueError("DISK_CACHE_DIR is not set in the environment variables")

        self.cache_dir = os.path.join(StorageConfig.DISK_CACHE_DIR, self.cache_name)
        os.makedirs(self.cache_dir, exist_ok=True)
        self.files_cache_dir = os.path.join(self.cache_dir, "files")
        os.makedirs(self.files_cache_dir, exist_ok=True)

    def __write_file_text(self, filepath: str, content: str):
        try:
            with open(filepath, "w") as file:
                file.write(content)
        except Exception:
            logger.exception(f"Error writing file {filepath}")

    def __write_file_binary(self, filepath: str, content: bytes):
        try:
            with open(filepath, "wb") as file:
                file.write(content)
        except Exception:
            logger.exception(f"Error writing file {filepath}")

    def __get_file_text(self, filepath: str) -> str | None:
        try:
            with open(filepath) as file:
                return file.read()
        except FileNotFoundError:
            return None
        except Exception:
            logger.exception(f"Error reading file {filepath}")
            return None

    def __get_file_binary(self, filepath: str) -> bytes | None:
        try:
            with open(filepath, "rb") as file:
                return file.read()
        except FileNotFoundError:
            return None
        except Exception:
            logger.exception(f"Error reading file {filepath}")
            return None

    async def _get(self, path: str, export_type: ExportType, sub_path: str = "") -> str | None:
        file_path = self._get_file_path(path, export_type, sub_path)
        return await asyncio.to_thread(self.__get_file_text, file_path)

    async def _set(self, path: str, export_type: ExportType, value: str, sub_path: str = "") -> None:
        file_path = self._get_file_path(path, export_type, sub_path)
        await asyncio.to_thread(self.__write_file_text, file_path, value)

    async def _get_file(self, path: str, export_type: ExportType, sub_path: str = "") -> tuple[bytes, str] | None:
        filename = await self._get(path, export_type, sub_path)
        if filename is None:
            return None
        filepath = self._get_file_path(path, export_type, sub_path, is_file=True)
        file = await asyncio.to_thread(self.__get_file_binary, filepath)
        if file is None:
            return None
        return file, filename

    async def _set_file(
        self, path: str, export_type: ExportType, content: bytes, filename: str, sub_path: str = ""
    ) -> None:
        await self._set(path, export_type, filename, sub_path)
        filepath = self._get_file_path(path, export_type, sub_path, is_file=True)
        await asyncio.to_thread(self.__write_file_binary, filepath, content)

    async def _delete(self, path: str, export_type: ExportType | None) -> None:
        prefix = get_path_prefix(path)
        if export_type is not None:
            prefix = get_path_and_export_type_prefix(path, export_type)
        await asyncio.to_thread(self._delete_matching, prefix)

    async def _delete_all(self) -> None:
        await asyncio.to_thread(self._delete_matching, "cache-")

    def _delete_matching(self, prefix: str) -> None:
        for directory, suffix in ((self.cache_dir, ".txt"), (self.files_cache_dir, "")):
            for entry in Path(directory).glob(f"{prefix}*{suffix}"):
                if entry.is_file():
                    entry.unlink(missing_ok=True)

    def __count_files(self):
        return sum(1 for entry in Path(self.cache_dir).glob("cache-*.txt") if entry.is_file())

    async def get_cache_status(self) -> CacheStatus:
        count = await asyncio.to_thread(self.__count_files)
        return CacheStatus(implementation=self.implementation_name, items_in_cache=count)
