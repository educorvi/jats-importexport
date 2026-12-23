import os
from datetime import UTC, datetime

import httpx
from lxml import etree
from jats_classes import (
    AppendixGroup,
    Article,
    Back,
    Body,
    Front,
    JATSDocument,
    Section,
    Glossary,
    RefList,
    Appendix,
)
import pytest
from jats_storage_adapters.errors import InternalError
from jats_storage_adapters.interface import AvailableStorageAdapters
from jats_storage_adapters.plone_storage_adapter.download import PloneDownloadService
from jats_storage_adapters import PloneStorageAdapter

# ----------------------------------------------------
# Setup / Teardown env variables for storage adapters
# ----------------------------------------------------


@pytest.fixture
def clean_env():
    old_env = os.environ.copy()
    yield
    os.environ.clear()
    os.environ.update(old_env)


# Helper to create mock httpx.Response with associated request to satisfy raise_for_status
def make_response(status_code=200, json=None, method="GET", url="http://localhost"):
    req = httpx.Request(method, url)
    return httpx.Response(status_code=status_code, json=json, request=req)


# ----------------------------------------------------
# Tests for PloneStorageAdapter Initialization & Factory
# ----------------------------------------------------


def test_plone_storage_adapter_init_missing_env(clean_env):
    os.environ.clear()
    with pytest.raises(ValueError, match="PLONE_BASE_URL environment variable is not set"):
        PloneStorageAdapter()

    os.environ["PLONE_BASE_URL"] = "http://localhost:8080/Plone"
    with pytest.raises(ValueError, match="PLONE_USERNAME and PLONE_PASSWORD environment variables must be set"):
        PloneStorageAdapter()


def test_plone_storage_adapter_init_success(clean_env):
    os.environ["PLONE_BASE_URL"] = "http://localhost:8080/Plone/"
    os.environ["PLONE_USERNAME"] = "admin"
    os.environ["PLONE_PASSWORD"] = "secret"

    adapter = PloneStorageAdapter()
    assert adapter.base_url == "http://localhost:8080/Plone"
    assert adapter.auth == ("admin", "secret")


def test_available_storage_adapters_factory(clean_env):
    os.environ["PLONE_BASE_URL"] = "http://localhost:8080/Plone"
    os.environ["PLONE_USERNAME"] = "admin"
    os.environ["PLONE_PASSWORD"] = "secret"

    # Supported creation
    adapter = AvailableStorageAdapters.create_instance_by_name("plone")
    assert isinstance(adapter, PloneStorageAdapter)

    # Unsupported creation
    with pytest.raises(ValueError, match="Storage adapter 'unsupported' is not supported"):
        AvailableStorageAdapters.create_instance_by_name("unsupported")


# ----------------------------------------------------
# Tests for PloneStorageAdapter list_articles
# ----------------------------------------------------


def test_plone_storage_adapter_lists_only_requested_range(clean_env, mocker):
    os.environ["PLONE_BASE_URL"] = "http://localhost:8080/Plone"
    os.environ["PLONE_USERNAME"] = "admin"
    os.environ["PLONE_PASSWORD"] = "secret"
    adapter = PloneStorageAdapter()
    mock_post = mocker.patch.object(
        adapter.httpx_client,
        "post",
        return_value=make_response(
            json={
                "items": [
                    {"@id": "http://localhost:8080/Plone/articles/two"},
                    {"@id": "http://localhost:8080/Plone/articles/three"},
                ],
                "items_total": 12,
                "batching": {"next": "http://localhost:8080/Plone/@querystring-search?b_start=4"},
            },
            method="POST",
            url="http://localhost:8080/Plone/@querystring-search",
        ),
    )

    modified_since = datetime(2026, 1, 1, tzinfo=UTC)
    paths, total = adapter.list_articles(fachbereiche=["law"], batch_start=2, batch_size=2, modified_since=modified_since)

    assert paths == ["/articles/two", "/articles/three"]
    assert total == 12
    mock_post.assert_called_once()
    assert mock_post.call_args.kwargs["json"]["b_start"] == 2
    assert mock_post.call_args.kwargs["json"]["b_size"] == 2
    assert mock_post.call_args.kwargs["json"]["query"][-1] == {
        "i": "modified",
        "o": "plone.app.querystring.operation.date.largerThan",
        "v": "2026-01-01T00:00:00+00:00",
    }


