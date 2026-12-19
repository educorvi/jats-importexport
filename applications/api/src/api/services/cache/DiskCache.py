import asyncio
import json
import logging
import os
from pathlib import Path
from tempfile import NamedTemporaryFile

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


class DiskCache(CacheInterface):
    @property
    def implementation_name(self) -> str:
        return "DiskCache"

    cache_dir: str
    files_cache_dir: str

    def _get_file_path(
        self, path: str, audience_flags: int, export_type: ExportType, sub_path: str = "", is_file: bool = False
    ):
        key = get_cache_key(path, export_type, audience_flags, sub_path)
        if is_file:
            return os.path.join(self.files_cache_dir, key + ".entry")
        return os.path.join(self.cache_dir, key + ".txt")

    def _find_entry_path(
        self, path: str, api_key_level: APIKeyLevel, export_type: ExportType, sub_path: str, is_file: bool
    ) -> str | None:
        directory, suffix = (self.files_cache_dir, ".entry") if is_file else (self.cache_dir, ".txt")
        prefix = get_path_and_export_type_prefix(path, export_type)
        for entry in Path(directory).glob(f"{prefix}*{suffix}"):
            if entry.is_file() and is_cache_key_for_level(entry.stem, path, export_type, api_key_level, sub_path):
                return str(entry)
        return None

    async def _init(self):
        if not StorageConfig.DISK_CACHE_DIR:
            raise ValueError("DISK_CACHE_DIR is not set in the environment variables")

        self.cache_dir = os.path.join(StorageConfig.DISK_CACHE_DIR, self.cache_name)
        os.makedirs(self.cache_dir, exist_ok=True)
        self.files_cache_dir = os.path.join(self.cache_dir, "files")
        os.makedirs(self.files_cache_dir, exist_ok=True)

    async def _close(self):
        pass

    def _write_entry(self, filepath: str, *parts: bytes) -> None:
        temporary_path = None
        try:
            with NamedTemporaryFile(dir=os.path.dirname(filepath), prefix=".tmp-", delete=False) as file:
                temporary_path = Path(file.name)
                for part in parts:
                    file.write(part)
            os.replace(temporary_path, filepath)
        except OSError as e:
            e.add_note(f"Error writing cache entry {filepath}")
            raise
        finally:
            if temporary_path is not None:
                temporary_path.unlink(missing_ok=True)

    def _read_text(self, filepath: str) -> str | None:
        try:
            return Path(filepath).read_text(encoding="utf-8")
        except FileNotFoundError:
            return None
        except (OSError, UnicodeError):
            logger.exception("Error reading cache entry %s", filepath)
            return None

    def _read_file(self, filepath: str) -> tuple[bytes, str] | None:
        try:
            with open(filepath, "rb") as file:
                filename = json.loads(file.readline())
                if isinstance(filename, str):
                    return file.read(), filename
                return None
        except FileNotFoundError:
            return None
        except (OSError, ValueError):
            logger.exception("Error reading cache entry %s", filepath)
            return None

    async def _get(
        self, path: str, api_key_level: APIKeyLevel, export_type: ExportType, sub_path: str = ""
    ) -> str | None:
        filepath = await asyncio.to_thread(self._find_entry_path, path, api_key_level, export_type, sub_path, False)
        if filepath is None:
            return None
        return await asyncio.to_thread(self._read_text, filepath)

    async def _set(
        self, path: str, api_key_levels: list[APIKeyLevel], export_type: ExportType, value: str, sub_path: str = ""
    ) -> None:
        filepath = self._get_file_path(path, APIKeyLevel.get_bit_flags(api_key_levels), export_type, sub_path)
        await asyncio.to_thread(self._write_entry, filepath, value.encode("utf-8"))

    async def _get_file(
        self, path: str, api_key_level: APIKeyLevel, export_type: ExportType, sub_path: str = ""
    ) -> tuple[bytes, str] | None:
        filepath = await asyncio.to_thread(self._find_entry_path, path, api_key_level, export_type, sub_path, True)
        if filepath is None:
            return None
        return await asyncio.to_thread(self._read_file, filepath)

    async def _set_file(
        self,
        path: str,
        api_key_levels: list[APIKeyLevel],
        export_type: ExportType,
        content: bytes,
        filename: str,
        sub_path: str = "",
    ) -> None:
        filepath = self._get_file_path(
            path, APIKeyLevel.get_bit_flags(api_key_levels), export_type, sub_path, is_file=True
        )
        header = json.dumps(filename).encode("ascii") + b"\n"
        await asyncio.to_thread(self._write_entry, filepath, header, content)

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

    def __count_files(self) -> int:
        return sum(
            1
            for directory, pattern in ((self.cache_dir, "cache-*.txt"), (self.files_cache_dir, "cache-*.entry"))
            for entry in Path(directory).glob(pattern)
            if entry.is_file()
        )

    async def get_cache_status(self) -> CacheStatus:
        count = await asyncio.to_thread(self.__count_files)
        return CacheStatus(implementation=self.implementation_name, items_in_cache=count)
