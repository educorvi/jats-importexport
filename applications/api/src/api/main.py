"""Entrypoint API application module for jats-importexport."""

import argparse
import json
import logging
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware
from prometheus_fastapi_instrumentator import Instrumentator

from .auth import Permission
from .config import APIConfig
from .logging import setup_logging
from .routers import cache_management, export, export_async, export_partial, list, media, modify, status, upload
from .services.cache import close_caches, init_caches

logger = logging.getLogger(__name__)


def create_app() -> FastAPI:
    """Create and configure the FastAPI application instance."""

    setup_logging()

    if not APIConfig.API_KEY and not (APIConfig.API_KEY_MANAGER_URL and APIConfig.API_KEY_MANAGER_API_ID):
        logger.warning(
            "No authentication provider is configured — protected endpoints will reject all requests. "
            "Configure API_KEY or the API key manager to authorize requests."
        )

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncGenerator[None]:
        caches_initialized = False
        try:
            await init_caches()
            caches_initialized = True
            yield
        finally:
            if caches_initialized:
                await close_caches()

    app = FastAPI(
        title=APIConfig.API_TITLE,
        description=APIConfig.API_DESCRIPTION,
        openapi_tags=[
            {
                "name": "Status",
                "description": "Check API health and version.",
            },
            {
                "name": "List",
                "description": "Browse stored articles and available subject classifications.",
            },
            {
                "name": "Export",
                "description": "Export articles as JATS, HTML, Markdown, or PDF, or retrieve their metadata.",
            },
            {
                "name": "Partial Export",
                "description": "Export parts of articles as JATS, HTML, Markdown, or PDF.",
            },
            {
                "name": "Export Async",
                "description": (
                    "Use `GET /export/async/{type}` with exactly one query parameter: `path` or `webcode`."
                    " If the export type is already cached, the endpoint returns `200 OK` and the exported"
                    " document (HTML and front matter, or a PDF download). Otherwise, it starts a background export and"
                    " returns `202 Accepted`."
                    "\n\nPoll the same endpoint with the same query parameters until it returns"
                    " `200 OK`. Requests made while the export is running return `202 Accepted`."
                    " If a background export fails, a subsequent request starts another attempt."
                ),
            },
            {
                "name": "Upload",
                "description": "Import JATS XML, ZIP archives, or DOCX documents into storage.",
            },
            {
                "name": "Modify",
                "description": "Postprocessing of imported articles.",
            },
            {
                "name": "Cache Management",
                "description": "Inspect cache status and clear cached exports.",
            },
        ],
        version=APIConfig.API_VERSION,
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=APIConfig.CORS_ORIGINS,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    app.include_router(status.router)
    app.include_router(media.router)
    app.include_router(list.router, dependencies=[Depends(Permission.READ.check)])
    app.include_router(export.router, dependencies=[Depends(Permission.READ.check)])
    app.include_router(export_partial.router, dependencies=[Depends(Permission.READ.check)])
    app.include_router(export_async.router, dependencies=[Depends(Permission.READ.check)])
    app.include_router(upload.router, dependencies=[Depends(Permission.WRITE.check)])
    app.include_router(modify.router, dependencies=[Depends(Permission.WRITE.check)])
    app.include_router(cache_management.router, dependencies=[Depends(Permission.READ.check)])
    return app


app = create_app()
Instrumentator().instrument(
    app,
    metric_namespace="vur",
    metric_subsystem="hub",
)


def export_openapi() -> None:
    """Console script entry point – run with ``uv run export-openapi``."""
    parser = argparse.ArgumentParser(description="Export the FastAPI OpenAPI schema as JSON.")
    parser.add_argument(
        "output",
        nargs="?",
        default="openapi.json",
        help="Output file path for the generated OpenAPI JSON.",
    )
    parser.add_argument(
        "--indent",
        type=int,
        default=2,
        help="JSON indentation to use for the generated schema.",
    )
    args = parser.parse_args()

    output_path = Path(args.output)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(f"{json.dumps(app.openapi(), indent=args.indent)}\n", encoding="utf-8")