def test_plone_storage_adapter_restricts_by_jats_state(clean_env, mocker):
    os.environ["PLONE_BASE_URL"] = "http://localhost:8080/Plone"
    os.environ["PLONE_USERNAME"] = "admin"
    os.environ["PLONE_PASSWORD"] = "secret"
    adapter = PloneStorageAdapter()
    mock_post = mocker.patch.object(
        adapter.httpx_client,
        "post",
        return_value=make_response(json={"items": [], "items_total": 0}, method="POST"),
    )

    adapter.list_articles(restrict_statuses=["veröffentlicht", "Entwurf"])
    assert mock_post.call_args.kwargs["json"]["query"][-1] == {
        "i": "review_state",
        "o": "plone.app.querystring.operation.selection.any",
        "v": ["published", "draft"],
    }

    mock_post.reset_mock()
    assert adapter.list_articles(restrict_statuses=["unbekannt"]) == ([], 0)
    mock_post.assert_not_called()


# ----------------------------------------------------
# Tests for PloneStorageAdapter Upload File
# ----------------------------------------------------


def test_plone_storage_adapter_upload_file(clean_env, mocker):
    os.environ["PLONE_BASE_URL"] = "http://localhost:8080/Plone"
    os.environ["PLONE_USERNAME"] = "admin"
    os.environ["PLONE_PASSWORD"] = "secret"

    adapter = PloneStorageAdapter()

    # Mock response from Plone API
    mock_response = make_response(
        status_code=201,
        json={"@id": "http://localhost:8080/Plone/jats-assets/image.png"},
        method="POST",
        url="http://localhost:8080/Plone/jats-assets",
    )
    mock_post = mocker.patch.object(adapter.httpx_client, "post", return_value=mock_response)
    # Container already exists — __create_container skips folder creation
    mocker.patch.object(
        adapter.httpx_client,
        "get",
        return_value=make_response(status_code=200, json={}, method="GET"),
    )

    # Perform file upload
    file_content = b"fake-png-binary-data"

    url = adapter.upload_file(file_content, "image.png", "jats-assets")

    # Assert returned path is extracted from Plone URL @id
    assert url == "/image.png"

    # Verify httpx payload. Authentication and default headers are configured
    # on adapter.httpx_client rather than passed to every request.
    mock_post.assert_called_once()
    args, kwargs = mock_post.call_args
    assert args[0] == "http://localhost:8080/Plone/jats-assets"
    assert kwargs["json"]["@type"] == "Image"
    assert kwargs["json"]["title"] == "image.png"
    assert kwargs["json"]["image"]["filename"] == "image.png"
    assert kwargs["json"]["image"]["content-type"] == "image/png"  # guessed png


def test_plone_storage_adapter_upload_file_default_mimetype(clean_env, mocker):
    os.environ["PLONE_BASE_URL"] = "http://localhost:8080/Plone"
    os.environ["PLONE_USERNAME"] = "admin"
    os.environ["PLONE_PASSWORD"] = "secret"
    adapter = PloneStorageAdapter()

    mock_response = make_response(status_code=201, json={"@id": "http://localhost/path"}, method="POST")
    mock_post = mocker.patch.object(adapter.httpx_client, "post", return_value=mock_response)
    mocker.patch.object(
        adapter.httpx_client,
        "get",
        return_value=make_response(status_code=200, json={}, method="GET"),
    )

    # Upload file with no extension/unknown mimetype
    file_content = b"data"

    adapter.upload_file(file_content, "unknown_file_type", "jats-assets")
    _, kwargs = mock_post.call_args
    assert kwargs["json"]["file"]["content-type"] == "application/octet-stream"


