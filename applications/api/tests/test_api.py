import asyncio
import base64
import io
import zipfile
from datetime import datetime
from typing import Any
from unittest.mock import AsyncMock

from jats_storage_adapters.errors import InternalError, PathNotFoundExpection

from jats_storage_adapters.interface import GetJATSDocumentOptions, StorageAdapter
import pytest
from api.auth import APIKeyLevel
from api.config import APIConfig
from api.main import app
from api.services.common import ensure_export_allowed
from api.services.export import PDF_EXPORTER, _replace_related_articles_webcode_with_url
from fastapi import HTTPException
from fastapi.testclient import TestClient
from jats_classes import Front, JATSClassInterface, JATSDocument

client = TestClient(app)

# ----------------------------------------------------
# XML Snippets for testing
# ----------------------------------------------------

VALID_JATS_XML = """<?xml version="1.0" encoding="UTF-8"?>
<article xml:lang="en">
    <front>
        <journal-meta>
            <journal-id/>
            <issn/>
        </journal-meta>
        <article-meta>
            <title-group>
                <article-title>API Test Article</article-title>
                <subtitle>API Test Subtitle</subtitle>
            </title-group>
            <pub-date>
                <year/>
            </pub-date>
            <abstract/>
        </article-meta>
    </front>
    <body>
        <sec>
            <title>Section 1</title>
            <p>Content.</p>
        </sec>
    </body>
    <back></back>
</article>
"""

XML_WITH_IMAGE = """<?xml version="1.0" encoding="UTF-8"?>
<article xmlns:xlink="http://www.w3.org/1999/xlink" xml:lang="en">
    <front>
        <journal-meta>
            <journal-id/>
            <issn/>
        </journal-meta>
        <article-meta>
            <title-group>
                <article-title>Image Reference Article</article-title>
                <subtitle>Image Reference Subtitle</subtitle>
            </title-group>
            <pub-date>
                <year/>
            </pub-date>
            <abstract/>
        </article-meta>
    </front>
    <body>
        <sec>
            <title>Sec 1</title>
            <p>Look at <inline-graphic xlink:href="images/pic.png"/></p>
        </sec>
    </body>
    <back></back>
</article>
"""

# ----------------------------------------------------
# Helper to build in-memory ZIPs
# ----------------------------------------------------


def make_zip_bytes(files_dict: dict, add_symlink: bool = False, symlink_name: str = "link") -> bytes:
    zip_buffer = io.BytesIO()
    with zipfile.ZipFile(zip_buffer, "w", zipfile.ZIP_DEFLATED) as zip_file:
        for filename, content in files_dict.items():
            zip_file.writestr(filename, content)
        if add_symlink:
            # Create a symbolic link entry in the zip
            info = zipfile.ZipInfo(symlink_name)
            # Set symlink flag in external attributes (S_IFLNK = 0xA000)
            info.external_attr = 0xA0000000
            zip_file.writestr(info, "target_file.txt")
    return zip_buffer.getvalue()


# ----------------------------------------------------
# Mock Storage Adapter
# ----------------------------------------------------


