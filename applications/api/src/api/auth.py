"""API key authentication dependency."""

import logging
import secrets
from enum import Enum, StrEnum
from typing import NoReturn

import httpx
from fastapi import HTTPException, Security
from fastapi.security import APIKeyHeader

from .config import APIConfig

logger = logging.getLogger(__name__)

_api_key_header = APIKeyHeader(name="X-API-Key", auto_error=False)


class APIKeyLevel(Enum):
    API_KEY = 0
    MANAGER_INTERNAL = 1
    MANAGER_EXTERNAL = 2

    @staticmethod
    def get_all() -> list["APIKeyLevel"]:
        return [APIKeyLevel.API_KEY, APIKeyLevel.MANAGER_INTERNAL, APIKeyLevel.MANAGER_EXTERNAL]

    def satisfies(self, level: "APIKeyLevel") -> bool:
        return self.value <= level.value

    def get_bit_flag(self) -> int:
        return 1 << self.value

    @staticmethod
    def get_bit_flags(levels: list["APIKeyLevel"]) -> int:
        flags = 0
        for level in levels:
            flags |= level.get_bit_flag()
        return flags

    def is_in_bit_flag(self, audience: int) -> bool:
        return (self.get_bit_flag() & audience) != 0


class Permission(StrEnum):
    """Permission levels for API key authentication.

    Usage in API routers / endpoints:
        from fastapi import Depends
        from api.auth import Permission
        @router.get("/items", dependencies=[Depends(Permission.READ.check)])
        @router.post("/items", dependencies=[Depends(Permission.WRITE.check)])
        @router.delete("/items", dependencies=[Depends(Permission.MANAGE.check)])
    """

    READ = "read"
    WRITE = "write"
    MANAGE = "manage"

    async def check(self, api_key: str | None = Security(_api_key_header)) -> APIKeyLevel:
        """Validate the X-API-Key header for the requested permission.

        A matching static API_KEY or approval from the configured key manager is required.
        Requests are rejected when no authentication provider is configured.
        Raises HTTP 401 on failure.
        """
        if APIConfig.API_KEY and api_key and secrets.compare_digest(api_key, APIConfig.API_KEY):
            return APIKeyLevel.API_KEY
        if APIConfig.API_KEY_MANAGER_URL:
            api_ids = [x for x in [APIConfig.API_KEY_MANAGER_API_ID, APIConfig.API_KEY_MANAGER_API_ID_EXTERNAL] if x]
            if not api_ids:
                self._raise_401()
            try:
                async with httpx.AsyncClient() as client:
                    request = await client.post(
                        APIConfig.API_KEY_MANAGER_URL.rstrip("/") + "/api/key/check/multiple",
                        json={"api_ids": api_ids, "api_key": api_key, "permission": self},
                    )
                if request.status_code >= 400:
                    logger.error("API key check failed: %s", request.json())
                    self._raise_500()
                if not request.json().get("valid"):
                    self._raise_401()
                api_permissions = request.json().get("apis")
                if APIConfig.API_KEY_MANAGER_API_ID and api_permissions.get(APIConfig.API_KEY_MANAGER_API_ID):
                    return APIKeyLevel.MANAGER_INTERNAL
                if APIConfig.API_KEY_MANAGER_API_ID_EXTERNAL and api_permissions.get(
                    APIConfig.API_KEY_MANAGER_API_ID_EXTERNAL
                ):
                    return APIKeyLevel.MANAGER_EXTERNAL
                self._raise_401()
            except httpx.RequestError as e:
                logger.error("API key check failed: %s", e)
                self._raise_500()
        self._raise_401()

    def _raise_401(self) -> NoReturn:
        raise HTTPException(status_code=401, detail="Invalid or missing API key or insufficient privileges.")

    def _raise_500(self) -> NoReturn:
        raise HTTPException(status_code=500, detail="Internal error while checking API key")