# ----------------------------------------------------
# Tests for PloneStorageAdapter get_jats_document (Retrieve)
# ----------------------------------------------------


def test_plone_storage_adapter_get_jats_document_success(clean_env, mocker):
    os.environ["PLONE_BASE_URL"] = "http://localhost:8080/Plone"
    os.environ["PLONE_USERNAME"] = "admin"
    os.environ["PLONE_PASSWORD"] = "secret"
    os.environ["IEH_BASE_URL"] = "http://localhost:8000"
    adapter = PloneStorageAdapter()

    # We mock various Plone content nodes responses.
    def mock_get_side_effect(url, *args, **kwargs):
        if url == "http://localhost:8080/Plone/my-doc":
            # Article
            return make_response(
                status_code=200,
                json={
                    "@id": url,
                    "@type": "Article",
                    "items": [
                        {"@type": "Body", "@id": "http://localhost:8080/Plone/my-doc/body"},
                        {"@type": "Back", "@id": "http://localhost:8080/Plone/my-doc/back"},
                    ],
                    "title": "Hello",
                },
                url=url,
            )
        elif url == "http://localhost:8080/Plone/my-doc/body":
            # Body
            return make_response(
                status_code=200,
                json={
                    "@id": url,
                    "@type": "Body",
                    "items": [{"@type": "Section", "@id": "http://localhost:8080/Plone/my-doc/body/sec1"}],
                },
                url=url,
            )
        elif url == "http://localhost:8080/Plone/my-doc/body/sec1":
            # Section 1
            return make_response(
                status_code=200,
                json={
                    "@id": url,
                    "@type": "Section",
                    "sec_type": "intro",
                    "title": "Intro Title",
                    "label_title_raw": "<label>1.</label><title>Intro Title</title>",
                    "content_raw": "<p>Content</p>",
                    "section_id": "sec1",
                    "items": [
                        {"@type": "Glossary", "@id": "http://localhost:8080/Plone/my-doc/body/sec1/glossary"},
                        {"@type": "RefList", "@id": "http://localhost:8080/Plone/my-doc/body/sec1/ref-list"},
                        {"@type": "Section", "@id": "http://localhost:8080/Plone/my-doc/body/sec1/sub1"},
                    ],
                },
                url=url,
            )
        elif url == "http://localhost:8080/Plone/my-doc/body/sec1/sub1":
            # Subsection
            return make_response(
                status_code=200,
                json={
                    "@id": url,
                    "@type": "Section",
                    "sec_type": "subsection",
                    "title": "Sub Title",
                    "label_title_raw": "<title>Sub Title</title>",
                    "content_raw": "Sub Content",
                    "section_id": "sub1",
                    "items": [],
                },
                url=url,
            )
        elif url == "http://localhost:8080/Plone/my-doc/back":
            # Back
            return make_response(
                status_code=200,
                json={
                    "@id": url,
                    "@type": "Back",
                    "items": [
                        {"@type": "Glossary", "@id": "http://localhost:8080/Plone/my-doc/back/glossary"},
                        {"@type": "RefList", "@id": "http://localhost:8080/Plone/my-doc/back/ref-list"},
                        {"@type": "AppendixGroup", "@id": "http://localhost:8080/Plone/my-doc/back/appg1"},
                    ],
                },
                url=url,
            )
        elif url == "http://localhost:8080/Plone/my-doc/back/appg1":
            # Appendix Group
            return make_response(
                status_code=200,
                json={
                    "@id": url,
                    "@type": "AppendixGroup",
                    "title": "App Group",
                    "label_title_raw": "<label>G1</label><title>App Group</title>",
                    "content_raw": "Group Content",
                    "section_id": "app-group-1",
                    "items": [
                        {"@type": "RefList", "@id": "http://localhost:8080/Plone/my-doc/back/appg1/ref-list"},
                        {"@type": "Appendix", "@id": "http://localhost:8080/Plone/my-doc/back/appg1/app1"},
                    ],
                },
                url=url,
            )
        elif url == "http://localhost:8080/Plone/my-doc/back/appg1/app1":
            # Appendix
            return make_response(
                status_code=200,
                json={
                    "@id": url,
                    "@type": "Appendix",
                    "sec_type": "appendix",
                    "label_title_raw": "<label>A1</label><title>Appendix 1</title>",
                    "title": "Appendix 1",
                    "section_id": "app1",
                    "content_raw": "Appendix Content",
                    "items": [
                        {"@type": "RefList", "@id": "http://localhost:8080/Plone/my-doc/back/appg1/app1/ref-list"},
                        {"@type": "Glossary", "@id": "http://localhost:8080/Plone/my-doc/back/appg1/app1/glossary"},
                        {"@type": "Section", "@id": "http://localhost:8080/Plone/my-doc/back/appg1/app1/appsec1"},
                    ],
                },
                url=url,
            )
        elif url == "http://localhost:8080/Plone/my-doc/back/appg1/app1/appsec1":
            # Section inside Appendix
            return make_response(
                status_code=200, json={"@id": url, "@type": "Section", "title": "App Sec Title", "label_title_raw": "<title>App Sec Title</title>", "section_id": "appsec1", "items": []}, url=url
            )
        elif url in {
            "http://localhost:8080/Plone/my-doc/back/appg1/ref-list",
            "http://localhost:8080/Plone/my-doc/back/appg1/app1/ref-list",
            "http://localhost:8080/Plone/my-doc/back/ref-list",
            "http://localhost:8080/Plone/my-doc/body/sec1/ref-list",
        }:
            return make_response(
                status_code=200,
                json={
                    "@id": url,
                    "@type": "RefList",
                    "label_title_raw": "<label>R</label><title>References</title>",
                    "content_raw": "<p>Reference content.</p>",
                    "section_id": "ref-list",
                },
                url=url,
            )
        elif url in {
            "http://localhost:8080/Plone/my-doc/back/appg1/app1/glossary",
            "http://localhost:8080/Plone/my-doc/back/glossary",
            "http://localhost:8080/Plone/my-doc/body/sec1/glossary",
        }:
            return make_response(
                status_code=200,
                json={
                    "@id": url,
                    "@type": "Glossary",
                    "label_title_raw": "<label>G</label><title>Glossary</title>",
                    "content_raw": "<p>Glossary content.</p>",
                    "section_id": "glossary",
                },
                url=url,
            )
        elif url == "http://localhost:8080/Plone/@relations" and kwargs.get("params") in (
            {"source": "/my-doc"},
            {"target": "/my-doc"},
        ):
            return make_response(
                status_code=200,
                json={"relations": {"relatedItems": {"items": []}}},
                url=url,
            )
        else:
            return make_response(status_code=404, url=url)

    mocker.patch.object(adapter.httpx_client, "get", side_effect=mock_get_side_effect)

    # Perform document retrieval
    doc, _fetch_meta = adapter.get_jats_document("/my-doc")

    # Assert correct domain models structure reconstruction
    assert isinstance(doc, JATSDocument)
    assert doc.article.front.title == "Hello"
    assert len(doc.article.body.sections) == 1

    sec = doc.article.body.sections[0]
    assert isinstance(sec, Section)
    assert sec.title == "Intro Title"
    assert sec.sec_type == "intro"
    assert sec.section_id == "sec1"
    assert len(sec.sections) == 3

    sub = sec.sections[0]
    assert isinstance(sub, Section)
    assert sub.title == "Sub Title"
    assert sub.section_id == "sub1"

    glossary = sec.sections[1]
    assert isinstance(glossary, Glossary)
    assert glossary.title == "Glossary"
    assert glossary.label == "G"
    assert glossary.section_id == "glossary"
    assert glossary.content_raw == "<p>Glossary content.</p>\n"

    ref_list = sec.sections[2]
    assert isinstance(ref_list, RefList)
    assert ref_list.title == "References"
    assert ref_list.label == "R"
    assert ref_list.section_id == "ref-list"
    assert ref_list.content_raw == "<p>Reference content.</p>\n"

    back = doc.article.back
    assert isinstance(back, Back)
    assert len(back.sections) == 3

    back_glossary = back.sections[0]
    assert isinstance(back_glossary, Glossary)
    assert back_glossary.title == "Glossary"
    assert back_glossary.label == "G"
    assert back_glossary.section_id == "glossary"
    assert back_glossary.content_raw == "<p>Glossary content.</p>\n"

    back_reflist = back.sections[1]
    assert isinstance(back_reflist, RefList)
    assert back_reflist.title == "References"
    assert back_reflist.label == "R"
    assert back_reflist.section_id == "ref-list"
    assert back_reflist.content_raw == "<p>Reference content.</p>\n"

    app_group = back.sections[2]
    assert isinstance(app_group, AppendixGroup)
    assert app_group.label == "G1"
    assert app_group.section_id == "app-group-1"
    assert len(app_group.sections) == 2

    appg_reflist = app_group.sections[0]
    assert isinstance(appg_reflist, RefList)
    assert appg_reflist.title == "References"
    assert appg_reflist.label == "R"
    assert appg_reflist.section_id == "ref-list"
    assert appg_reflist.content_raw == "<p>Reference content.</p>\n"

    app = app_group.sections[1]
    assert isinstance(app, Appendix)
    app = app_group.sections[1]
    assert isinstance(app, Appendix)
    assert app.section_id == "app1"
    assert app.title == "Appendix 1"
    assert len(app.sections) == 3

    app_sec = app.sections[0]
    assert isinstance(app_sec, Section)
    assert app_sec.title == "App Sec Title"
    assert app_sec.section_id == "appsec1"

    app_ref_list = app.sections[1]
    assert isinstance(app_ref_list, RefList)
    assert app_ref_list.title == "References"
    assert app_ref_list.label == "R"
    assert app_ref_list.section_id == "ref-list"
    assert app_ref_list.content_raw == "<p>Reference content.</p>\n"

    app_glossary = app.sections[2]
    assert isinstance(app_glossary, Glossary)
    assert app_glossary.title == "Glossary"
    assert app_glossary.label == "G"
    assert app_glossary.section_id == "glossary"
    assert app_glossary.content_raw == "<p>Glossary content.</p>\n"


