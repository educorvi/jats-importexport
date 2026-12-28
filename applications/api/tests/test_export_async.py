from fastapi import BackgroundTasks, FastAPI
from httpx import ASGITransport, AsyncClient
import pytest

from api.auth import APIKeyLevel, Permission
from api.models import HtmlDocumentResponse, JatsDocumentResponse, MarkdownDocumentResponse
from api.routers.export_async import router
from api.services.export_async.export_async import (
    async_export_status,
    html_export_async,
    jats_export_async,
    md_export_async,
    pdf_export_async,
)
from api.services.cache import EXPORT_CACHE, EXPORT_STATE_CACHE
from api.services.cache.CacheInterface import ExportState, ExportType


def _html_export_writing_cache(document_for_level):
    """Stands in for html_export, which writes the export cache itself on success."""

    async def export(path, api_key_level, include_edit_links=False):
        document = document_for_level(api_key_level)
        await EXPORT_CACHE.set_html(
            path,
            [api_key_level],
            include_edit_links,
            document.toc,
            document.header,
            document.metadata,
            document.content,
        )
        return document

    return export


def _jats_export_writing_cache(jats):
    """Stands in for jats_export, which writes the export cache itself on success."""

    async def export(path, api_key_level):
        await EXPORT_CACHE.set(path, [api_key_level], ExportType.JATS, jats)
        return JatsDocumentResponse(jats=jats)

    return export


def _md_export_writing_cache(md):
    """Stands in for md_export, which writes the export cache itself on success."""

    async def export(path, api_key_level, include_edit_links=False):
        await EXPORT_CACHE.set_md(path, [api_key_level], include_edit_links, md)
        return MarkdownDocumentResponse(md=md)

    return export


def _pdf_export_writing_cache(content, filename):
    """Stands in for pdf_export, which writes the export cache itself on success."""

    async def export(path, api_key_level):
        await EXPORT_CACHE.set_pdf(path, [api_key_level], content, filename)
        return content, filename

    return export


@pytest.mark.parametrize("include_edit_links", [False, True])
async def test_html_variants_have_independent_tasks_and_caches(mocker, include_edit_links):
    export_type = ExportType.HTML_EDIT_LINKS if include_edit_links else ExportType.HTML
    other_type = ExportType.HTML if include_edit_links else ExportType.HTML_EDIT_LINKS
    await EXPORT_STATE_CACHE.set("article", [APIKeyLevel.API_KEY], other_type, ExportState.RUNNING.value)
    await EXPORT_CACHE.set_html("article", [APIKeyLevel.API_KEY], not include_edit_links, "other toc", "other header", "other metadata", "other html")
    document = HtmlDocumentResponse(toc="requested toc", header="requested header", metadata="requested metadata", content="requested html")
    exporter = mocker.patch(
        "api.services.export_async.export_async.html_export",
        side_effect=_html_export_writing_cache(lambda _level: document),
    )
    tasks = BackgroundTasks()

    assert await html_export_async("article", APIKeyLevel.API_KEY, tasks, include_edit_links) is None
    assert await async_export_status("article", APIKeyLevel.API_KEY, export_type) == ExportState.RUNNING
    duplicate = BackgroundTasks()
    assert await html_export_async("article", APIKeyLevel.API_KEY, duplicate, include_edit_links) is None
    assert duplicate.tasks == []
    await tasks()

    exporter.assert_awaited_once_with("article", APIKeyLevel.API_KEY, include_edit_links)
    assert await async_export_status("article", APIKeyLevel.API_KEY, export_type) == ExportState.COMPLETE
    assert await async_export_status("article", APIKeyLevel.API_KEY, other_type) == ExportState.RUNNING
    cached_tasks = BackgroundTasks()
    assert await html_export_async("article", APIKeyLevel.API_KEY, cached_tasks, include_edit_links) == document
    assert cached_tasks.tasks == []
    assert await EXPORT_CACHE.get_html("article", APIKeyLevel.API_KEY, not include_edit_links) == {
        "header": "other header",
        "toc": "other toc",
        "metadata": "other metadata",
        "content": "other html"
    }