class MockStorageAdapter(StorageAdapter):
    def list_articles(self, fachbereiche: list[str] | None = None, sachgebiete: list[str] | None = None,
                      organisationseinheiten: list[str] | None = None, rubriken: list[str] | None = None,
                      batch_start: int = 0, batch_size: int | None = None,
                      modified_since: datetime | None = None) -> tuple[list[str], int]:
        return [], 0

    def __init__(self):
        self.uploaded_files = []
        self.saved_docs = []

    def upload_file(self, file, filename, container: str, status: str | None = None) -> str:
        url = f"http://mockstore/assets/{filename}"
        self.uploaded_files.append((filename, container, url))
        return url

    def create_empty_article(
        self, front: Front, container: str, create_media_container: bool = False
    ) -> tuple[str, str | None]:
        title = front.title or "article"
        article_path = f"/jats-file/{title.lower().replace(' ', '-')}"
        media_path = f"{article_path}/articlemedia" if create_media_container else None
        return article_path, media_path

    def create_article_content(
        self, document: JATSDocument, container: str
    ) -> str:
        self.saved_docs.append((document, container))
        title = document.article.front.title or "article"
        return f"/jats-file/{title.lower().replace(' ', '-')}"

    def get_jats_document(self, path: str, options: GetJATSDocumentOptions | None = None) -> tuple[JATSDocument, dict[str, Any]]:
        if path == "nonexistent":
            raise PathNotFoundExpection(path)
        # Return a valid JATSDocument
        return JATSDocument.from_xml(VALID_JATS_XML), {}

    def get_jats_document_part(self, path: str, sub_path: str, options: GetJATSDocumentOptions | None = None) -> tuple[JATSClassInterface, Front]:
        raise NotImplementedError("get_jats_document_part is not implemented in MockStorageAdapter")

    def get_own_webcode_url(self, webcode: str | None) -> str | None:
        return None

    def get_structure_tree(self, path: str, max_level: int | None = None) -> list[dict]:
        raise NotImplementedError("get_structure_tree is not implemented in MockStorageAdapter")

    def get_state(self, path: str) -> str | None:
        return "veröffentlicht"

    def get_related_articles(self, path: str) -> tuple[list[str], list[str]]:
        return [], []

    def get_url_from_path(self, path: str) -> str:
        return f"http://mockstore/{path.lstrip('/')}"

    def get_path_from_url(self, url: str) -> str:
        return url.replace("http://mockstore", "")


    def get_path_from_webcode(self, webcode: str) -> str:
        return f"/articles/{webcode}.xml"

    def link_related_articles(self) -> list[str]:
        return ["articles/article1.xml", "articles/article2.xml"]

    def delete_article(self, path: str) -> list[str]:
        # Simulate deletion by returning an empty list of errors
        return []

    def list_fachbereiche(self) -> list[str]:
        raise NotImplementedError("list_fachbereiche is not implemented in MockStorageAdapter")

    def list_fachbereiche_tree(self) -> dict[str, list[str]]:
        raise NotImplementedError("list_fachbereiche_tree is not implemented in MockStorageAdapter")

    def list_sachgebiete(self, fachbereich: str | None = None) -> list[str]:
        raise NotImplementedError("list_sachgebiete is not implemented in MockStorageAdapter")

    def get_media(self, path: str, filename: str, signature: str) -> tuple[bytes, str]:
        return b"", "application/octet-stream"


@pytest.fixture
def mock_adapter(mocker, request, monkeypatch):
    adapter = MockStorageAdapter()
    mocker.patch("api.services.upload.get_adapter_instance", return_value=adapter)
    mocker.patch("api.services.export.get_adapter_instance", return_value=adapter)
    mocker.patch("api.services.modify.get_adapter_instance", return_value=adapter)
    mocker.patch("api.services.common.get_adapter_instance", return_value=adapter)
    mocker.patch.object(APIConfig, "API_KEY", "test-key")
    mocker.patch.object(APIConfig, "API_KEY_MANAGER_URL", None)
    if "auth" not in request.node.name:
        monkeypatch.setitem(client.headers, "X-API-Key", "test-key")
    return adapter


# ----------------------------------------------------
# Tests for Status Endpoint
# ----------------------------------------------------


def test_status_endpoint():
    response = client.get("/status")
    assert response.status_code == 200
    assert response.json()["status"] == "healthy"


# ----------------------------------------------------
# Tests for Export Endpoints
# ----------------------------------------------------


def test_export_jats(mock_adapter):
    # Standard JSON accept
    response = client.get("/export/jats?path=doc1")
    assert response.status_code == 200
    assert "jats" in response.json()
    assert "API Test Article" in response.json()["jats"]


@pytest.mark.parametrize(
    "link_replacements",
    [
        {"DGUV Vorschrift 40": "javascript:alert(1)"},
        {"DGUV Vorschrift 40": "data:text/html,hello"},
        {"DGUV Vorschrift 40": "/relative/path"},
        {"DGUV Vorschrift 40": "https://example.org/a b"},
        {"DGUV Vorschrift 40": 'https://example.org/"onmouseover="x'},
        {"DGUV Vorschrift 40": "https://example.org/<script>"},
        {"DGUV Vorschrift 40": "https://example.org/" + "a" * 2100},
        {"": "https://example.org/v40"},
        {f"DGUV Vorschrift {i}": "https://example.org/v" for i in range(1001)},
    ],
)
def test_export_with_link_replacements_rejects_unsafe_body(mock_adapter, link_replacements):
    response = client.post("/export/jats?path=doc1", json={"link_replacements": link_replacements})
    assert response.status_code == 422


