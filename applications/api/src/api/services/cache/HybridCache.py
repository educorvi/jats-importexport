from api.auth import APIKeyLevel
from api.config import StorageConfig
from api.services.cache.CacheInterface import CacheInterface, CacheStatus, ExportType


class HybridCache(CacheInterface):
    file_cache: CacheInterface
    string_cache: CacheInterface

    async def _init(self):
        if StorageConfig.HYBRID_CACHE_FILE_BACKEND == "hybrid" or StorageConfig.HYBRID_CACHE_STRING_BACKEND == "hybrid":
            raise ValueError("HybridCache does not support hybrid backends")

        if StorageConfig.HYBRID_CACHE_FILE_BACKEND == StorageConfig.HYBRID_CACHE_STRING_BACKEND:
            raise ValueError("HybridCache does not support the same backend for file and string caches")

        if not StorageConfig.HYBRID_CACHE_FILE_BACKEND or not StorageConfig.HYBRID_CACHE_STRING_BACKEND:
            raise ValueError("HybridCache requires both file and string cache backends to be configured")

        from api.services.cache import create_cache

        self.string_cache = create_cache(
            self.cache_id, self.cache_name + "-string", False, StorageConfig.HYBRID_CACHE_STRING_BACKEND
        )
        try:
            await self.string_cache.init()
            self.file_cache = create_cache(
                self.cache_id, self.cache_name + "-file", False, StorageConfig.HYBRID_CACHE_FILE_BACKEND
            )
            await self.file_cache.init()
        except Exception:
            await self._close()
            raise

    @property
    def implementation_name(self) -> str:
        return f"HybridCache (file_cache={self.file_cache.implementation_name}, string_cache={self.string_cache.implementation_name})"  # noqa: E501

    async def _get(
        self, path: str, api_key_level: APIKeyLevel, export_type: ExportType, sub_path: str = ""
    ) -> str | None:
        return await self.string_cache._get(path, api_key_level, export_type, sub_path)

    async def _set(
        self, path: str, api_key_levels: list[APIKeyLevel], export_type: ExportType, value: str, sub_path: str = ""
    ) -> None:
        await self.string_cache._set(path, api_key_levels, export_type, value, sub_path)

    async def _get_file(
        self, path: str, api_key_level: APIKeyLevel, export_type: ExportType, sub_path: str = ""
    ) -> tuple[bytes, str] | None:
        return await self.file_cache._get_file(path, api_key_level, export_type, sub_path)

    async def _set_file(
        self,
        path: str,
        api_key_levels: list[APIKeyLevel],
        export_type: ExportType,
        content: bytes,
        filename: str,
        sub_path: str = "",
    ) -> None:
        await self.file_cache._set_file(path, api_key_levels, export_type, content, filename, sub_path)

    async def _delete(self, path: str, export_type: ExportType | None) -> None:
        await self.string_cache._delete(path, export_type)
        await self.file_cache._delete(path, export_type)

    async def _delete_all(self) -> None:
        await self.string_cache._delete_all()
        await self.file_cache._delete_all()

    async def get_cache_status(self) -> CacheStatus:
        number_of_items = (await self.file_cache.get_cache_status()).items_in_cache + (
            await self.string_cache.get_cache_status()
        ).items_in_cache
        return CacheStatus(implementation=self.implementation_name, items_in_cache=number_of_items)

    async def _close(self) -> None:
        string_cache = getattr(self, "string_cache", None)
        file_cache = getattr(self, "file_cache", None)
        try:
            if string_cache is not None:
                await string_cache.close()
        finally:
            if file_cache is not None:
                await file_cache.close()