async def test_html_export_is_cached_per_audience(mocker):
    internal_document = HtmlDocumentResponse(toc="toc", header="header", metadata="metadata", content="internal")
    external_document = HtmlDocumentResponse(toc="toc", header="header", metadata="metadata", content="external")
    exporter = mocker.patch(
        "api.services.export_async.export_async.html_export",
        side_effect=_html_export_writing_cache(
            lambda level: internal_document if level == APIKeyLevel.MANAGER_INTERNAL else external_document
        ),
    )
    tasks = BackgroundTasks()
    assert await html_export_async("article", APIKeyLevel.MANAGER_INTERNAL, tasks) is None
    await tasks()

    assert await html_export_async("article", APIKeyLevel.MANAGER_INTERNAL, BackgroundTasks()) == internal_document
    assert await html_export_async("article", APIKeyLevel.MANAGER_EXTERNAL, BackgroundTasks()) is None
    assert await async_export_status("article", APIKeyLevel.MANAGER_EXTERNAL, ExportType.HTML) == ExportState.RUNNING


async def test_html_edit_link_failure_can_be_retried(mocker):
    document = HtmlDocumentResponse(toc="toc", header="header", metadata="metadata", content="content")
    attempts = 0
    write_cache = _html_export_writing_cache(lambda _level: document)

    async def flaky_export(path, api_key_level, include_edit_links=False):
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            raise RuntimeError("render failed")
        return await write_cache(path, api_key_level, include_edit_links)

    mocker.patch("api.services.export_async.export_async.html_export", side_effect=flaky_export)
    tasks = BackgroundTasks()
    assert await html_export_async("article", APIKeyLevel.API_KEY, tasks, True) is None
    await tasks()
    assert await async_export_status("article", APIKeyLevel.API_KEY, ExportType.HTML_EDIT_LINKS) == ExportState.FAILED
    assert await async_export_status("article", APIKeyLevel.API_KEY, ExportType.HTML) is None
    assert await EXPORT_CACHE.get_html("article", APIKeyLevel.API_KEY, True) is None

    retry = BackgroundTasks()
    assert await html_export_async("article", APIKeyLevel.API_KEY, retry, True) is None
    await retry()
    assert await async_export_status("article", APIKeyLevel.API_KEY, ExportType.HTML_EDIT_LINKS) == ExportState.COMPLETE
    assert await html_export_async("article", APIKeyLevel.API_KEY, BackgroundTasks(), True) == document


@pytest.mark.parametrize("params, include_edit_links", [({}, False), ({"include_edit_links": "true"}, True)])
async def test_html_async_endpoint_edit_links(mocker, params, include_edit_links):
    document = HtmlDocumentResponse(toc="toc", header="header", metadata="metadata", content="content")
    exporter = mocker.patch(
        "api.services.export_async.export_async.html_export",
        side_effect=_html_export_writing_cache(lambda _level: document),
    )
    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[Permission.READ.check] = lambda: APIKeyLevel.API_KEY
    query = {"path": "article", **params}

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        assert (await client.get("/export/async/html", params=query)).status_code == 202
        response = await client.get("/export/async/html", params=query)
        assert response.status_code == 200
        assert response.json() == document.model_dump()
        exporter.assert_awaited_once_with("article", APIKeyLevel.API_KEY, include_edit_links)
        export_type = "html_edit_links" if include_edit_links else "html"
        status = await client.get("/export/async/status", params={"path": "article", "export_type": export_type})
        assert status.status_code == 200
        assert status.json() == {"status": "Completed"}