def test_plone_storage_adapter_get_jats_document_part_rejects_traversal(clean_env, mocker):
    os.environ["PLONE_BASE_URL"] = "http://localhost:8080/Plone"
    os.environ["PLONE_USERNAME"] = "admin"
    os.environ["PLONE_PASSWORD"] = "secret"
    adapter = PloneStorageAdapter()
    fetch_part = mocker.patch.object(PloneDownloadService, "fetch_article_part")

    with pytest.raises(ValueError, match="parent directory references"):
        adapter.get_jats_document_part("/my-doc", "body/%2e%2e/other")

    fetch_part.assert_not_called()


# def test_plone_storage_adapter_get_jats_document_relations_failure_is_internal_error(clean_env, mocker):
#     os.environ["PLONE_BASE_URL"] = "http://localhost:8080/Plone"
#     os.environ["PLONE_USERNAME"] = "admin"
#     os.environ["PLONE_PASSWORD"] = "secret"
#     os.environ["IEH_BASE_URL"] = "http://localhost:8000"
#     adapter = PloneStorageAdapter()

#     mocker.patch.object(
#         PloneDownloadService,
#         "fetch_article",
#         return_value=mocker.sentinel.article,
#     )
#     mocker.patch.object(
#         adapter.httpx_client,
#         "get",
#         return_value=make_response(
#             status_code=404,
#             url="http://localhost:8080/Plone/@relations?source=/my-doc",
#         ),
#     )

