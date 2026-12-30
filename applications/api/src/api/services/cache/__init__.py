import logging
from collections.abc import Iterable

from api.config import StorageConfig
from api.services.cache.CacheInterface import CacheInterface
from api.services.cache.DiskCache import DiskCache
from api.services.cache.HybridCache import HybridCache
from api.services.cache.InMemoryCache import InMemoryCache
from api.services.cache.PloneFilecache import PloneFilecache  # ty: ignore[deprecated]
from api.services.cache.ValKeyCache import ValKeyCache

logger = logging.getLogger(__name__)


def create_cache(
    cache_id: int,
    cache_name: str,
    clean_on_restart: bool = False,
    cache_implementation: str = StorageConfig.CACHE_IMPLEMENTATION,
) -> CacheInterface:
    match cache_implementation:
        case "valkey":
            logger.info(f"Using ValKey cache implementation for cache {cache_id}")
            return ValKeyCache(cache_id, cache_name, clean_on_restart)
        case "inmemory":
            logger.info(f"Using InMemory cache implementation for cache {cache_id}")
            return InMemoryCache(cache_id, cache_name, clean_on_restart)
        case "plone":
            logger.info(f"Using PloneFilecache cache implementation for cache {cache_id}")
            return PloneFilecache(cache_id, cache_name, clean_on_restart)  # ty: ignore[deprecated]
        case "hybrid":
            logger.info(f"Using Hybrid cache implementation for cache {cache_id}")
            return HybridCache(cache_id, cache_name, clean_on_restart)
        case "disk":
            logger.info(f"Using Disk cache implementation for cache {cache_id}")
            return DiskCache(cache_id, cache_name, clean_on_restart)
        case _:
            raise ValueError(
                f'Invalid cache implementation "{cache_implementation}". Supported options: inmemory, valkey, plone, hybrid, disk'  # noqa: E501
            )


async def init_caches(caches: Iterable[CacheInterface] | None = None) -> None:
    initialized = []
    try:
        for cache in ALL_CACHES if caches is None else caches:
            await cache.init()
            initialized.append(cache)
    except Exception as e:
        logger.fatal("Cache client init failed:")
        logger.exception(e)
        await close_caches(initialized)
        raise


async def close_caches(caches: Iterable[CacheInterface] | None = None) -> None:
    for cache in ALL_CACHES if caches is None else caches:
        try:
            await cache.close()
        except Exception as e:
            logger.warning("Cache client close failed:")
            logger.exception(e)


EXPORT_CACHE = create_cache(StorageConfig.VALKEY_DB_EXPORT, "EXPORT_CACHE")
EXPORT_STATE_CACHE = create_cache(StorageConfig.VALKEY_DB_EXPORT_STATE, "EXPORT_STATE_CACHE", True)
PARTIAL_EXPORT_CACHE = create_cache(StorageConfig.VALKEY_DB_EXPORT_PARTIAL, "PARTIAL_EXPORT_CACHE")
ALL_CACHES = [EXPORT_CACHE, EXPORT_STATE_CACHE, PARTIAL_EXPORT_CACHE]
