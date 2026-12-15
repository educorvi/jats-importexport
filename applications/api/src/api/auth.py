"""API key authentication dependency."""

import logging
import secrets
from enum import StrEnum

import httpx
from fastapi import HTTPException, Security
from fastapi.security import APIKeyHeader

from .config import APIConfig

logger = logging.getLogger(__name__)

_api_key_header = APIKeyHeader(name="X-API-Key", auto_error=False)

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

    async def check(self, api_key: str | None = Security(_api_key_header)) -> None:
        """Validate the X-API-Key header for the requested permission.

        A matching static API_KEY or approval from the configured key manager is required.
        Requests are rejected when no authentication provider is configured.
        Raises HTTP 401 on failure.
        """
        if APIConfig.API_KEY and api_key and secrets.compare_digest(api_key, APIConfig.API_KEY):
            return
        if APIConfig.API_KEY_MANAGER_URL and APIConfig.API_KEY_MANAGER_API_ID:
            try:
                async with httpx.AsyncClient() as client:
                    request = await client.post(
                        APIConfig.API_KEY_MANAGER_URL.rstrip("/") + "/api/key/check",
                        json={"api_id": APIConfig.API_KEY_MANAGER_API_ID, "api_key": api_key, "permission": self},
                    )
                if request.status_code >= 400:
                    logger.error("API key check failed: %s", request.json())
                    raise HTTPException(status_code=500, detail="Internal error while checking API key")
                if request.json().get("valid") is True:
                    return
            except httpx.RequestError as e:
                logger.error("API key check failed: %s", e)

        raise HTTPException(status_code=401, detail="Invalid or missing API key or insufficient privileges.")
