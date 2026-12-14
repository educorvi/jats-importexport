import asyncio
from datetime import datetime

from fastapi import HTTPException

from api.services.common import get_adapter_instance


async def list_articles(
    fachbereiche: list[str] | None = None,
    sachgebiete: list[str] | None = None,
    organisationseinheiten: list[str] | None = None,
    rubriken: list[str] | None = None,
    modified_since: datetime | None = None,
    get_webcodes: bool = False,
    batch_start: int = 0,
    batch_size: int | None = None,
) -> tuple[list[str], int]:
    adapter_instance = get_adapter_instance()
    try:
        return await asyncio.to_thread(
            adapter_instance.list_articles,
            fachbereiche,
            sachgebiete,
            organisationseinheiten,
            rubriken,
            modified_since,
            get_webcodes,
            batch_start,
            batch_size,
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error listing articles: {e}")


async def list_fachbereiche():
    adapter_instance = get_adapter_instance()
    try:
        return await asyncio.to_thread(adapter_instance.list_fachbereiche)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error listing Fachbereiche: {e}")


async def list_fachbereiche_tree():
    adapter_instance = get_adapter_instance()
    try:
        return await asyncio.to_thread(adapter_instance.list_fachbereiche_tree)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error listing Fachbereiche tree: {e}")


async def list_sachgebiete(fachbereich: str | None = None):
    adapter_instance = get_adapter_instance()
    try:
        return await asyncio.to_thread(adapter_instance.list_sachgebiete, fachbereich)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error listing Sachgebiete: {e}")
