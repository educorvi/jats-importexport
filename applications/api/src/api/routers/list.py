from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request

from api.auth import APIKeyLevel, Permission
from api.config import APIConfig
from api.models import (
    HTTP500InternalServerError,
    ListArticlesResponse,
    ListBatching,
    ListFachbereicheResponse,
    ListFachbereicheTreeResponse,
    ListFachbereichWithSachgebiete,
    ListSachgebieteResponse,
)
from api.services import list as list_service

router = APIRouter(tags=["List"], prefix="/list")


@router.get(
    "/",
    operation_id="list_articles",
    response_model=ListArticlesResponse,
    responses={
        500: {"model": HTTP500InternalServerError},
    },
    description="List articles in the storage system. Filtering and batching are supported.",
)
async def list_articles(
    request: Request,
    api_key_level: APIKeyLevel = Depends(Permission.READ.check),
    fachbereiche: Annotated[list[str] | None, Query()] = None,
    sachgebiete: Annotated[list[str] | None, Query()] = None,
    organisationseinheiten: Annotated[list[str] | None, Query()] = ["DGUV"],
    rubriken: Annotated[list[str] | None, Query()] = None,
    modified_since: Annotated[
        datetime | None,
        Query(
            description="Only include articles modified since this date",
            openapi_examples={
                "none": {"summary": "No filter", "value": None},
                "date": {"summary": "Date only", "description": "Assumes time 00:00:00 (UTC)", "value": "2026-01-01"},
                "datetime": {
                    "summary": "Date and time",
                    "description": "Specify date and time in UTC",
                    "value": "2026-01-01T12:30:00",
                },
                "timezone": {
                    "summary": "Date and time with timezone",
                    "description": "Specify date and time with timezone offset",
                    "value": "2026-01-01T12:30:00+02:00",
                },
            },
        ),
    ] = None,
    get_webcodes: Annotated[
        bool, Query(description="Whether to list the webcodes for the articles instead of their paths")
    ] = False,
    batch_start: Annotated[int, Query(ge=0, description="Zero-based index of the first article in the batch")] = 0,
    batch_size: Annotated[
        int,
        Query(
            ge=1,
            le=APIConfig.LIST_BATCH_SIZE,
            description="Number of articles to return",
        ),
    ] = APIConfig.LIST_BATCH_SIZE,
):
    articles, count = await list_service.list_articles(
        api_key_level,
        fachbereiche,
        sachgebiete,
        organisationseinheiten,
        rubriken,
        modified_since,
        get_webcodes,
        batch_start,
        batch_size,
    )
    last_batch_start = ((count - 1) // batch_size) * batch_size if count else 0

    def batch_url(start: int) -> str:
        base_url = request.url.remove_query_params(["batch_start", "batch_size"])
        return str(base_url.include_query_params(batch_start=start, batch_size=batch_size))

    batching = ListBatching(
        current=batch_url(batch_start),
        next=batch_url(batch_start + batch_size) if batch_start + batch_size < count else None,
        previous=batch_url(max(0, batch_start - batch_size)) if batch_start > 0 else None,
        first=batch_url(0),
        last=batch_url(last_batch_start),
    )
    return ListArticlesResponse(
        articles=articles,
        count=count,
        batching=batching,
    )


@router.get(
    "/fachbereiche",
    response_model=ListFachbereicheResponse,
    responses={
        500: {"model": HTTP500InternalServerError},
    },
    description="Returns a list of Fachbereiche",
)
async def list_fachbereiche(
    request: Request,
):
    fachbereiche = await list_service.list_fachbereiche()
    return ListFachbereicheResponse(
        fachbereiche=fachbereiche,
    )


@router.get(
    "/fachbereiche/tree",
    response_model=ListFachbereicheTreeResponse,
    responses={
        500: {"model": HTTP500InternalServerError},
    },
    description="Returns a tree structure of Fachbereiche and their associated Sachgebiete",
)
async def list_fachbereiche_tree(
    request: Request,
):
    fachbereiche_tree = await list_service.list_fachbereiche_tree()
    return ListFachbereicheTreeResponse(
        fachbereiche=[
            ListFachbereichWithSachgebiete(fachbereich=fb, sachgebiete=sg) for fb, sg in fachbereiche_tree.items()
        ]
    )


@router.get(
    "/sachgebiete",
    response_model=ListSachgebieteResponse,
    responses={
        500: {"model": HTTP500InternalServerError},
    },
    description="Returns a list of Sachgebiete",
)
async def list_sachgebiete(
    request: Request,
    fachbereich: str | None = None,
):
    sachgebiete = await list_service.list_sachgebiete(fachbereich=fachbereich)
    return ListSachgebieteResponse(
        sachgebiete=sachgebiete,
    )