#     with pytest.raises(InternalError, match="Error fetching related articles for /my-doc"):
#         adapter.get_jats_document("/my-doc")


def test_plone_storage_adapter_get_jats_document_missing_parts(clean_env, mocker):
    os.environ["PLONE_BASE_URL"] = "http://localhost:8080/Plone"
    os.environ["PLONE_USERNAME"] = "admin"
    os.environ["PLONE_PASSWORD"] = "secret"
    os.environ["IEH_BASE_URL"] = "http://localhost:8000"
    adapter = PloneStorageAdapter()

    # Return incomplete article structure (missing Front/Body/Back)
    mock_response = make_response(
        status_code=200,
        json={
            "@id": "http://localhost:8080/Plone/my-doc",
            "@type": "Article",
            "items": [],
        },
        url="http://localhost:8080/Plone/my-doc",
    )
    mocker.patch.object(adapter.httpx_client, "get", return_value=mock_response)

    with pytest.raises(ValueError, match="Article must contain Front and Body"):
        adapter.get_jats_document("/my-doc")


# ----------------------------------------------------
# Tests for PloneStorageAdapter save_jats_document (Save)
# ----------------------------------------------------


def test_plone_storage_adapter_save_jats_document_success(clean_env, mocker):
    os.environ["PLONE_BASE_URL"] = "http://localhost:8080/Plone"
    os.environ["PLONE_USERNAME"] = "admin"
    os.environ["PLONE_PASSWORD"] = "secret"
    adapter = PloneStorageAdapter()

    # Reusable responses
    res_200 = lambda url: make_response(status_code=200, json={}, url=url)

    # Dict to keep track of created objects in Plone
    created_posts = []

    def mock_post_side_effect(url, *args, **kwargs):
        json_body = kwargs.get("json", {})
        item_id = json_body.get("id") or json_body.get("title") or "item"
        new_url = f"{url}/{item_id}".lower()
        created_posts.append((url, json_body))
        return make_response(status_code=201, json={"@id": new_url}, method="POST", url=url)

    # The container "jats-file" already exists in Plone
    mocker.patch.object(adapter.httpx_client, "get", side_effect=lambda url, *args, **kwargs: res_200(url))
    mocker.patch.object(adapter.httpx_client, "post", side_effect=mock_post_side_effect)

    # Let's create a minimal JATSDocument to save
    front = Front.empty()
    front.title = "Save Test"
    sub_sec = Section(
        sec_type="sub", label_title_raw="<title>Sub</title>", content_raw="Subcontent", section_id="sub1", sections=[]
    )
    body_sec = Section(
        sec_type="main", label_title_raw="<title>Main</title>", content_raw="Maincontent", section_id="sec1", sections=[sub_sec]
    )
    body = Body(sections=[body_sec])
    appendix_section = Section(
        sec_type=None,
        label_title_raw="<title>Appendix section</title>",
        content_raw="Appendix content",
        section_id="appsec1",
        sections=[],
    )
    appendix = Appendix(
        sec_type="annex",
        label_title_raw="<title>Appendix</title>",
        content_raw=None,
        section_id="app1",
        sections=[appendix_section],
    )
    back = Back(
        sections=[
            Glossary(
                label_title_raw="<label>G</label><title>Glossary</title>",
                content_raw="<p>Glossary content.</p>",
                section_id="glossary",
            ),
            RefList(
                label_title_raw="<label>R</label><title>References</title>",
                content_raw="<p>Reference content.</p>",
                section_id="ref-list",
            ),
            AppendixGroup(
                sec_type="appendices",
                label_title_raw="<title>Appendix group</title>",
                content_raw=None,
                section_id="app-group1",
                sections=[appendix],
            ),
        ]
    )
    article = Article(front=front, body=body, back=back)
    document = JATSDocument(article=article)

    # Save document to Plone
    article_path = adapter.create_empty_article(front, "jats-file")[0]
    path = adapter.create_article_content(document, article_path)

    # Verify return value is path of created article
    assert article_path == "/jats-file/save test".lower()
    assert article_path == path

    # Check that Folders, Article, Front, Body, Sections were recursively posted
    post_types = [p[1].get("@type") for p in created_posts]
    # Folders should not be created
    assert "Folder" not in post_types
    assert "Article" in post_types
    assert "Body" in post_types
    assert "Section" in post_types
    assert "Glossary" in post_types
    assert "RefList" in post_types
    assert "AppendixGroup" in post_types
    assert "Appendix" in post_types

    glossary_post = next(post for _, post in created_posts if post.get("@type") == "Glossary")
    assert glossary_post["title"] == "Glossary"
    assert glossary_post["label_title_raw"] == "<label>G</label><title>Glossary</title>"
    assert glossary_post["section_id"] == "glossary"
    assert glossary_post["content_raw"] == "<p>Glossary content.</p>"

    ref_list_post = next(post for _, post in created_posts if post.get("@type") == "RefList")
    assert ref_list_post["title"] == "References"
    assert ref_list_post["label_title_raw"] == "<label>R</label><title>References</title>"
    assert ref_list_post["section_id"] == "ref-list"
    assert ref_list_post["content_raw"] == "<p>Reference content.</p>"

    section_ids = {
        post["section_id"] for _, post in created_posts
        if post.get("@type") == "Section"
    }
    assert section_ids == {"sec1", "sub1", "appsec1"}
    appendix_group_post = next(post for _, post in created_posts if post.get("@type") == "AppendixGroup")
    assert appendix_group_post["section_id"] == "app-group1"
    appendix_post = next(post for _, post in created_posts if post.get("@type") == "Appendix")
    assert appendix_post["section_id"] == "app1"

    # Verify section nesting posting URL
    sec_posts = [p for p in created_posts if p[1].get("@type") == "Section"]
    assert len(sec_posts) == 3

    sub_sec_url = sec_posts[1][0]
    # Subsection is posted *inside* parent section URL
    assert "main" in sub_sec_url


