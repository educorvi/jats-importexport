from datetime import datetime, timezone
from urllib.parse import parse_qs, urlsplit

import pytest
from jats_classes import JATSDocument
from lxml import etree

from jats_storage_adapters import DiskStorageAdapter
from jats_storage_adapters.errors import DuplicateException, PathNotFoundExpection
from jats_storage_adapters.interface import AvailableStorageAdapters


def make_document(webcode):
    document = JATSDocument.from_xml(
        """<article xmlns:xlink="http://www.w3.org/1999/xlink">
        <front><journal-meta/><article-meta><title-group><article-title>Test</article-title></title-group></article-meta></front>
        <body><sec id="intro"><title>Introduction</title>
          <p><inline-graphic xlink:href="/image.png"/></p>
          <sec><title>Nested</title><p>More</p></sec>
        </sec></body></article>""",
        None,
    )
    document.article.front.webcode = webcode
    return document


def test_disk_round_trip(tmp_path, monkeypatch):
    monkeypatch.setenv("DISK_STORAGE_ROOT", str(tmp_path))
    monkeypatch.setenv("IEH_BASE_URL", "http://testserver")
    monkeypatch.setattr("jats_storage_adapters.plone_storage_adapter.utils.LINK_SIGNING_KEY", "test")
    adapter = AvailableStorageAdapters.create_instance_by_name("disk")
    assert isinstance(adapter, DiskStorageAdapter)
    document = make_document("A1")
    path, media = adapter.create_empty_article(document.article.front, "/journal", True)
    assert adapter.get_metadata(path).webcode == "A1"
    assert adapter.get_jats_document(path).article.body.sections == []
    assert adapter.upload_file(b"first", "image.png", media) == "/image.png"
    assert adapter.upload_file(b"second", "image.png", media) == "/image-2.png"
    assert adapter.create_article_content(document, path) == path
    assert (tmp_path / "journal/a1/article.xml").read_text() == document.to_xml()
    assert adapter.get_path_from_url(adapter.get_url_from_path(path)) == path

    exported = etree.fromstring(adapter.get_jats_document(path).article.to_xml().encode())
    href = exported.find(".//inline-graphic").get("{http://www.w3.org/1999/xlink}href")
    query = parse_qs(urlsplit(href).query)
    params = {name: values[0] for name, values in query.items()}
    assert adapter.get_media(**params) == (b"first", "image/png")
    with pytest.raises(ValueError):
        adapter.get_media(**(params | {"signature": "invalid"}))
    for unsafe in ("/../outside", "/journal/./a1"):
        with pytest.raises(ValueError):
            adapter.get_jats_document(unsafe)
    (tmp_path / "alias").symlink_to(tmp_path / "journal", target_is_directory=True)
    with pytest.raises(ValueError):
        adapter.delete_article("/alias/a1")
    with pytest.raises(PathNotFoundExpection):
        adapter.delete_article("/journal")
    adapter.delete_article(path)
    assert not (tmp_path / "journal/a1").exists()


def test_disk_partial_exports(tmp_path):
    adapter = DiskStorageAdapter(tmp_path)
    document = make_document("A1")
    path, _ = adapter.create_empty_article(document.article.front, "/")
    adapter.create_article_content(document, path)
    tree = adapter.get_structure_tree(path)
    nested = tree[0]["children"][0]["children"][0]
    assert nested == {"id": "1", "path": "body/intro/1", "level": 3, "type": "Section", "children": []}
    section, front, level = adapter.get_jats_document_part(path, nested["path"])
    assert (section.title, front.webcode, level) == ("Nested", "A1", 1)
    assert adapter.get_structure_tree(path, max_level=2)[0]["children"][0]["children"] == []
    with pytest.raises(PathNotFoundExpection):
        adapter.get_jats_document_part(path, "body/../intro")


def test_disk_listing_and_relationships(tmp_path):
    adapter = DiskStorageAdapter(tmp_path)
    first, second = make_document("A1"), make_document("B2")
    first.article.front.fachbereich = "Area"
    first.article.front.sachgebiet = "Subject"
    first.article.front.organisationseinheit = "Unit"
    first.article.front.journal_title = "Journal"
    first.article.front.related_articles_map = {"B2": "Related", "UNKNOWN": ""}
    second.article.front.related_articles_translations_map = {"A1": ("Translation", "en")}
    path_b, _ = adapter.create_empty_article(second.article.front, "/")
    adapter.create_article_content(second, path_b)
    path_a, _ = adapter.create_empty_article(first.article.front, "/")
    adapter.create_article_content(first, path_a)
    assert adapter.list_articles() == ([path_a, path_b], 2)
    assert adapter.list_articles(get_webcodes=True, batch_start=1, batch_size=1) == (["B2"], 2)
    assert adapter.list_articles(
        fachbereiche=["Area"], sachgebiete=["Subject"], organisationseinheiten=["Unit"], rubriken=["Journal"]
    ) == ([path_a], 1)
    assert adapter.list_articles(modified_since=datetime(2100, 1, 1, tzinfo=timezone.utc)) == ([], 0)
    assert adapter.list_fachbereiche() == ["Area"]
    assert adapter.list_fachbereiche_tree() == {"Area": ["Subject"]}
    assert adapter.list_sachgebiete("Area") == ["Subject"]
    assert adapter.list_sachgebiete("Missing") == []
    assert adapter.get_path_from_webcode("A1") == path_a
    assert adapter.get_related_articles(path_a) == ([path_b], [path_b])
    assert adapter.get_related_articles(path_b) == ([path_a], [path_a])
    assert adapter.link_related_articles() == []
    assert adapter.get_metadata(path_a).related_articles == ["B2", "UNKNOWN"]
    duplicate, _ = adapter.create_empty_article(first.article.front, "/")
    assert duplicate != path_a
    with pytest.raises(DuplicateException):
        adapter.get_path_from_webcode("A1")
