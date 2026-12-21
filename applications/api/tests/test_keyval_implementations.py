import asyncio
import os
from threading import Event

import pytest

from api.auth import APIKeyLevel
from api.config import StorageConfig
from api.services.cache import DiskCache, InMemoryCache, create_cache
from api.services.cache.CacheInterface import ExportState, ExportType

@pytest.fixture(params=[InMemoryCache, DiskCache], ids=["memory", "disk"])
async def cache(request, tmp_path, monkeypatch):
    monkeypatch.setattr(StorageConfig, "DISK_CACHE_DIR", str(tmp_path))
    cache = request.param(0, cache_name="TEST_CACHE")
    await cache.init()
    return cache


async def test_cache_normalizes_paths_and_separates_export_types(cache):
    await cache.set("/articles/one/", [APIKeyLevel.API_KEY], ExportType.MD, "markdown")
    await cache.set("articles/one", [APIKeyLevel.API_KEY], ExportType.JATS, "xml")
    await cache.set("articles/two", [APIKeyLevel.API_KEY], ExportType.MD, "other")

    assert await cache.get("articles/one", APIKeyLevel.API_KEY, ExportType.MD) == "markdown"
    assert await cache.get("/articles/one/", APIKeyLevel.API_KEY, ExportType.JATS) == "xml"
    await cache.set("articles/one", [APIKeyLevel.API_KEY], ExportType.MD, "updated")
    assert await cache.get("/articles/one", APIKeyLevel.API_KEY, ExportType.MD) == "updated"
    assert (await cache.get_cache_status()).model_dump() == {
        "implementation": cache.implementation_name, "items_in_cache": 3,
    }

    await cache.delete("/articles/one/", ExportType.MD)
    assert await cache.get("articles/one", APIKeyLevel.API_KEY, ExportType.MD) is None
    assert await cache.get("articles/one", APIKeyLevel.API_KEY, ExportType.JATS) == "xml"
    assert await cache.get("articles/two", APIKeyLevel.API_KEY, ExportType.MD) == "other"


async def test_delete_path_removes_all_formats_but_preserves_other_paths(cache):
    for export_type in ExportType:
        await cache.set("articles/one", [APIKeyLevel.MANAGER_INTERNAL], export_type, "one")
        await cache.set("articles/one", [APIKeyLevel.MANAGER_EXTERNAL], export_type, "one external")
        await cache.set("articles/two", [APIKeyLevel.MANAGER_EXTERNAL], export_type, "two")

    await cache.delete("/articles/one/", None)
    for export_type in ExportType:
        assert await cache.get("articles/one", APIKeyLevel.MANAGER_INTERNAL, export_type) is None
        assert await cache.get("articles/one", APIKeyLevel.MANAGER_EXTERNAL, export_type) is None
        assert await cache.get("articles/two", APIKeyLevel.MANAGER_EXTERNAL, export_type) == "two"

    await cache.delete("missing", None)
    await cache.delete("missing", ExportType.MD)
    assert (await cache.get_cache_status()).items_in_cache == len(ExportType)
    await cache.delete_all()
    assert (await cache.get_cache_status()).items_in_cache == 0
    for export_type in ExportType:
        assert await cache.get("articles/two", APIKeyLevel.MANAGER_EXTERNAL, export_type) is None


async def test_html_variants_round_trip_independently(cache):
    assert await cache.get_html("article", APIKeyLevel.API_KEY, False) is None
    assert await cache.get_html("article", APIKeyLevel.API_KEY, True) is None
    await cache.set_html("/article/", [APIKeyLevel.API_KEY], False, "<nav>TOC</nav>", "<header>Title</header>", "<meta>Metadata</meta>", "<p>Normal</p>")
    await cache.set_html("article", [APIKeyLevel.API_KEY], True, "<nav>TOC</nav>", "<header>Title</header>", "<meta>Metadata</meta>", '<a href="/edit">Edit</a>')

    assert await cache.get_html("article", APIKeyLevel.API_KEY, False) == {
        "content": "<p>Normal</p>", "header": "<header>Title</header>", "toc": "<nav>TOC</nav>", "metadata": "<meta>Metadata</meta>"
    }
    assert await cache.get_html("/article/", APIKeyLevel.API_KEY, True) == {
        "content": '<a href="/edit">Edit</a>', "header": "<header>Title</header>", "toc": "<nav>TOC</nav>", "metadata": "<meta>Metadata</meta>"
    }
    assert await cache.get_html("article", APIKeyLevel.MANAGER_INTERNAL, False) is None
    await cache.delete("article", ExportType.HTML_EDIT_LINKS)
    assert await cache.get_html("article", APIKeyLevel.API_KEY, True) is None
    assert await cache.get_html("article", APIKeyLevel.API_KEY, False) is not None