# ----------------------------------------------------
# Tests for PloneModifyService asset collection
# ----------------------------------------------------


def make_modify_service():
    from jats_storage_adapters.plone_storage_adapter.modify import PloneModifyService

    return PloneModifyService("http://localhost:8080/Plone", httpx.Client())


def make_article_with_content(content_raw: str) -> Article:
    section = Section(
        sec_type="main",
        label_title_raw="<title>Main</title>",
        content_raw=content_raw,
        section_id="sec1",
        sections=[],
    )
    return Article(front=Front.empty(), body=Body(sections=[section]), back=None)


def test_plone_storage_adapter_create_empty_article_rejects_missing_container(clean_env, mocker):
    os.environ["PLONE_BASE_URL"] = "http://localhost:8080/Plone"
    os.environ["PLONE_USERNAME"] = "admin"
    os.environ["PLONE_PASSWORD"] = "secret"
    adapter = PloneStorageAdapter()

    created_posts = []

    def mock_post_side_effect(url, *args, **kwargs):
        # Plone answers 404 for a container that does not exist (e.g. a typo in the path)
        if url == "http://localhost:8080/Plone/jats-fiel":
            return make_response(status_code=404, json={}, method="POST", url=url)
        created_posts.append((url, kwargs.get("json", {})))
        return make_response(status_code=201, json={"@id": f"{url}/x"}, method="POST", url=url)

    mocker.patch.object(adapter.httpx_client, "post", side_effect=mock_post_side_effect)

    front = Front.empty()
    front.title = "Typo Test"
    with pytest.raises(InternalError, match="Error creating empty article in jats-fiel"):
        adapter.create_empty_article(front, "jats-fiel")

    assert created_posts == []


