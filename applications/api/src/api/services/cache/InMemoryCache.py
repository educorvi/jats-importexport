from api.services.cache.CacheInterface import CacheInterface, CacheStatus, ExportType


class InMemoryCache(CacheInterface):
    @property
    def implementation_name(self) -> str:
        return "InMemory"

    _data: dict[tuple[str, ExportType, str], str]
    _max_cache_size: int = 100

    async def _init(self) -> None:
        self._data = {}

    async def _get(self, path: str, export_type: ExportType, sub_path: str = "") -> str | None:
        return self._data.get((path, export_type, sub_path))

    async def _set(self, path: str, export_type: ExportType, value: str, sub_path: str = ""):
        self._data[(path, export_type, sub_path)] = value
        if len(self._data) > self._max_cache_size:
            oldest_key = next(iter(self._data))
            del self._data[oldest_key]

    async def _delete(self, path: str, export_type: ExportType | None):
        if export_type is None:
            keys_to_delete = [key for key in self._data if key[0] == path]
            for key in keys_to_delete:
                del self._data[key]
        else:
            keys_to_delete = [key for key in self._data if key[0] == path and key[1] == export_type]
            for key in keys_to_delete:
                del self._data[key]

    async def _delete_all(self) -> None:
        self._data.clear()

    async def _close(self) -> None:
        pass

    async def get_cache_status(self) -> CacheStatus:
        return CacheStatus(implementation=self.implementation_name, items_in_cache=len(self._data))