def test_export_with_link_replacements_forwards_mapping_and_bypasses_cache(mock_adapter, mocker):
    mapping = {"DGUV Vorschrift 40": "https://example.org/v40"}
    spy = mocker.spy(mock_adapter, "get_jats_document")

    assert client.get("/export/jats?path=doc1").status_code == 200
    response = client.post("/export/jats?path=doc1", json={"link_replacements": mapping})

    assert response.status_code == 200
    assert "API Test Article" in response.json()["jats"]
    # The GET call fills the cache; the POST must still reach the adapter with the mapping.
    assert spy.call_count == 2
    options = spy.call_args.args[1] if len(spy.call_args.args) > 1 else spy.call_args.kwargs["options"]
    assert options["link_replacements"] == mapping


def test_export_html(mock_adapter):
    # Standard JSON accept
    response = client.get("/export/html?path=doc1")
    assert response.status_code == 200
    assert "content" in response.json()


def test_export_html_async_returns_accepted_when_export_is_started(mock_adapter, mocker):
    mocker.patch("api.routers.export_async.html_export_async", return_value=None)

    response = client.get("/export/async/html?path=doc1")

    assert response.status_code == 202


def test_export_html_async_returns_document_when_export_is_ready(mock_adapter, mocker):
    mocker.patch(
        "api.routers.export_async.html_export_async",
        return_value={"content": "<p>Content.</p>", "header": "<header>Title</header>", "toc": "<nav>TOC</nav>", "metadata": "<meta>Metadata</meta>"},
    )

    response = client.get("/export/async/html?path=doc1")

    assert response.status_code == 200
    assert response.json() == {"content": "<p>Content.</p>", "header": "<header>Title</header>", "toc": "<nav>TOC</nav>", "metadata": "<meta>Metadata</meta>"}


def test_export_md_nonexistent_path(mock_adapter):
    response = client.get("/export/md?path=nonexistent")
    assert response.status_code == 404


def test_export_md(mock_adapter):
    response = client.get("/export/md?path=doc1")
    assert response.status_code == 200
    assert "md" in response.json()


@pytest.mark.parametrize("params", [{"path": "doc1"}, {"webcode": "123"}])
def test_export_pdf_async_generates_then_returns_cached_download(mock_adapter, mocker, params):
    content = b"%PDF-1.7\n\x00\xff\x80"
    exporter = mocker.patch.object(PDF_EXPORTER, "export", return_value=(content, "article.pdf"))

    response = client.get("/export/async/pdf", params=params)
    assert response.status_code == 202
    assert response.json() == {"status": "In Progress"}

    response = client.get("/export/async/pdf", params=params)
    assert response.status_code == 200
    assert response.content == content
    assert response.headers["content-type"] == "application/pdf"
    assert response.headers["content-disposition"] == 'attachment; filename="article.pdf"'
    exporter.assert_called_once()


@pytest.mark.parametrize("params", [{}, {"path": "doc1", "webcode": "123"}])
def test_export_pdf_async_requires_exactly_one_identifier(mock_adapter, params):
    response = client.get("/export/async/pdf", params=params)
    assert response.status_code == 422


def test_export_pdf_async_requires_auth(mock_adapter, mocker):
    mocker.patch.object(APIConfig, "API_KEY", "secret")
    response = client.get("/export/async/pdf?path=doc1")
    assert response.status_code == 401


def test_export_jats_storage_internal_error_returns_500(mock_adapter, mocker):
    mocker.patch.object(
        mock_adapter,
        "get_jats_document",
        side_effect=InternalError("Error fetching related articles for relations-error"),
    )

    response = client.get(
        "/export/jats?path=relations-error",
        headers={"Cache-Control": "no-store"},
    )

    assert response.status_code == 500
    assert response.json()["detail"] == "Error loading document: Error fetching related articles for relations-error"


def test_export_md_requires_auth(mocker, mock_adapter):
    mocker.patch.object(APIConfig, "API_KEY", "secret")
    response = client.get("/export/md?path=doc1")
    assert response.status_code == 401

    response = client.get("/export/md?path=doc1", headers={"X-API-Key": "secret"})
    assert response.status_code == 200


# ----------------------------------------------------
# Tests for XML Upload Endpoint
# ----------------------------------------------------


def test_upload_xml_multipart_success(mock_adapter):
    file_payload = {"xml_file": ("test.xml", VALID_JATS_XML, "application/xml")}
    response = client.post("/upload/xml", files=file_payload)
    assert response.status_code == 200
    response_urls = response.json()["urls"]
    assert len(response_urls) == 1
    assert response_urls[0] == "/jats-file/api-test-article"
    assert len(mock_adapter.saved_docs) == 1


