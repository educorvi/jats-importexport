from valkey.asyncio import Valkey

from api.auth import APIKeyLevel
from api.config import StorageConfig
from api.services.cache.CacheInterface import CacheInterface, CacheStatus, ExportType


class ValKeyCache(CacheInterface):
    client: Valkey

    async def _init(self) -> None:
        self.client = Valkey(host=StorageConfig.VALKEY_HOST, db=self.cache_id, decode_responses=True)
        await self.client.ping()
        await self.client.config_set("maxmemory-policy", "allkeys-lru")

    async def _close(self) -> None:
        await self.client.close()

    @staticmethod
    def __build_key(path: str, audience: int, export_type: ExportType, sub_path: str = "") -> str:
        return f"{path}:{export_type}:{audience}:{sub_path}"

    @staticmethod
    def __build_key_pattern_delete(path: str, export_type: ExportType) -> str:
        return f"{path}:{export_type}:*"

    @staticmethod
    def __build_key_pattern_get(path: str, export_type: ExportType, sub_path: str = "") -> str:
        return f"{path}:{export_type}:[0-9]*:{sub_path}"

    @staticmethod
    def __extract_audience_from_key(key: str) -> int:
        return int(key.split(":")[2])

    def __check_client(self):
        if not self.client:
            raise SystemError("Valkey client is not initialized")

    async def _get(
        self, path: str, api_key_level: APIKeyLevel, export_type: ExportType, sub_path: str = ""
    ) -> str | None:
        self.__check_client()
        key_pattern = self.__build_key_pattern_get(path, export_type, sub_path)
        async for key in self.client.scan_iter(key_pattern):
            if api_key_level.is_in_bit_flag(self.__extract_audience_from_key(key)):
                return await self.client.get(key)
        return None

    async def _set(
        self, path: str, api_key_levels: list[APIKeyLevel], export_type: ExportType, value: str, sub_path: str = ""
    ) -> None:
        self.__check_client()
        key = self.__build_key(path, APIKeyLevel.get_bit_flags(api_key_levels), export_type, sub_path)
        await self.client.set(key, value)

    async def _delete(self, path: str, export_type: ExportType | None) -> None:
        self.__check_client()
        if export_type is None:
            for export_type in ExportType:
                async for key in self.client.scan_iter(self.__build_key_pattern_delete(path, export_type)):
                    await self.client.delete(key)
        else:
            async for key in self.client.scan_iter(self.__build_key_pattern_delete(path, export_type)):
                await self.client.delete(key)

    async def _delete_all(self) -> None:
        self.__check_client()
        await self.client.flushdb(True)

    async def get_cache_status(self) -> CacheStatus:
        self.__check_client()
        return CacheStatus(
            implementation=self.implementation_name,
            items_in_cache=await self.client.dbsize(),
        )

    @property
    def implementation_name(self) -> str:
        return "ValKey"