async def test_jats_export_is_cached_and_deduplicates_running_tasks(mocker):
    document = JatsDocumentResponse(jats="<article>cached</article>")
    exporter = mocker.patch(
        "api.services.export_async.export_async.jats_export",
        side_effect=_jats_export_writing_cache(document.jats),
    )
    tasks = BackgroundTasks()

    assert await jats_export_async("article", APIKeyLevel.API_KEY, tasks) is None
    assert await async_export_status("article", APIKeyLevel.API_KEY, ExportType.JATS) == ExportState.RUNNING
    duplicate = BackgroundTasks()
    assert await jats_export_async("article", APIKeyLevel.API_KEY, duplicate) is None
    assert duplicate.tasks == []
    await tasks()

    exporter.assert_awaited_once_with("article", APIKeyLevel.API_KEY)
    assert await async_export_status("article", APIKeyLevel.API_KEY, ExportType.JATS) == ExportState.COMPLETE
    assert await jats_export_async("article", APIKeyLevel.API_KEY, BackgroundTasks()) == document


async def test_jats_export_failure_can_be_retried(mocker):
    attempts = 0
    write_cache = _jats_export_writing_cache("<article>retry</article>")

    async def flaky_export(path, api_key_level):
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            raise RuntimeError("render failed")
        return await write_cache(path, api_key_level)

    mocker.patch("api.services.export_async.export_async.jats_export", side_effect=flaky_export)
    tasks = BackgroundTasks()
    assert await jats_export_async("article", APIKeyLevel.API_KEY, tasks) is None
    await tasks()
    assert await async_export_status("article", APIKeyLevel.API_KEY, ExportType.JATS) == ExportState.FAILED

    retry = BackgroundTasks()
    assert await jats_export_async("article", APIKeyLevel.API_KEY, retry) is None
    await retry()
    assert await async_export_status("article", APIKeyLevel.API_KEY, ExportType.JATS) == ExportState.COMPLETE
    assert await jats_export_async("article", APIKeyLevel.API_KEY, BackgroundTasks()) == JatsDocumentResponse(
        jats="<article>retry</article>"
    )


@pytest.mark.parametrize("include_edit_links", [False, True])
async def test_md_variants_have_independent_tasks_and_caches(mocker, include_edit_links):
    export_type = ExportType.MD_EDIT_LINKS if include_edit_links else ExportType.MD
    other_type = ExportType.MD if include_edit_links else ExportType.MD_EDIT_LINKS
    await EXPORT_STATE_CACHE.set("article", [APIKeyLevel.API_KEY], other_type, ExportState.RUNNING.value)
    await EXPORT_CACHE.set_md("article", [APIKeyLevel.API_KEY], not include_edit_links, "other markdown")
    document = MarkdownDocumentResponse(md="requested markdown")
    exporter = mocker.patch(
        "api.services.export_async.export_async.md_export",
        side_effect=_md_export_writing_cache(document.md),
    )
    tasks = BackgroundTasks()

    assert await md_export_async("article", APIKeyLevel.API_KEY, tasks, include_edit_links) is None
    assert await async_export_status("article", APIKeyLevel.API_KEY, export_type) == ExportState.RUNNING
    duplicate = BackgroundTasks()
    assert await md_export_async("article", APIKeyLevel.API_KEY, duplicate, include_edit_links) is None
    assert duplicate.tasks == []
    await tasks()

    exporter.assert_awaited_once_with("article", APIKeyLevel.API_KEY, include_edit_links)
    assert await async_export_status("article", APIKeyLevel.API_KEY, export_type) == ExportState.COMPLETE
    assert await async_export_status("article", APIKeyLevel.API_KEY, other_type) == ExportState.RUNNING
    cached_tasks = BackgroundTasks()
    assert await md_export_async("article", APIKeyLevel.API_KEY, cached_tasks, include_edit_links) == document
    assert cached_tasks.tasks == []
    assert await EXPORT_CACHE.get_md("article", APIKeyLevel.API_KEY, not include_edit_links) == "other markdown"