def test_upload_xml_multipart_malformed(mock_adapter):
    malformed_xml = "<article><front>unclosed-tag</article>"
    file_payload = {"xml_file": ("test.xml", malformed_xml, "application/xml")}
    response = client.post("/upload/xml", files=file_payload)
    assert response.status_code == 400
    assert "malformed" in response.json()["detail"].lower()


def test_upload_xml_multipart_too_large(mock_adapter, mocker):
    mocker.patch("api.services.upload.MAX_ZIP_UNCOMPRESSED_SIZE", 10)  # limit to 10 bytes
    file_payload = {"xml_file": ("test.xml", VALID_JATS_XML, "application/xml")}
    response = client.post("/upload/xml", files=file_payload)
    assert response.status_code == 413
    assert "too large" in response.json()["detail"].lower()


def test_upload_xml_json_data_uri_success(mock_adapter):
    encoded = base64.b64encode(VALID_JATS_XML.encode("utf-8")).decode("ascii")
    data_uri = f"data:application/xml;base64,{encoded}"

    response = client.post("/upload/xml", json={"xml_file": data_uri})
    assert response.status_code == 200
    response_urls = response.json()["urls"]
    assert len(response_urls) == 1
    assert response_urls[0] == "/jats-file/api-test-article"


def test_upload_xml_json_data_uri_malformed_header(mock_adapter):
    response = client.post("/upload/xml", json={"xml_file": "not-a-data-uri"})
    assert response.status_code == 400
    assert "invalid data uri" in response.json()["detail"].lower()


def test_upload_xml_json_data_uri_malformed_base64(mock_adapter):
    response = client.post("/upload/xml", json={"xml_file": "data:application/xml;base64,invalid-base64!!!"})
    assert response.status_code == 400
    assert "failed to decode base64" in response.json()["detail"].lower()


# ----------------------------------------------------
# Tests for ZIP Upload Endpoint (Security & Validation)
# ----------------------------------------------------


def test_upload_zip_not_a_zip(mock_adapter):
    # Uploading raw non-zip bytes
    file_payload = {"zip_file": ("test.zip", b"not-a-zip-content", "application/zip")}
    response = client.post("/upload/zip", files=file_payload)
    assert response.status_code == 415
    assert "must be a zip archive" in response.json()["detail"].lower()


def test_upload_zip_empty_zip(mock_adapter):
    empty_zip = make_zip_bytes({})
    file_payload = {"zip_file": ("test.zip", empty_zip, "application/zip")}
    response = client.post("/upload/zip", files=file_payload)
    assert response.status_code == 400
    assert "empty" in response.json()["detail"].lower()


def test_upload_zip_too_many_files(mock_adapter, mocker):
    mocker.patch("api.services.upload.MAX_ZIP_FILE_COUNT", 1)  # limit to 1 file
    zip_bytes = make_zip_bytes({"test1.xml": VALID_JATS_XML, "test2.xml": VALID_JATS_XML})
    file_payload = {"zip_file": ("test.zip", zip_bytes, "application/zip")}
    response = client.post("/upload/zip", files=file_payload)
    assert response.status_code == 413
    assert "contains too many files" in response.json()["detail"].lower()


def test_upload_zip_too_large(mock_adapter, mocker):
    mocker.patch("api.services.upload.MAX_ZIP_UNCOMPRESSED_SIZE", 5)  # limit to 5 bytes
    zip_bytes = make_zip_bytes({"test1.xml": VALID_JATS_XML})
    file_payload = {"zip_file": ("test.zip", zip_bytes, "application/zip")}
    response = client.post("/upload/zip", files=file_payload)
    assert response.status_code == 413
    assert "too large" in response.json()["detail"].lower()


def test_upload_zip_path_traversal_absolute(mock_adapter):
    # Member name with absolute path
    zip_bytes = make_zip_bytes({"/etc/passwd": "content"})
    file_payload = {"zip_file": ("test.zip", zip_bytes, "application/zip")}
    response = client.post("/upload/zip", files=file_payload)
    assert response.status_code == 400
    assert "invalid file paths" in response.json()["detail"].lower()


