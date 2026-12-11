import os
from pathlib import Path

from api.config import StorageConfig
from api.services.cache.CacheInterface import CacheInterface, CacheStatus, ExportType
from api.services.cache.Common import get_cache_key, get_path_and_export_type_prefix, get_path_prefix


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

    async def _get(self, path: str, export_type: ExportType, sub_path: str = "") -> str | None:
        file_path = self._get_file_path(path, export_type, sub_path)
        if not os.path.exists(file_path):
            return None
        with open(file_path) as file:
            return file.read()

    async def _set(self, path: str, export_type: ExportType, value: str, sub_path: str = "") -> None:
        file_path = self._get_file_path(path, export_type, sub_path)
        with open(file_path, "w") as file:
            file.write(value)

    async def _get_file(self, path: str, export_type: ExportType, sub_path: str = "") -> tuple[bytes, str] | None:
        filename = await self._get(path, export_type, sub_path)
        if filename is None:
            return None
        filepath = self._get_file_path(path, export_type, sub_path, is_file=True)
        if not os.path.exists(filepath):
            return None
        with open(filepath, "rb") as file:
            return file.read(), filename

    async def _set_file(
        self, path: str, export_type: ExportType, content: bytes, filename: str, sub_path: str = ""
    ) -> None:
        await self._set(path, export_type, filename, sub_path)
        filepath = self._get_file_path(path, export_type, sub_path, is_file=True)
        with open(filepath, "wb") as file:
            file.write(content)

    async def _delete(self, path: str, export_type: ExportType | None) -> None:
        prefix = get_path_prefix(path)
        if export_type is not None:
            prefix = get_path_and_export_type_prefix(path, export_type)
        self._delete_matching(prefix)

    async def _delete_all(self) -> None:
        self._delete_matching("cache-")

    def _delete_matching(self, prefix: str) -> None:
        for directory, suffix in ((self.cache_dir, ".txt"), (self.files_cache_dir, "")):
            for entry in Path(directory).glob(f"{prefix}*{suffix}"):
                if entry.is_file():
                    entry.unlink(missing_ok=True)

    async def get_cache_status(self) -> CacheStatus:
        count = sum(1 for entry in Path(self.cache_dir).glob("cache-*.txt") if entry.is_file())
        return CacheStatus(implementation=self.implementation_name, items_in_cache=count)
