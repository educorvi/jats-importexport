import logging

from api.config import StorageConfig
from api.services.cache.CacheInterface import CacheInterface
from api.services.cache.InMemoryCache import InMemoryCache
from api.services.cache.PloneFilecache import PloneFilecache
from api.services.cache.ValKeyCache import ValKeyCache

logger = logging.getLogger(__name__)


def __create_cache(cache_id: int, cache_name: str) -> CacheInterface:
    match StorageConfig.CACHE_IMPLEMENTATION:
        case "valkey":
            logger.info(f"Using ValKey cache implementation for cache {cache_id}")
            return ValKeyCache(cache_id, cache_name)
        case "inmemory":
            logger.info(f"Using InMemory cache implementation for cache {cache_id}")
            return InMemoryCache(cache_id, cache_name)
        case "plone_filecache":
            logger.info(f"Using PloneFilecache cache implementation for cache {cache_id}")
            return PloneFilecache(cache_id, cache_name)
        case _:
            raise ValueError(
                f'Invalid cache implementation "{StorageConfig.CACHE_IMPLEMENTATION}". Supported options: inmemory, valkey, plone_filecache'  # noqa: E501
            )


async def init_caches():
    for cache in ALL_CACHES:
        try:
            await cache.init()
        except Exception as e:  # noqa: E722
            logger.fatal("Cache client init failed:")
            logger.exception(e)
            exit(1)


async def close_caches():
    for cache in ALL_CACHES:
        try:
            await cache.close()
        except Exception as e:  # noqa: E722
            logger.warning("Cache client close failed:")
            logger.exception(e)


EXPORT_CACHE = __create_cache(StorageConfig.VALKEY_DB_EXPORT, "EXPORT_CACHE")
EXPORT_STATE_CACHE = __create_cache(StorageConfig.VALKEY_DB_EXPORT_STATE, "EXPORT_STATE_CACHE")
PARTIAL_EXPORT_CACHE = __create_cache(StorageConfig.VALKEY_DB_EXPORT_PARTIAL, "PARTIAL_EXPORT_CACHE")
ALL_CACHES = [EXPORT_CACHE, EXPORT_STATE_CACHE, PARTIAL_EXPORT_CACHE]