def test_upload_zip_path_traversal_relative(mock_adapter):
    # Member name containing relative traversal components
    zip_bytes = make_zip_bytes({"../../escaped.txt": "content"})
    file_payload = {"zip_file": ("test.zip", zip_bytes, "application/zip")}
    response = client.post("/upload/zip", files=file_payload)
    assert response.status_code == 400
    assert "invalid file paths" in response.json()["detail"].lower()


def test_upload_zip_symlink_rejection(mock_adapter):
    # ZIP containing symbolic link
    zip_bytes = make_zip_bytes({"test.xml": VALID_JATS_XML}, add_symlink=True)
    file_payload = {"zip_file": ("test.zip", zip_bytes, "application/zip")}
    response = client.post("/upload/zip", files=file_payload)
    assert response.status_code == 400
    assert "must not contain symbolic links" in response.json()["detail"].lower()


def test_upload_zip_no_xml_file(mock_adapter):
    # ZIP with no XML files
    zip_bytes = make_zip_bytes({"image.png": b"fake-png"})
    file_payload = {"zip_file": ("test.zip", zip_bytes, "application/zip")}
    response = client.post("/upload/zip", files=file_payload)
    assert response.status_code == 400
    assert "no xml file found" in response.json()["detail"].lower()


# ----------------------------------------------------
# Success ZIP Upload & Asset Processing Verification
# ----------------------------------------------------


def test_upload_zip_success(mock_adapter):
    # Create valid zip containing XML referencing an image file and the image file itself.
    files = {"article.xml": XML_WITH_IMAGE, "images/pic.png": b"fake-png-bytes"}
    zip_bytes = make_zip_bytes(files)
    file_payload = {"zip_file": ("test.zip", zip_bytes, "application/zip")}

    response = client.post("/upload/zip", files=file_payload)
    assert response.status_code == 200
    response_urls = response.json()["urls"]
    assert len(response_urls) == 1
    assert response_urls[0] == "/jats-file/image-reference-article"

    # Verify that the image file was successfully uploaded to assets container
    assert len(mock_adapter.uploaded_files) == 1
    uploaded_name, container, url = mock_adapter.uploaded_files[0]
    assert uploaded_name == "pic.png"
    assert container == "/jats-file/image-reference-article/articlemedia"
    assert url == "http://mockstore/assets/pic.png"

    # Verify that the saved JATSDocument was updated to point to the uploaded image URL!
    saved_doc, container = mock_adapter.saved_docs[0]
    assert isinstance(saved_doc, JATSDocument)

    # Check content_raw of the section for updated xlink:href reference modification
    xml_str = saved_doc.article.body.sections[0].content_raw
    assert (
        'xlink:href="http://mockstore/assets/pic.png"' in xml_str or 'href="http://mockstore/assets/pic.png"' in xml_str
    )


# ----------------------------------------------------
# Tests for API Key Authentication
# ----------------------------------------------------


def test_auth_status_is_always_public(mocker):
    mocker.patch.object(APIConfig, "API_KEY", "secret")
    response = client.get("/status")
    assert response.status_code == 200


def test_auth_rejects_when_no_auth_provider_configured(mocker, mock_adapter):
    mocker.patch.object(APIConfig, "API_KEY", None)
    response = client.get("/export/jats?path=doc1")
    assert response.status_code == 401


def test_auth_rejects_missing_key(mocker, mock_adapter):
    mocker.patch.object(APIConfig, "API_KEY", "secret")
    response = client.get("/export/jats?path=doc1")
    assert response.status_code == 401


def test_auth_rejects_wrong_key(mocker, mock_adapter):
    mocker.patch.object(APIConfig, "API_KEY", "secret")
    response = client.get("/export/jats?path=doc1", headers={"X-API-Key": "wrong"})
    assert response.status_code == 401


def test_auth_accepts_correct_key(mocker, mock_adapter):
    mocker.patch.object(APIConfig, "API_KEY", "secret")
    response = client.get("/export/jats?path=doc1", headers={"X-API-Key": "secret"})
    assert response.status_code == 200


@pytest.mark.parametrize("state, allowed", [("veröffentlicht", True), ("Entwurf", False)])
async def test_external_key_export_restricted_by_state(mocker, state, allowed):
    mocker.patch.object(APIConfig, "API_EXTERNAL_EXPORT_ALLOWED_STATUSES", ["veröffentlicht"])
    adapter = mocker.Mock()
    adapter.get_state.return_value = state
    mocker.patch("api.services.common.get_adapter_instance", return_value=adapter)

    if allowed:
        await ensure_export_allowed("doc1", APIKeyLevel.MANAGER_EXTERNAL)
    else:
        with pytest.raises(HTTPException) as exc:
            await ensure_export_allowed("doc1", APIKeyLevel.MANAGER_EXTERNAL)
        assert exc.value.status_code == 404


