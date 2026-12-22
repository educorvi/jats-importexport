import logging
import os

from dotenv import load_dotenv

load_dotenv()

logger = logging.getLogger(__name__)


class APIConfig:
    HOST: str = os.environ.get("API_HOST", "0.0.0.0")
    PORT: int = int(os.environ.get("API_PORT", 8000))
    METRICS_PORT: int = int(os.environ.get("API_METRICS_PORT", 8222))
    RELOAD: bool = os.environ.get("API_RELOAD", "false").lower() in ("true", "1", "t")
    WORKERS: int = int(os.environ.get("API_WORKERS", 1))
    CORS_ORIGINS: list[str] = [origin.strip() for origin in os.environ.get("API_CORS_ORIGINS", "*").split(",")]
    API_KEY: str | None = os.environ.get("API_KEY") or None
    API_KEY_MANAGER_URL: str | None = os.environ.get("API_KEY_MANAGER_URL") or None
    API_KEY_MANAGER_API_ID: str | None = os.environ.get("API_KEY_MANAGER_API_ID") or None
    API_KEY_MANAGER_API_ID_EXTERNAL: str | None = os.environ.get("API_KEY_MANAGER_API_ID_EXTERNAL") or None
    LIST_BATCH_SIZE: int = int(os.environ.get("API_LIST_BATCH_SIZE", 200))
    # Validate uploaded JATS XML against the XSD schema
    VALIDATE_UPLOAD_XML: bool = os.environ.get("API_VALIDATE_UPLOAD_XML", "true").lower() in ("true", "1", "t")
    API_EXTERNAL_EXPORT_ALLOWED_STATUSES: list[str] = [
        status.strip() for status in os.environ.get("API_EXTERNAL_EXPORT_ALLOWED_STATUSES", "veröffentlicht").split(",")
    ]
    API_TITLE: str = "JATS Import/Export API"
    API_DESCRIPTION: str = (
        "An API for uploading JATS documents, importing them to different storage backends"
        " (e.g. Plone), and converting them to various formats."
    )
    LOG_LEVEL: str = os.environ.get("API_LOG_LEVEL", "INFO")
    API_VERSION: str = os.environ.get("BUILD_VERSION", "0.0.0")


if os.environ.get("REDIS_HOST") is not None:
    logger.warning("Env var 'REDIS_HOST' is deprecated. Please use 'VALKEY_HOST' instead.")


class StorageConfig:
    STORAGE_ADAPTER: str = os.environ.get("STORAGE_ADAPTER", "plone")
    CONTAINER: str = os.environ.get("STORAGE_CONTAINER", "jats-file")
    # Maximum number of files allowed in the uploaded ZIP archive
    MAX_ZIP_FILE_COUNT: int = int(os.environ.get("MAX_ZIP_FILE_COUNT", 10000))
    # Maximum total uncompressed size of the uploaded ZIP archive (default: 512 MB)
    MAX_ZIP_UNCOMPRESSED_SIZE: int = int(os.environ.get("MAX_ZIP_UNCOMPRESSED_SIZE", 512 * 1024 * 1024))
    # Options: inmemory, valkey, plone, hybrid
    CACHE_IMPLEMENTATION: str = os.environ.get("CACHE_IMPLEMENTATION", "inmemory")
    PLONE_CACHE_USER: str | None = os.environ.get("PLONE_CACHE_USER")
    PLONE_CACHE_PASSWORD: str | None = os.environ.get("PLONE_CACHE_PASSWORD")
    PLONE_CACHE_PATH: str | None = os.environ.get("PLONE_CACHE_PATH")
    PLONE_CACHE_BASE_URL: str | None = os.environ.get("PLONE_CACHE_BASE_URL")
    HYBRID_CACHE_STRING_BACKEND: str | None = os.environ.get("HYBRID_CACHE_STRING_BACKEND")
    HYBRID_CACHE_FILE_BACKEND: str | None = os.environ.get("HYBRID_CACHE_FILE_BACKEND")
    VALKEY_HOST: str = os.environ.get("VALKEY_HOST") or os.environ.get("REDIS_HOST", "localhost")
    VALKEY_DB_EXPORT: int = int(os.environ.get("VALKEY_DB_EXPORT", 0))
    VALKEY_DB_EXPORT_STATE: int = int(os.environ.get("VALKEY_DB_EXPORT_STATE", 1))
    VALKEY_DB_EXPORT_PARTIAL: int = int(os.environ.get("VALKEY_DB_EXPORT_PARTIAL", 2))
    DISK_CACHE_DIR: str | None = os.environ.get("DISK_CACHE_DIR")
