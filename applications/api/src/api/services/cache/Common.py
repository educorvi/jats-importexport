import hashlib
import json

from api.services.cache.CacheInterface import ExportType


def get_path_prefix(path: str) -> str:
    return f"cache-{hashlib.sha256(path.encode('utf-8')).hexdigest()}-"


def get_path_and_export_type_prefix(path: str, export_type: ExportType) -> str:
    return f"{get_path_prefix(path)}{export_type.value}-"


def get_cache_key(path: str, export_type: ExportType, sub_path: str = "") -> str:
    key = json.dumps([path, export_type.value, sub_path]).encode("utf-8")
    return f"{get_path_and_export_type_prefix(path, export_type)}{hashlib.sha256(key).hexdigest()}"