async def test_pdf_binary_and_filename_round_trip(cache):
    assert await cache.get_pdf("article", APIKeyLevel.API_KEY) is None
    content = b"%PDF-1.7\n\x00\xff\x80"
    await cache.set_pdf("/article/", [APIKeyLevel.API_KEY], content, "article.pdf")
    assert await cache.get_pdf("article", APIKeyLevel.API_KEY) == (content, "article.pdf")
    await cache.delete("article", ExportType.PDF)
    assert await cache.get_pdf("article", APIKeyLevel.API_KEY) is None


async def test_disk_cache_keeps_export_state_and_html_independent(tmp_path, monkeypatch):
    monkeypatch.setattr(StorageConfig, "DISK_CACHE_DIR", str(tmp_path))
    exports = DiskCache(0, "EXPORT_CACHE")
    states = DiskCache(1, "EXPORT_STATE_CACHE")
    await exports.init()
    await states.init()

    await states.set("article", [APIKeyLevel.API_KEY], ExportType.HTML, ExportState.RUNNING.value)
    assert await exports.get_html("article", APIKeyLevel.API_KEY, False) is None

    await exports.set_html("article", [APIKeyLevel.API_KEY], False, "toc", "header", "metadata", "content")
    await states.set("article", [APIKeyLevel.API_KEY], ExportType.HTML, ExportState.COMPLETE.value)
    assert await states.get("article", APIKeyLevel.API_KEY, ExportType.HTML) == ExportState.COMPLETE.value
    assert await exports.get_html("article", APIKeyLevel.API_KEY, False) == {
        "toc": "toc", "header": "header", "metadata": "metadata", "content": "content",
    }

    await states.delete_all()
    assert await exports.get_html("article", APIKeyLevel.API_KEY, False) is not None


async def test_disk_cache_cleans_existing_entries_on_startup(tmp_path, monkeypatch):
    monkeypatch.setattr(StorageConfig, "DISK_CACHE_DIR", str(tmp_path))
    previous = DiskCache(0, "TEST_CACHE")
    await previous.init()
    await previous.set_md("article", [APIKeyLevel.API_KEY], False, "stale")
    await previous.set_pdf("article", [APIKeyLevel.API_KEY], b"stale", "article.pdf")
    await previous.close()

    cache = DiskCache(0, "TEST_CACHE", clean_on_restart=True)
    await cache.init()

    assert await cache.get_md("article", APIKeyLevel.API_KEY, False) is None
    assert await cache.get_pdf("article", APIKeyLevel.API_KEY) is None


async def test_disk_cache_cleans_entries_on_shutdown(tmp_path, monkeypatch):
    monkeypatch.setattr(StorageConfig, "DISK_CACHE_DIR", str(tmp_path))
    cache = DiskCache(0, "TEST_CACHE", clean_on_restart=True)
    await cache.init()
    await cache.set_md("article", [APIKeyLevel.API_KEY], False, "cached")
    await cache.set_pdf("article", [APIKeyLevel.API_KEY], b"cached", "article.pdf")
    await cache.close()

    reopened = DiskCache(0, "TEST_CACHE")
    await reopened.init()

    assert await reopened.get_md("article", APIKeyLevel.API_KEY, False) is None
    assert await reopened.get_pdf("article", APIKeyLevel.API_KEY) is None