def test_plone_adapter_public_urls_use_external_url(clean_env, monkeypatch):
    monkeypatch.setenv("PLONE_BASE_URL", "http://traefik:8081/Plone")
    monkeypatch.setenv("PLONE_EXTERNAL_URL", "https://www.example.org/plone/")
    monkeypatch.setenv("PLONE_USERNAME", "admin")
    monkeypatch.setenv("PLONE_PASSWORD", "secret")

    adapter = PloneStorageAdapter()
    assert adapter.get_url_from_path("/articles/a") == "http://traefik:8081/Plone/articles/a"
    assert adapter.get_public_url_from_path("/articles/a") == "https://www.example.org/plone/articles/a"
    assert adapter.get_own_webcode_url("ABC") == "https://www.example.org/plone/resolvewebcode/ABC"


def test_plone_adapter_public_urls_default_to_base_url(clean_env, monkeypatch):
    monkeypatch.setenv("PLONE_BASE_URL", "http://localhost:8080/Plone")
    monkeypatch.delenv("PLONE_EXTERNAL_URL", raising=False)
    monkeypatch.setenv("PLONE_USERNAME", "admin")
    monkeypatch.setenv("PLONE_PASSWORD", "secret")

    adapter = PloneStorageAdapter()
    assert adapter.get_own_webcode_url("ABC") == "http://localhost:8080/Plone/resolvewebcode/ABC"


