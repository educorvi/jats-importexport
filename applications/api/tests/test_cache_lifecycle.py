import pytest
from api.config import StorageConfig
from api.services import cache as cache_module
from api.services.cache import HybridCache, ValKeyCache
from api.services.cache.CacheInterface import CacheInterface


class FakeCache(CacheInterface):
    def __init__(self, name, init_error=None, close_error=None):
        super().__init__(0, name)
        self.name = name
        self.init_error = init_error
        self.close_error = close_error
        self.initialized = False
        self.closed = False

    @property
    def implementation_name(self):
        return self.name

    async def _init(self):
        if self.init_error:
            raise self.init_error
        self.initialized = True

    async def _close(self):
        self.closed = True
        if self.close_error:
            raise self.close_error

    async def _get(self, *args):
        return None

    async def _set(self, *args):
        pass

    async def _delete(self, *args):
        pass

    async def _delete_all(self):
        pass

    async def get_cache_status(self):
        raise NotImplementedError


async def test_init_caches_closes_initialized_caches_after_failure(mocker):
    first = FakeCache("first")
    second = FakeCache("second", init_error=RuntimeError("init failed"))
    third = FakeCache("third")
    mocker.patch.object(cache_module, "ALL_CACHES", [first, second, third])

    with pytest.raises(RuntimeError, match="init failed"):
        await cache_module.init_caches()

    assert first.closed
    assert not second.closed
    assert not third.closed


async def test_close_caches_attempts_every_cache_after_failure(mocker):
    first = FakeCache("first", close_error=RuntimeError("close failed"))
    second = FakeCache("second")
    mocker.patch.object(cache_module, "ALL_CACHES", [first, second])

    await cache_module.close_caches()

    assert first.closed
    assert second.closed


async def test_hybrid_close_attempts_file_cache_after_string_cache_failure(mocker):
    cache = HybridCache(0, "test")
    string_cache = FakeCache("string", close_error=RuntimeError("close failed"))
    file_cache = FakeCache("file")
    cache.string_cache = string_cache
    cache.file_cache = file_cache

    with pytest.raises(RuntimeError, match="close failed"):
        await cache._close()

    assert string_cache.closed
    assert file_cache.closed


async def test_hybrid_init_closes_string_cache_after_file_cache_failure(mocker):
    mocker.patch.object(StorageConfig, "HYBRID_CACHE_STRING_BACKEND", "inmemory")
    mocker.patch.object(StorageConfig, "HYBRID_CACHE_FILE_BACKEND", "disk")
    string_cache = FakeCache("string")
    file_cache = FakeCache("file", init_error=RuntimeError("init failed"))
    caches = iter([string_cache, file_cache])
    mocker.patch("api.services.cache.create_cache", side_effect=lambda *args: next(caches))

    cache = HybridCache(0, "test")
    with pytest.raises(RuntimeError, match="init failed"):
        await cache._init()

    assert string_cache.closed
    assert file_cache.closed


async def test_valkey_init_closes_client_after_ping_failure(mocker):
    client = mocker.Mock()
    client.ping = mocker.AsyncMock(side_effect=RuntimeError("ping failed"))
    client.close = mocker.AsyncMock()
    mocker.patch("api.services.cache.ValKeyCache.Valkey", return_value=client)

    cache = ValKeyCache(0, "test")
    with pytest.raises(RuntimeError, match="ping failed"):
        await cache._init()

    client.close.assert_awaited_once()