@pytest.mark.parametrize("params, include_edit_links", [({}, False), ({"include_edit_links": "true"}, True)])
async def test_md_async_endpoint_edit_links(mocker, params, include_edit_links):
    document = MarkdownDocumentResponse(md="markdown")
    exporter = mocker.patch(
        "api.services.export_async.export_async.md_export",
        side_effect=_md_export_writing_cache(document.md),
    )
    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[Permission.READ.check] = lambda: APIKeyLevel.API_KEY
    query = {"path": "article", **params}

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        assert (await client.get("/export/async/md", params=query)).status_code == 202
        response = await client.get("/export/async/md", params=query)
        assert response.status_code == 200
        assert response.json() == document.model_dump()
        exporter.assert_awaited_once_with("article", APIKeyLevel.API_KEY, include_edit_links)
        export_type = "md_edit_links" if include_edit_links else "md"
        status = await client.get("/export/async/status", params={"path": "article", "export_type": export_type})
        assert status.status_code == 200
        assert status.json() == {"status": "Completed"}


async def test_jats_async_endpoint(mocker):
    document = JatsDocumentResponse(jats="<article>jats</article>")
    exporter = mocker.patch(
        "api.services.export_async.export_async.jats_export",
        side_effect=_jats_export_writing_cache(document.jats),
    )
    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[Permission.READ.check] = lambda: APIKeyLevel.API_KEY

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        assert (await client.get("/export/async/jats", params={"path": "article"})).status_code == 202
        response = await client.get("/export/async/jats", params={"path": "article"})
        assert response.status_code == 200
        assert response.json() == document.model_dump()
        exporter.assert_awaited_once_with("article", APIKeyLevel.API_KEY)


async def test_pdf_running_does_not_queue_another_export():
    await EXPORT_STATE_CACHE.set("article", [APIKeyLevel.API_KEY], ExportType.PDF, ExportState.RUNNING.value)
    tasks = BackgroundTasks()

    assert await pdf_export_async("article", APIKeyLevel.API_KEY, tasks) is None
    assert tasks.tasks == []


async def test_pdf_failure_can_be_retried(mocker):
    attempts = 0
    write_cache = _pdf_export_writing_cache(b"%PDF-1.7", "article.pdf")

    async def flaky_export(path, api_key_level):
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            raise RuntimeError("render failed")
        return await write_cache(path, api_key_level)

    exporter = mocker.patch("api.services.export_async.export_async.pdf_export", side_effect=flaky_export)
    tasks = BackgroundTasks()
    assert await pdf_export_async("article", APIKeyLevel.API_KEY, tasks) is None
    assert await EXPORT_STATE_CACHE.get("article", APIKeyLevel.API_KEY, ExportType.PDF) == ExportState.RUNNING.value
    await tasks()
    assert await EXPORT_STATE_CACHE.get("article", APIKeyLevel.API_KEY, ExportType.PDF) == ExportState.FAILED.value
    assert await EXPORT_CACHE.get_pdf("article", APIKeyLevel.API_KEY) is None

    retry = BackgroundTasks()
    assert await pdf_export_async("article", APIKeyLevel.API_KEY, retry) is None
    await retry()
    assert await EXPORT_STATE_CACHE.get("article", APIKeyLevel.API_KEY, ExportType.PDF) == ExportState.COMPLETE.value
    assert await pdf_export_async("article", APIKeyLevel.API_KEY, BackgroundTasks()) == (b"%PDF-1.7", "article.pdf")
    assert exporter.await_count == 2


@pytest.mark.parametrize("state", [None, ExportState.COMPLETE.value])
async def test_pdf_cache_miss_queues_generation(mocker, state):
    if state is not None:
        await EXPORT_STATE_CACHE.set("article", [APIKeyLevel.API_KEY], ExportType.PDF, state)
    exporter = mocker.patch(
        "api.services.export_async.export_async.pdf_export",
        side_effect=_pdf_export_writing_cache(b"pdf", "article.pdf"),
    )
    tasks = BackgroundTasks()
    assert await pdf_export_async("article", APIKeyLevel.API_KEY, tasks) is None
    exporter.assert_not_awaited()
    assert len(tasks.tasks) == 1
    await tasks()
    assert await EXPORT_CACHE.get_pdf("article", APIKeyLevel.API_KEY) == (b"pdf", "article.pdf")