@pytest.mark.parametrize("language, article_slug", [("en", "123-en"), ("fr", "123-de")])
def test_link_candidate_detection_with_article_namespaces(monkeypatch, language, article_slug):
    monkeypatch.setenv("IEH_BASE_URL", "http://ieh.example.test")
    monkeypatch.setenv("PLONE_EXTERNAL_URL", "https://plone.example.test/rules/")
    internal_url = "http://traefik:8081/Plone"

    def search(request: httpx.Request) -> httpx.Response:
        assert request.method == "POST"
        assert request.url == f"{internal_url}/@querystring-search"
        return httpx.Response(
            200,
            json={
                "items": [
                    {"@id": f"{internal_url}/articles/123-de", "xml_lang": "de"},
                    {"@id": f"{internal_url}/articles/123-en", "xml_lang": "en"},
                ]
            },
        )

    with httpx.Client(transport=httpx.MockTransport(search)) as client:
        service = PloneDownloadService(internal_url, client)
        section = Section(
            sec_type="main",
            label_title_raw="<title>Main</title>",
            content_raw=(
                '<p>DGUV Information 123-456 '
                '<ext-link xlink:href="https://example.test">Link</ext-link></p>'
                "<p><mml:math><mml:mi>x</mml:mi></mml:math></p>"
            ),
            section_id="sec1",
            sections=[],
        )

        service._PloneDownloadService__find_and_replace_links_in_section(None, language, section)

        root = etree.fromstring(
            f'<root xmlns:mml="http://www.w3.org/1998/Math/MathML" '
            f'xmlns:xlink="http://www.w3.org/1999/xlink">{section.content_raw}</root>'
        )
        article_link = root.xpath(
            f'.//ext-link[@xlink:href="https://plone.example.test/rules/articles/{article_slug}"]',
            namespaces={"xlink": "http://www.w3.org/1999/xlink"},
        )
        assert len(article_link) == 1
        assert article_link[0].text == "DGUV Information 123-456"
        assert root.find(".//{http://www.w3.org/1998/Math/MathML}math") is not None


def test_link_replacements_take_precedence_over_article_lookup(clean_env, mocker):
    os.environ["IEH_BASE_URL"] = "http://ieh.example.test"
    with httpx.Client() as client:
        service = PloneDownloadService("http://plone.example.test/Plone", client)
        lookup = mocker.patch.object(
            service,
            "_PloneDownloadService__get_href_from_article_id",
            return_value="https://plone.example.test/articles/123",
        )
        section = Section(
            sec_type="main",
            label_title_raw="<title>Main</title>",
            content_raw="<p>DGUV Vorschrift 40 and DGUV Information 123-456</p>",
            section_id="sec1",
            sections=[],
        )

        service._PloneDownloadService__find_and_replace_links_in_section(
            None, "de", section, {"DGUV Vorschrift 40": "https://example.org/v40"}
        )

        root = etree.fromstring(
            f'<root xmlns:xlink="http://www.w3.org/1999/xlink">{section.content_raw}</root>'
        )
        hrefs = {link.text: link.get("{http://www.w3.org/1999/xlink}href") for link in root.iter("ext-link")}
        assert hrefs == {
            "DGUV Vorschrift 40": "https://example.org/v40",
            "DGUV Information 123-456": "https://plone.example.test/articles/123",
        }
        lookup.assert_called_once_with("DGUV Information 123-456", "de")
