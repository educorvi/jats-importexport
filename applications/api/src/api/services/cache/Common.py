import hashlib
import json

from api.auth import APIKeyLevel
from api.services.cache.CacheInterface import ExportType


def get_path_prefix(path: str) -> str:
    return f"cache-{hashlib.sha256(path.encode('utf-8')).hexdigest()}-"


def get_path_and_export_type_prefix(path: str, export_type: ExportType) -> str:
    return f"{get_path_prefix(path)}{export_type.value}-"


def _get_sub_digest(path: str, export_type: ExportType, sub_path: str) -> str:
    key = json.dumps([path, export_type.value, sub_path]).encode("utf-8")
    return hashlib.sha256(key).hexdigest()


def get_cache_key(path: str, export_type: ExportType, audience_flags: int, sub_path: str = "") -> str:
    return (
        f"{get_path_and_export_type_prefix(path, export_type)}"
        f"{audience_flags}-{_get_sub_digest(path, export_type, sub_path)}"
    )


def get_audience_flags_for_level(api_key_level: APIKeyLevel) -> list[int]:
    return [
        audience_flags
        for audience_flags in range(1, 1 << len(APIKeyLevel.get_all()))
        if api_key_level.is_in_bit_flag(audience_flags)
    ]


def is_cache_key_for_level(
    key: str, path: str, export_type: ExportType, api_key_level: APIKeyLevel, sub_path: str = ""
) -> bool:
    prefix = get_path_and_export_type_prefix(path, export_type)
    if not key.startswith(prefix):
        return False
    audience_flags, _, digest = key.removeprefix(prefix).partition("-")
    return (
        digest == _get_sub_digest(path, export_type, sub_path)
        and audience_flags.isdigit()
        and api_key_level.is_in_bit_flag(int(audience_flags))
    )