async def test_external_key_export_missing_article_is_not_found(mocker):
    mocker.patch.object(APIConfig, "API_EXTERNAL_EXPORT_ALLOWED_STATUSES", ["veröffentlicht"])
    adapter = mocker.Mock()
    adapter.get_state.side_effect = PathNotFoundExpection("doc1")
    mocker.patch("api.services.common.get_adapter_instance", return_value=adapter)

    with pytest.raises(HTTPException) as exc:
        await ensure_export_allowed("doc1", APIKeyLevel.MANAGER_EXTERNAL)
    assert exc.value.status_code == 404


async def test_internal_key_bypasses_state_check(mocker):
    mocker.patch.object(APIConfig, "API_EXTERNAL_EXPORT_ALLOWED_STATUSES", ["veröffentlicht"])
    adapter = mocker.Mock()
    mocker.patch("api.services.common.get_adapter_instance", return_value=adapter)

    await ensure_export_allowed("doc1", APIKeyLevel.MANAGER_INTERNAL)
    adapter.get_state.assert_not_called()


async def test_external_key_with_empty_allow_list_is_not_found(mocker):
    mocker.patch.object(APIConfig, "API_EXTERNAL_EXPORT_ALLOWED_STATUSES", [])

    with pytest.raises(HTTPException) as exc:
        await ensure_export_allowed("doc1", APIKeyLevel.MANAGER_EXTERNAL)
    assert exc.value.status_code == 404


def test_auth_upload_requires_key(mocker, mock_adapter):
    mocker.patch.object(APIConfig, "API_KEY", "secret")
    file_payload = {"xml_file": ("test.xml", VALID_JATS_XML, "application/xml")}
    response = client.post("/upload/xml", files=file_payload)
    assert response.status_code == 401

    response = client.post("/upload/xml", files=file_payload, headers={"X-API-Key": "secret"})
    assert response.status_code == 200


# ----------------------------------------------------
# Tests for Modify Endpoints (hint currently ai generated without review)
# ----------------------------------------------------


def test_link_related_articles_success(mock_adapter, mocker):
    cache_delete = mocker.patch("api.services.modify.EXPORT_CACHE.delete", new_callable=AsyncMock)
    response = client.post("/modify/link-related-articles")
    assert response.status_code == 200
    assert response.json()["updated_articles"] == ["articles/article1.xml", "articles/article2.xml"]
    assert [call.args for call in cache_delete.await_args_list] == [
        ("articles/article1.xml", None),
        ("articles/article2.xml", None),
    ]


def test_link_related_articles_error(mock_adapter, mocker):
    mocker.patch.object(mock_adapter, "link_related_articles", side_effect=Exception("boom"))
    response = client.post("/modify/link-related-articles")
    assert response.status_code == 500
    assert "error linking related articles" in response.json()["detail"].lower()


def test_link_related_articles_requires_auth(mocker, mock_adapter):
    mocker.patch.object(APIConfig, "API_KEY", "secret")
    response = client.post("/modify/link-related-articles")
    assert response.status_code == 401

    response = client.post("/modify/link-related-articles", headers={"X-API-Key": "secret"})
    assert response.status_code == 200


class _SplitUrlAdapter(MockStorageAdapter):
    def get_url_from_path(self, path: str) -> str:
        return f"http://traefik:8081/Plone/{path.lstrip('/')}"

    def get_public_url_from_path(self, path: str) -> str:
        return f"https://www.example.org/plone/{path.lstrip('/')}"

    def get_path_from_webcode(self, webcode: str) -> str:
        return f"/articles/{webcode}"


def test_related_article_links_use_public_url():
    document = JATSDocument.from_xml(VALID_JATS_XML)
    document.article.front.related_articles_map = {"ABC": "Related"}
    document.article.front.related_articles_translations_map = {"DEF": ("Übersetzung", "en")}

    asyncio.run(_replace_related_articles_webcode_with_url(document, _SplitUrlAdapter()))

    assert document.article.front.related_articles_map == {"https://www.example.org/plone/articles/ABC": "Related"}
    assert document.article.front.related_articles_translations_map == {
        "https://www.example.org/plone/articles/DEF": ("Übersetzung", "en")
    }