async def test_cache_closes_and_logs_when_shutdown_cleanup_fails(mocker, caplog):
    cache = InMemoryCache(0, "TEST_CACHE", clean_on_restart=True)
    await cache.init()
    delete_all = mocker.patch.object(cache, "_delete_all", side_effect=OSError("cleanup failed"))
    close = mocker.patch.object(cache, "_close")

    await cache.close()

    delete_all.assert_awaited_once()
    close.assert_awaited_once()
    assert "Failed to clean up cache entries" in caplog.text
    assert "OSError: cleanup failed" in caplog.text


async def test_disk_cache_requires_directory(monkeypatch):
    monkeypatch.setattr(StorageConfig, "DISK_CACHE_DIR", "")
    cache = DiskCache(0, "TEST_CACHE")

    with pytest.raises(ValueError, match="DISK_CACHE_DIR"):
        await cache.init()


async def test_disk_cache_persists_text_and_binary_entries(tmp_path, monkeypatch):
    monkeypatch.setattr(StorageConfig, "DISK_CACHE_DIR", str(tmp_path / "cache"))
    cache = create_cache(0, "TEST_CACHE", False, "disk")
    await cache.init()
    assert (await cache.get_cache_status()).model_dump() == {
        "implementation": "DiskCache",
        "items_in_cache": 0,
    }

    await cache.set_md("/article/", [APIKeyLevel.API_KEY], False, "Überblick")
    await cache.set_pdf("article", [APIKeyLevel.API_KEY], b"full\x00\xff", "full.pdf")
    await cache.set_pdf("/article/", [APIKeyLevel.API_KEY], b"section\x00\x80", "section.pdf", "/intro/")
    await cache.close()

    reopened = DiskCache(0, "TEST_CACHE")
    await reopened.init()
    assert await reopened.get_md("article", APIKeyLevel.API_KEY, False) == "Überblick"
    assert await reopened.get_pdf("article", APIKeyLevel.API_KEY) == (b"full\x00\xff", "full.pdf")
    assert await reopened.get_pdf("article", APIKeyLevel.API_KEY, "intro") == (b"section\x00\x80", "section.pdf")
    assert await reopened.get_pdf("article", APIKeyLevel.API_KEY, "missing") is None
    assert (await reopened.get_cache_status()).items_in_cache == 3


async def test_disk_cache_deletes_binary_payloads(tmp_path, monkeypatch):
    monkeypatch.setattr(StorageConfig, "DISK_CACHE_DIR", str(tmp_path))
    cache = DiskCache(0, "TEST_CACHE")
    await cache.init()
    files_dir = tmp_path / "TEST_CACHE" / "files"

    await cache.set_pdf("article", [APIKeyLevel.API_KEY], b"full", "full.pdf")
    await cache.set_pdf("article", [APIKeyLevel.API_KEY], b"section", "section.pdf", "intro")
    await cache.set_zip("article", [APIKeyLevel.API_KEY], b"archive", "article.zip")
    await cache.set_pdf("article/child", [APIKeyLevel.API_KEY], b"child", "child.pdf")
    assert len(list(files_dir.iterdir())) == 4

    await cache.delete("/article/", ExportType.PDF)
    assert await cache.get_pdf("article", APIKeyLevel.API_KEY) is None
    assert await cache.get_pdf("article", APIKeyLevel.API_KEY, "intro") is None
    assert await cache.get_zip("article", APIKeyLevel.API_KEY) == (b"archive", "article.zip")
    assert len(list(files_dir.iterdir())) == 2
    assert (await cache.get_cache_status()).items_in_cache == 2

    await cache.delete("article", None)
    assert await cache.get_zip("article", APIKeyLevel.API_KEY) is None
    assert await cache.get_pdf("article/child", APIKeyLevel.API_KEY) == (b"child", "child.pdf")
    assert len(list(files_dir.iterdir())) == 1

    await cache.delete_all()
    assert await cache.get_pdf("article/child", APIKeyLevel.API_KEY) is None
    assert list(files_dir.iterdir()) == []
    assert (await cache.get_cache_status()).items_in_cache == 0


