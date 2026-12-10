"""Store JATS articles and their attachments in a local directory."""

import mimetypes
import os
import re
import shutil
from collections import Counter
from collections.abc import Iterator
from datetime import datetime
from itertools import count
from pathlib import Path
from tempfile import NamedTemporaryFile
from urllib.parse import unquote, urlencode, urlsplit

from jats_classes import Article, Body, Front, JATSClassInterface, JATSDocument
from lxml import etree

from .errors import DuplicateException, PathNotFoundExpection
from .interface import GetJATSDocumentOptions, StorageAdapter
from .plone_storage_adapter.utils import sign_media, verify_media_signature

ARTICLE_XML = "article.xml"
MEDIA_DIR = "media"


def _write_file(path: Path, content: bytes, *, replace: bool = False) -> None:
    temporary = NamedTemporaryFile(dir=path.parent, delete=False)
    temporary_path = Path(temporary.name)
    try:
        with temporary:
            temporary.write(content)
        if replace:
            temporary_path.replace(path)
        else:
            path.hardlink_to(temporary_path)
    finally:
        temporary_path.unlink(missing_ok=True)


class DiskStorageAdapter(StorageAdapter):
    """Store one serialized JATS document per article directory."""

    def __init__(self, root: str | os.PathLike[str] | None = None):
        configured_root = root if root is not None else os.environ.get("DISK_STORAGE_ROOT")
        if not configured_root:
            raise ValueError("DISK_STORAGE_ROOT environment variable is not set")
        self.root = Path(configured_root).resolve()
        self.root.mkdir(parents=True, exist_ok=True)

    def _location(self, path: str) -> Path:
        parts = path.strip("/").split("/") if path.strip("/") else []
        if any(part in {"", ".", ".."} or "\\" in part or "\0" in part for part in parts):
            raise ValueError("Invalid storage path")
        location = self.root
        for part in parts:
            location = location / part
            if location.is_symlink():
                raise ValueError("Storage paths must not contain symlinks")
        return location

    def _path(self, location: Path) -> str:
        relative = location.relative_to(self.root)
        return "/" if relative == Path(".") else f"/{relative.as_posix()}"

    def _article_file(self, path: str) -> Path:
        directory = self._location(path)
        if directory == self.root or MEDIA_DIR in directory.relative_to(self.root).parts:
            raise PathNotFoundExpection(path)
        xml = self._location(f"{self._path(directory)}/{ARTICLE_XML}")
        if not xml.is_file():
            raise PathNotFoundExpection(path)
        return xml

    def get_url_from_path(self, path: str) -> str:
        return self._location(path).as_uri()

    def get_path_from_url(self, url: str) -> str:
        parsed = urlsplit(url)
        if parsed.scheme != "file" or parsed.netloc or parsed.query or parsed.fragment:
            raise ValueError("Expected a local storage file URL")
        path = self._path(Path(unquote(parsed.path)))
        return self._path(self._location(path))

    def create_empty_article(
        self, front: Front, container: str, create_media_container: bool = False
    ) -> tuple[str, str | None]:
        parent = self._location(container)
        relative = parent.relative_to(self.root)
        if MEDIA_DIR in relative.parts or any(
            (folder / ARTICLE_XML).exists()
            for folder in (parent, *parent.parents)
            if folder.is_relative_to(self.root) and folder != self.root
        ):
            raise ValueError("Cannot create an article inside another article")
        parent.mkdir(parents=True, exist_ok=True)
        slug = re.sub(r"[^a-z0-9]+", "-", (front.webcode or front.title or "").lower()).strip("-")[:100]
        slug = slug or "article"
        if slug == MEDIA_DIR:
            slug = "media-article"
        for index in count(1):
            directory = parent / (slug if index == 1 else f"{slug}-{index}")
            try:
                directory.mkdir()
            except FileExistsError:
                continue
            break

        media = directory / MEDIA_DIR
        try:
            if create_media_container:
                media.mkdir()
            empty = JATSDocument(Article(front, Body([]), None))
            _write_file(directory / ARTICLE_XML, empty.to_xml().encode("utf-8"))
        except Exception:
            shutil.rmtree(directory)
            raise
        return self._path(directory), self._path(media) if create_media_container else None

    def create_article_content(self, document: JATSDocument, container: str) -> str:
        xml = self._article_file(container)
        _write_file(xml, document.to_xml().encode("utf-8"), replace=True)
        return self._path(xml.parent)

    def upload_file(self, file: bytes, filename: str, container: str, status: str | None = None) -> str:
        if filename in {"", ".", ".."} or any(char in filename for char in "/\\\0"):
            raise ValueError("Invalid attachment filename")
        directory = self._location(container)
        if not directory.is_dir():
            raise PathNotFoundExpection(container)
        name = Path(filename)
        for index in count(1):
            candidate = filename if index == 1 else f"{name.stem}-{index}{name.suffix}"
            if candidate == ARTICLE_XML:
                continue
            try:
                _write_file(directory / candidate, file)
            except FileExistsError:
                continue
            return f"/{candidate}"

    def get_media(self, path: str, filename: str, signature: str) -> tuple[bytes, str]:
        article, name, valid = verify_media_signature(path, filename, signature)
        if not valid or not name or "/" in name:
            raise ValueError("Invalid path, filename or signature")
        xml = self._article_file(article)
        media = self._location(f"{self._path(xml.parent)}/{MEDIA_DIR}/{name}")
        if not media.is_file():
            raise PathNotFoundExpection(name)
        return media.read_bytes(), mimetypes.guess_type(name)[0] or "application/octet-stream"

    def _read_document(self, path: str) -> JATSDocument:
        xml = self._article_file(path)
        parser = etree.XMLParser(load_dtd=False, resolve_entities=False, no_network=True)
        try:
            root = etree.fromstring(xml.read_bytes(), parser=parser)
        except FileNotFoundError as exc:
            raise PathNotFoundExpection(path) from exc
        if root.tag != "article":
            raise ValueError("Expected a JATS article")
        return JATSDocument(Article.from_xml_element(root))

    def get_jats_document(self, path: str, options: GetJATSDocumentOptions | None = None) -> JATSDocument:
        document = self._read_document(path)
        canonical_path = self._path(self._location(path))

        def media_url(url: str, _: tuple[bytes, str] | None) -> str:
            filename = url.removeprefix("/")
            if filename in {"", ".", ".."} or any(char in filename for char in "/\\\0") or urlsplit(url).scheme:
                return url
            media = self._location(f"{canonical_path}/{MEDIA_DIR}/{filename}")
            if not media.is_file():
                return url
            base_url = os.environ.get("IEH_BASE_URL")
            if not base_url:
                raise ValueError("IEH_BASE_URL environment variable is not set")
            article, name, signature = sign_media(canonical_path, filename)
            query = urlencode({"path": article, "filename": name, "signature": signature})
            return f"{base_url.rstrip('/')}/media/?{query}"

        document.replace_media_links(media_url)
        return document

    def get_metadata(self, path: str) -> Front:
        return self._read_document(path).article.front

    @staticmethod
    def _children(node: JATSClassInterface) -> dict[str, JATSClassInterface]:
        if isinstance(node, Article):
            children: dict[str, JATSClassInterface] = {"body": node.body}
            if node.back is not None:
                children["back"] = node.back
            return children

        sections = getattr(node, "sections", [])
        identifiers = Counter(section.section_id for section in sections)
        children = {}
        for index, section in enumerate(sections, start=1):
            identifier = section.section_id
            if not identifier or identifiers[identifier] != 1 or not re.fullmatch(r"[A-Za-z_][\w.-]*", identifier):
                identifier = str(index)
            children[identifier] = section
        return children

    def get_jats_document_part(
        self, path: str, sub_path: str, options: GetJATSDocumentOptions | None = None
    ) -> tuple[JATSClassInterface, Front, int]:
        article = self.get_jats_document(path, options).article
        part: JATSClassInterface = article
        segments = sub_path.strip("/").split("/")
        for segment in segments:
            child = self._children(part).get(segment)
            if child is None:
                raise PathNotFoundExpection(f"{path}/{sub_path}")
            part = child
        return part, article.front, max(0, len(segments) - 2)

    def get_structure_tree(self, path: str, max_level: int | None = None) -> list[dict]:
        def tree(node: JATSClassInterface, parent: str = "", level: int = 1) -> list[dict]:
            if max_level is not None and level > max_level:
                return []
            result = []
            for identifier, child in self._children(node).items():
                child_path = f"{parent}/{identifier}" if parent else identifier
                result.append(
                    {
                        "id": identifier,
                        "path": child_path,
                        "level": level,
                        "type": type(child).__name__,
                        "children": tree(child, child_path, level + 1),
                    }
                )
            return result

        return tree(self._read_document(path).article)

    def _articles(self) -> Iterator[tuple[str, Path]]:
        for directory, subdirectories, files in os.walk(self.root):
            parent = Path(directory)
            if parent == self.root or ARTICLE_XML not in files:
                subdirectories[:] = [
                    name for name in subdirectories if name != MEDIA_DIR and not (parent / name).is_symlink()
                ]
                continue
            subdirectories.clear()
            xml = parent / ARTICLE_XML
            if not xml.is_symlink() and xml.is_file():
                yield self._path(parent), xml

    def _metadata(self) -> Iterator[tuple[str, Front]]:
        for path, _ in self._articles():
            try:
                yield path, self.get_metadata(path)
            except PathNotFoundExpection:
                continue

    def get_path_from_webcode(self, webcode: str) -> str:
        matches = [path for path, front in self._metadata() if front.webcode == webcode]
        if not matches:
            raise PathNotFoundExpection(webcode)
        if len(matches) > 1:
            raise DuplicateException(webcode)
        return matches[0]

    def get_related_articles(self, path: str) -> tuple[list[str], list[str]]:
        front = self.get_metadata(path)
        canonical_path = self._path(self._location(path))
        entries = list(self._metadata())
        webcodes = Counter(metadata.webcode for _, metadata in entries)

        def resolve(attribute: str) -> list[str]:
            outgoing = getattr(front, attribute) or []
            related = []
            for candidate, metadata in entries:
                if candidate == canonical_path:
                    continue
                incoming = getattr(metadata, attribute) or []
                if (
                    metadata.webcode in outgoing
                    and webcodes[metadata.webcode] == 1
                    or front.webcode in incoming
                    and webcodes[front.webcode] == 1
                ):
                    related.append(candidate)
            return sorted(related)

        return resolve("related_articles"), resolve("related_articles_translations")

    def link_related_articles(self) -> list[str]:
        """Relationships are resolved on read, so no stored articles change."""
        return []

    def delete_article(self, path: str) -> None:
        shutil.rmtree(self._article_file(path).parent)

    def list_articles(
        self,
        fachbereiche: list[str] | None = None,
        sachgebiete: list[str] | None = None,
        organisationseinheiten: list[str] | None = None,
        rubriken: list[str] | None = None,
        modified_since: datetime | None = None,
        get_webcodes: bool = False,
        batch_start: int = 0,
        batch_size: int | None = None,
    ) -> tuple[list[str], int]:
        filters = {
            "fachbereich": fachbereiche,
            "sachgebiet": sachgebiete,
            "organisationseinheit": organisationseinheiten,
            "journal_title": rubriken,
        }
        matches = []
        for path, xml in sorted(self._articles()):
            try:
                if modified_since is not None and xml.stat().st_mtime <= modified_since.timestamp():
                    continue
                front = self.get_metadata(path) if get_webcodes or any(filters.values()) else None
            except (FileNotFoundError, PathNotFoundExpection):
                continue
            if front is not None and any(
                values and getattr(front, field) not in values for field, values in filters.items()
            ):
                continue
            matches.append((front.webcode or "") if get_webcodes and front is not None else path)

        end = None if batch_size is None else batch_start + batch_size
        return matches[batch_start:end], len(matches)

    def list_fachbereiche(self) -> list[str]:
        return sorted({front.fachbereich for _, front in self._metadata() if front.fachbereich})

    def list_fachbereiche_tree(self) -> dict[str, list[str]]:
        tree: dict[str, set[str]] = {}
        for _, front in self._metadata():
            if front.fachbereich:
                subjects = tree.setdefault(front.fachbereich, set())
                if front.sachgebiet:
                    subjects.add(front.sachgebiet)
        return {area: sorted(tree[area]) for area in sorted(tree)}

    def list_sachgebiete(self, fachbereich: str | None = None) -> list[str]:
        return sorted(
            {
                front.sachgebiet
                for _, front in self._metadata()
                if front.sachgebiet and (fachbereich is None or front.fachbereich == fachbereich)
            }
        )