async def test_disk_cache_keeps_complete_entries_when_replace_fails(tmp_path, monkeypatch):
    monkeypatch.setattr(StorageConfig, "DISK_CACHE_DIR", str(tmp_path))
    cache = DiskCache(0, "TEST_CACHE")
    await cache.init()
    await cache.set_md("article", [APIKeyLevel.API_KEY], False, "original")
    await cache.set_pdf("article", [APIKeyLevel.API_KEY], b"original", "original.pdf")

    def fail_replace(source, destination):
        raise OSError("replacement failed")

    monkeypatch.setattr(os, "replace", fail_replace)
    with pytest.raises(OSError, match="replacement failed"):
        await cache.set_md("article", [APIKeyLevel.API_KEY], False, "updated")
    with pytest.raises(OSError, match="replacement failed"):
        await cache.set_pdf("article", [APIKeyLevel.API_KEY], b"updated", "updated.pdf")

    assert await cache.get_md("article", APIKeyLevel.API_KEY, False) == "original"
    assert await cache.get_pdf("article", APIKeyLevel.API_KEY) == (b"original", "original.pdf")
    assert list(tmp_path.rglob(".tmp-*")) == []


async def test_disk_cache_serves_previous_pdf_until_replacement_is_published(tmp_path, monkeypatch):
    monkeypatch.setattr(StorageConfig, "DISK_CACHE_DIR", str(tmp_path))
    cache = DiskCache(0, "TEST_CACHE")
    await cache.init()
    await cache.set_pdf("article", [APIKeyLevel.API_KEY], b"original", "original.pdf")

    loop = asyncio.get_running_loop()
    ready_to_publish = asyncio.Event()
    allow_publish = Event()
    replace = os.replace

    def pause_replace(source, destination):
        loop.call_soon_threadsafe(ready_to_publish.set)
        if not allow_publish.wait(timeout=5):
            raise TimeoutError("test did not release the pending replacement")
        replace(source, destination)

    with monkeypatch.context() as patch:
        patch.setattr(os, "replace", pause_replace)
        writer = asyncio.create_task(cache.set_pdf("article", [APIKeyLevel.API_KEY], b"updated\x00\xff", "Überblick.pdf"))
        try:
            await asyncio.wait_for(ready_to_publish.wait(), timeout=5)
            assert await cache.get_pdf("article", APIKeyLevel.API_KEY) == (b"original", "original.pdf")
            assert (await cache.get_cache_status()).items_in_cache == 1
        finally:
            allow_publish.set()
            await writer

    assert await cache.get_pdf("article", APIKeyLevel.API_KEY) == (b"updated\x00\xff", "Überblick.pdf")


@pytest.mark.parametrize("invalid_header", [b"invalid JSON\n", b'{"filename": "article.pdf"}\n'])
async def test_disk_cache_recovers_from_corrupt_entries(tmp_path, monkeypatch, invalid_header):
    monkeypatch.setattr(StorageConfig, "DISK_CACHE_DIR", str(tmp_path))
    cache = DiskCache(0, "TEST_CACHE")
    await cache.init()
    await cache.set_pdf("article", [APIKeyLevel.API_KEY], b"original", "article.pdf")
    await cache.set_md("article", [APIKeyLevel.API_KEY], False, "original")

    pdf_entry, = tmp_path.rglob("*.entry")
    text_entry, = tmp_path.rglob("*.txt")
    pdf_entry.write_bytes(invalid_header + b"payload")
    text_entry.write_bytes(b"\xff")

    assert await cache.get_pdf("article", APIKeyLevel.API_KEY) is None
    assert await cache.get_md("article", APIKeyLevel.API_KEY, False) is None

    await cache.set_pdf("article", [APIKeyLevel.API_KEY], b"regenerated", "article.pdf")
    await cache.set_md("article", [APIKeyLevel.API_KEY], False, "regenerated")
    assert await cache.get_pdf("article", APIKeyLevel.API_KEY) == (b"regenerated", "article.pdf")
    assert await cache.get_md("article", APIKeyLevel.API_KEY, False) == "regenerated"
