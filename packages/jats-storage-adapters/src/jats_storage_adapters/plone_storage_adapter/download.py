"""Plone Download Service implementation.

Provides functionality to download files and articles from a Plone CMS instance.
"""

import logging
import os
import re
from collections.abc import Callable
from typing import Any, NotRequired
from urllib.parse import urlencode

import httpx
from jats_classes import (
    Appendix,
    AppendixGroup,
    Article,
    Back,
    Body,
    Front,
    GenericSection,
    JATSClassInterface,
    SchemaValidator,
    Section,
)
from jats_classes.section import Glossary, RefList
from lxml import etree
from shared.XMLParser import create_xml_parser

from ..errors import DuplicateException, InternalError, PathNotFoundExpection
from ..interface import EDIT_PI
from ..interface import GetJATSDocumentOptions as BaseGetJATSDocumentOptions
from .utils import (
    get_path_from_plone_object,
    get_path_from_url,
    get_url_from_path,
    sign_media,
    verify_media_signature,
)

logger = logging.getLogger(__name__)


class PloneGetJATSDocumentOptions(BaseGetJATSDocumentOptions):
    """Retrieval options understood specifically by the Plone adapter."""

    pre_requested_sections: NotRequired[dict[str, dict[str, Any]] | None]


# Processing Instruction to append to Label / Title
EDIT_PI_PLONE = EDIT_PI.format(url="{url}/edit")

# review state mapping from vur workflow
# status in plone with vur workflow -> status in jats
REVIEW_STATE_MAPPING: dict[str, str] = {
    "internally_published": "intern veröffentlicht",
    "published": "veröffentlicht",
    "private": "privat",
    "draft": "Entwurf",
}
DEFAULT_REVIEW_STATE: str = "draft"

_XLINK_NS = "http://www.w3.org/1999/xlink"
_MML_NS = "http://www.w3.org/1998/Math/MathML"
_XLINK_HREF = f"{{{_XLINK_NS}}}href"
_XLINK_TITLE = f"{{{_XLINK_NS}}}title"
_XLINK_SHOW = f"{{{_XLINK_NS}}}show"

# Regular expression patterns for identifying DGUV references in text
DASHES = "\u002d\u2013\u2014"
TITLE_PATTERN = rf"(?:DGUV[{DASHES}\s](?:Vorschrift|Regel|Information|Grundsatz))"
NUMBER_PATTERN = rf"\d+(?:[{DASHES}]\d+)?"
BOUNDARY_PATTERN = rf"(?![{DASHES}\d])"
REJECTED_PATTERN = r"(?!\s*[,/]\s*\d)(?!\s+(?:und|sowie|bzw\.|bzw|oder|and|or)\s+\d)"
LINK_PATTERN = re.compile(rf"{TITLE_PATTERN} {NUMBER_PATTERN}{BOUNDARY_PATTERN}{REJECTED_PATTERN}")


class PloneDownloadService:
    """Service class for handling Plone file downloads and article retrieval."""

    base_url: str
    ieh_base_url: str
    external_url: str
    httpx_client: httpx.Client

    def __init__(self, base_url: str, httpx_client: httpx.Client):
        self.base_url = base_url
        self.httpx_client = httpx_client

        external_url = os.environ.get("PLONE_EXTERNAL_URL")
        if external_url is None:
            logger.debug("PLONE_EXTERNAL_URL environment variable is not set, defaulting to PLONE_BASE_URL")
            external_url = base_url
        self.external_url = external_url.rstrip("/")

        ieh_base_url = os.environ.get("IEH_BASE_URL")
        if ieh_base_url is None:
            raise ValueError("IEH_BASE_URL environment variable is not set")
        self.ieh_base_url = ieh_base_url.rstrip("/")

    @staticmethod
    def __plone_status_to_jats_status(plone_status: str | None) -> str:
        if plone_status is None or plone_status not in REVIEW_STATE_MAPPING:
            plone_status = DEFAULT_REVIEW_STATE
        return REVIEW_STATE_MAPPING.get(plone_status, "")

    def get_media(self, path: str, filename: str, signature: str) -> tuple[bytes, str]:
        """Retrieve the binary content of a media file from the Plone storage system."""
        normalized_path, normalized_filename, valid = verify_media_signature(path, filename, signature)
        if not valid:
            raise ValueError("Invalid path, filename or signature.")
        full_path = f"{normalized_path}/articlemedia/{normalized_filename}"
        url = get_url_from_path(self.base_url, full_path)
        response = self.httpx_client.get(url, headers={"Accept": "*/*"})
        response.raise_for_status()
        content_type = response.headers.get("content-type")
        if not content_type or not isinstance(content_type, str):
            raise InternalError(f"Could not determine content-type for media file {filename} at {path}")
        return response.content, content_type

    def fetch_article(
        self, url: str, options: PloneGetJATSDocumentOptions | None = None
    ) -> tuple[Article, dict[str, Any]]:
        """Fetch and build an Article node with Front, Body, and Back from Plone."""
        data = self.__get_json(url, options)
        options = self.__try_prefetch_descendents(url, options)
        article = self.__fetch_article(data, options)
        has_copyright_restricted_images = [False]
        article.replace_media_links(
            self.__get_replace_media_links_callback(
                url, has_copyright_restricted_images, (options or {}).get("replace_copyright_restricted_images")
            ),
            cache=False,
        )
        self.__find_and_replace_link_candidates(article, article.front, (options or {}).get("link_replacements"))
        return article, {
            "has_copyright_restricted_images": has_copyright_restricted_images[0],
            "has_dguv_hint": article.front.has_dguv_hint,
        }

    def fetch_article_part(
        self, article_url: str, part_url: str, options: PloneGetJATSDocumentOptions | None = None
    ) -> tuple[JATSClassInterface, Front, dict[str, Any]]:
        """Fetch a part of an article and the front (metadata) from Plone."""
        data = self.__get_json(part_url, options)
        front = self.__fetch_front(self.__get_json(article_url, options))
        options = self.__try_prefetch_descendents(part_url, options)
        pt = data.get("@type")
        match pt:
            case "Article":
                part = self.__fetch_article(data, options)
            case "Body":
                part = self.__fetch_body(part_url, options)
            case "Back":
                part = self.__fetch_back(part_url, options)
            case "AppendixGroup":
                part = self.__fetch_appendix_group(part_url, options)
            case "Appendix":
                part = self.__fetch_appendix(part_url, options)
            case "Section":
                part = self.__fetch_section(part_url, options)
            case "Glossary":
                part = self.__fetch_glossary(part_url, options)
            case "RefList":
                part = self.__fetch_ref_list(part_url, options)
            case _:
                raise ValueError(f"Unsupported type for partial export: {pt}")

        has_copyright_restricted_images = [False]
        part.replace_media_links(
            self.__get_replace_media_links_callback(
                article_url, has_copyright_restricted_images, (options or {}).get("replace_copyright_restricted_images")
            ),
            cache=False,
        )
        self.__find_and_replace_link_candidates(part, front, (options or {}).get("link_replacements"))

        return (
            part,
            front,
            {
                "has_copyright_restricted_images": has_copyright_restricted_images[0],
                "has_dguv_hint": front.has_dguv_hint,
            },
        )

    def get_structure_tree(self, url: str, max_level: int | None = None) -> list[dict]:
        """Retrieve the structure tree for a JATS document from Plone."""
        options = self.__try_prefetch_descendents(url)
        data = self.__get_json(url, options)
        return self.__get_structure_tree(data, options, max_level, current_level=1, current_path="")

    def __get_structure_tree(
        self,
        data: dict,
        options: PloneGetJATSDocumentOptions | None,
        max_level: int | None,
        current_level: int,
        current_path: str,
    ) -> list[dict]:
        if max_level is not None and current_level > max_level:
            return []
        items = data.get("items", [])
        tree = []
        for item in items:
            item_data = self.__get_json(item.get("@id"), options)
            item_id = item_data.get("id", "")
            item_path = current_path + "/" + item_id if current_path else item_id
            item_type = item_data.get("@type")
            if item_type is None or item_type == "ArticleMedia":
                continue
            tree.append(
                {
                    "id": item_id,
                    "path": item_path,
                    "level": current_level,
                    "type": item_type,
                    "children": self.__get_structure_tree(item_data, options, max_level, current_level + 1, item_path),
                }
            )
        return tree

    def __try_prefetch_descendents(
        self, url: str, options: PloneGetJATSDocumentOptions | None = None
    ) -> PloneGetJATSDocumentOptions | None:
        pre_request = self.httpx_client.get(url + "/@all_descendents")
        if pre_request.status_code == 200:
            if options is None:
                options = PloneGetJATSDocumentOptions(include_edit_links=False, pre_requested_sections=None)
            options["pre_requested_sections"] = {item["@id"]: item for item in pre_request.json().get("items", [])}
        return options

    def __fetch_article(self, data: dict, options: PloneGetJATSDocumentOptions | None = None) -> Article:
        """Fetch and build an Article node with Front, Body, and Back from Plone."""
        front = body = back = None
        for item in data.get("items", []):
            pt = item.get("@type")
            item_url = item.get("@id")
            if pt == "Body":
                body = self.__fetch_body(item_url, options)
            elif pt == "Back":
                back = self.__fetch_back(item_url, options)
        front = self.__fetch_front(data)
        if not all([front, body]):
            raise ValueError("Article must contain Front and Body")
        assert front is not None and body is not None
        article = Article(front=front, body=body, back=back)
        return article

    def __fetch_front(self, data: dict, resolve_related_items: bool = True) -> Front:
        """Convert Plone front node data into a Front domain model."""
        front = Front.from_dict(data)

        # rebuild related_articles from related_articles and relatedItems
        # rebuild related_articles_translations from related_articles_translations and related_items_translations
        related_articles = {ra: "" for ra in data.get("related_articles") or []}
        related_articles_translations = {rat: ("", "") for rat in data.get("related_articles_translations") or []}
        if resolve_related_items:
            related_items, related_items_translations = self.get_related_articles(
                get_path_from_plone_object(self.base_url, data)
            )
            if related_items:
                for item in related_items:
                    item_url = get_url_from_path(self.base_url, item)
                    metadata = self.get_metadata(item_url, resolve_related_items=False)
                    if metadata.webcode:
                        related_articles[metadata.webcode] = metadata.article_id or ""
            if related_items_translations:
                for item in related_items_translations:
                    item_url = get_url_from_path(self.base_url, item)
                    metadata = self.get_metadata(item_url, resolve_related_items=False)
                    if metadata.webcode:
                        related_articles_translations[metadata.webcode] = (
                            metadata.article_id or "",
                            metadata.xml_lang or "",
                        )

        front.related_articles_map = related_articles
        front.related_articles_translations_map = related_articles_translations

        # rebuild veroeffentlichungsstatus from plone workflow state
        review_state = data.get("review_state")
        front.veroeffentlichungsstatus = self.__plone_status_to_jats_status(review_state)

        return front

    def __fetch_body(self, url: str, options: PloneGetJATSDocumentOptions | None = None) -> Body:
        """Fetch and reconstruct the Body node and its sections from Plone."""
        data = self.__get_json(url, options)
        sections = [
            self.__fetch_section(item["@id"], options)
            for item in data.get("items", [])
            if item.get("@type") == "Section"
        ]
        return Body(sections=sections)

    def __fetch_back(self, url: str, options: PloneGetJATSDocumentOptions | None = None) -> Back:
        """Fetch and reconstruct the Back node and its appendix groups from Plone."""
        data = self.__get_json(url, options)
        sections: list[AppendixGroup | RefList | Glossary] = []
        for item in data.get("items", []):
            if item.get("@type") == "AppendixGroup":
                sections.append(self.__fetch_appendix_group(item["@id"], options))
            elif item.get("@type") == "RefList":
                sections.append(self.__fetch_ref_list(item["@id"], options))
            elif item.get("@type") == "Glossary":
                sections.append(self.__fetch_glossary(item["@id"], options))

        return Back(sections=sections)

    def __fetch_appendix_group(self, url: str, options: PloneGetJATSDocumentOptions | None = None) -> AppendixGroup:
        """Fetch and reconstruct an AppendixGroup from Plone REST endpoints."""
        data = self.__get_json(url, options)
        sections: list[Appendix | RefList] = []
        for item in data.get("items", []):
            if item.get("@type") == "Appendix":
                sections.append(self.__fetch_appendix(item["@id"], options))
            elif item.get("@type") == "RefList":
                sections.append(self.__fetch_ref_list(item["@id"], options))

        return AppendixGroup(
            sec_type=data.get("sec_type"),
            label_title_raw=self.__get_label_title_raw(data, url, options),
            content_raw=data.get("content_raw"),
            section_id=data.get("section_id"),
            sections=sections,
        )

    def __fetch_appendix(self, url: str, options: PloneGetJATSDocumentOptions | None = None) -> Appendix:
        """Fetch and reconstruct an Appendix and subsections from Plone."""
        data = self.__get_json(url, options)
        sections: list[Section | RefList | Glossary] = []
        last_sections: list[RefList | Glossary] = []
        for item in data.get("items", []):
            if item.get("@type") == "Section":
                sections.append(self.__fetch_section(item["@id"], options))
            elif item.get("@type") == "RefList":
                last_sections.append(self.__fetch_ref_list(item["@id"], options))
            elif item.get("@type") == "Glossary":
                last_sections.append(self.__fetch_glossary(item["@id"], options))
        sections.extend(last_sections)

        return Appendix(
            sec_type=data.get("sec_type"),
            label_title_raw=self.__get_label_title_raw(data, url, options),
            content_raw=data.get("content_raw"),
            section_id=data.get("section_id"),
            sections=sections,
        )

    def __fetch_glossary(self, url: str, options: PloneGetJATSDocumentOptions | None = None) -> Glossary:
        """Fetch and reconstruct a Glossary from Plone REST endpoints."""
        data = self.__get_json(url, options)
        return Glossary(
            label_title_raw=self.__get_label_title_raw(data, url, options),
            section_id=data.get("section_id"),
            content_raw=data.get("content_raw"),
        )

    def __fetch_ref_list(self, url: str, options: PloneGetJATSDocumentOptions | None = None) -> RefList:
        """Fetch and reconstruct a RefList from Plone REST endpoints."""
        data = self.__get_json(url, options)
        return RefList(
            label_title_raw=self.__get_label_title_raw(data, url, options),
            section_id=data.get("section_id"),
            content_raw=data.get("content_raw"),
        )

    def __fetch_section(self, url: str, options: PloneGetJATSDocumentOptions | None = None) -> Section:
        """Fetch and reconstruct a Section and subsections from Plone REST endpoints."""
        data = self.__get_json(url, options)

        sections: list[Section | RefList | Glossary] = []
        last_sections: list[RefList | Glossary] = []
        for item in data.get("items", []):
            if item.get("@type") in ["Section"]:
                sections.append(self.__fetch_section(item["@id"], options))
            elif item.get("@type") == "RefList":
                last_sections.append(self.__fetch_ref_list(item["@id"], options))
            elif item.get("@type") == "Glossary":
                last_sections.append(self.__fetch_glossary(item["@id"], options))
        sections.extend(last_sections)  # append glossaries and ref lists at the end of the section's subsections list

        return Section(
            sec_type=data.get("sec_type"),
            label_title_raw=self.__get_label_title_raw(data, url, options),
            content_raw=data.get("content_raw"),
            section_id=data.get("section_id"),
            sections=sections,
        )

    def __get_json(self, url: str, options: PloneGetJATSDocumentOptions | None) -> dict:
        """Fetch JSON data from a Plone API endpoint."""
        if options and options.get("pre_requested_sections"):
            pre_requested_sections = options.get("pre_requested_sections")
            if pre_requested_sections:
                data = pre_requested_sections.get(url)
                if data:
                    items = data.get("items", [])
                    children = data.get("children", [])
                    data["items"] = children or items
                    return data
        response = self.httpx_client.get(url)
        response.raise_for_status()
        return response.json()

    def __get_label_title_raw(self, data: dict, url: str, options: PloneGetJATSDocumentOptions | None = None) -> str:
        """Construct the label_title_raw string for a section, including edit link if requested."""
        section_type = data.get("@type")
        if section_type in ["Section", "AppendixGroup", "Appendix", "RefList", "Glossary"]:
            label_title_raw = data.get("label_title_raw") or ""
        else:
            raise ValueError(f"Unsupported section type: {section_type}")

        if options and options.get("include_edit_links"):
            external_url = url.replace(self.base_url, self.external_url)
            edit_pi = EDIT_PI_PLONE.format(url=external_url)
            label_title_raw += edit_pi

        return label_title_raw

    def __normalize_identifier(self, value: str) -> str:
        replaced_dashes = re.sub(r"[\u2013\u2014]", "-", value)
        return re.sub(r"DGUV[-\s]", "DGUV ", replaced_dashes)

    def __is_self_match(self, normalized_article_id: str | None, normalized_match: str) -> bool:
        if not normalized_article_id:
            return False
        return normalized_match == normalized_article_id

    def __get_replace_media_links_callback(
        self,
        article_url: str,
        has_copyright_restricted_images: list[bool],
        replace_copyright_restricted_images: bool | None = False,
    ) -> Callable[[etree.Element, str, tuple[bytes, str] | None], str]:
        """Return a callback function that replaces media links for a given URL."""

        article_path = get_path_from_url(self.base_url, article_url)
        ARTICLEMEDIA = "/articlemedia/"

        def replace_media_link(element: etree.Element, url: str, _: tuple[bytes, str] | None = None) -> str:
            if element.get("content-type") == "copyright-restricted":
                has_copyright_restricted_images[0] = True
                if replace_copyright_restricted_images:
                    return f"{self.ieh_base_url}/media/copyright-restricted"
            if url.startswith(self.base_url):
                if ARTICLEMEDIA not in url:
                    return url
                url = url.split("/articlemedia/", 1)[-1]
                if not url.startswith("/"):
                    url = f"/{url}"
            if url.startswith("/"):
                filename = url[1:]
                normalized_path, normalized_filename, signature = sign_media(article_path, filename)
                query = urlencode({"path": normalized_path, "filename": normalized_filename, "signature": signature})
                return f"{self.ieh_base_url}/media/?{query}"
            return url

        return replace_media_link

    def __find_and_replace_links_in_section(
        self,
        article_id: str | None,
        language: str,
        section: GenericSection,
        link_replacements: dict[str, str] | None = None,
    ):
        """Wrap mentions of other DGUV articles in the section content with <ext-link> tags.

        Matches are only replaced if:
            - The match does not reference the article itself.
            - The match is allowed as a direct child of the owning element per the JATS schema.
            - The match has an href in ``link_replacements`` or corresponds to an existing article in Plone.
        """
        for subsection in section.sections:
            self.__find_and_replace_links_in_section(article_id, language, subsection, link_replacements)

        if not section.content_raw:
            return

        namespace_declarations = ""
        if "mml:" in section.content_raw and "xmlns:mml" not in section.content_raw:
            namespace_declarations += f' xmlns:mml="{_MML_NS}"'
        if "xlink:" in section.content_raw and "xmlns:xlink" not in section.content_raw:
            namespace_declarations += f' xmlns:xlink="{_XLINK_NS}"'

        try:
            parser = create_xml_parser()
            root = etree.fromstring(
                f"<root{namespace_declarations}>{section.content_raw}</root>",
                parser=parser,
            )
        except etree.XMLSyntaxError as exc:
            logger.warning(f"Could not parse section content for link candidates: {exc}")
            return
        if root is None:
            return

        if article_id is not None:
            article_id = self.__normalize_identifier(article_id)

        # Collect the fixes first, applying them changes the tree.
        # Each fix: (owner element, child whose tail holds the text or None for element.text, list of (match, href)).
        replacements: list[tuple[etree._Element, etree._Element | None, list[tuple[re.Match[str], str]]]] = []
        for element in root.iter(tag=etree.Element):
            text_sources = [(None, element.text)] + [(child, child.tail) for child in element]
            for ref_child, text in text_sources:
                if not text:
                    continue
                matches = []
                for match in LINK_PATTERN.finditer(text):
                    normalized_match = self.__normalize_identifier(match.group(0))
                    if self.__is_self_match(article_id, normalized_match):
                        continue
                    href = (link_replacements or {}).get(match.group(0))
                    if href is None:
                        href = self.__get_href_from_article_id(normalized_match, language)
                    if href is None:
                        continue
                    matches.append((match, href))
                if not matches:
                    continue
                tag = etree.QName(element).localname if isinstance(element.tag, str) else ""
                if not SchemaValidator.allows_direct_child(tag, "ext-link"):
                    continue
                replacements.append((element, ref_child, matches))

        if not replacements:
            return

        for element, ref_child, matches in replacements:
            # The matched text lives either in the element's own text or in the tail of ref_child.
            if ref_child is None:
                text = element.text or ""
                insert_index = 0
            else:
                text = ref_child.tail or ""
                insert_index = element.index(ref_child) + 1
            # Work in reverse so the offsets of the earlier matches stay valid after each cut.
            for match, href in reversed(matches):
                ext_link = etree.Element("ext-link", nsmap={"xlink": _XLINK_NS})
                ext_link.set(_XLINK_HREF, href)
                ext_link.set(_XLINK_TITLE, match.group(0))
                ext_link.set(_XLINK_SHOW, "new")
                ext_link.text = match.group(0)
                ext_link.tail = text[match.end() :]
                text = text[: match.start()]
                element.insert(insert_index, ext_link)
            if ref_child is None:
                element.text = text
            else:
                ref_child.tail = text

        section.content_raw = (root.text or "") + "".join(
            etree.tostring(child, encoding="unicode", with_tail=True) for child in root
        )

    def __find_and_replace_link_candidates(
        self,
        part: Article | Body | Back | GenericSection,
        front: Front,
        link_replacements: dict[str, str] | None = None,
    ):
        article_id = front.article_id
        language = front.xml_lang
        if isinstance(part, Article):
            for section in part.body.sections:
                self.__find_and_replace_links_in_section(article_id, language, section, link_replacements)
            if part.back is not None:
                for section in part.back.sections:
                    self.__find_and_replace_links_in_section(article_id, language, section, link_replacements)
        elif isinstance(part, Body):
            for section in part.sections:
                self.__find_and_replace_links_in_section(article_id, language, section, link_replacements)
        elif isinstance(part, Back):
            for section in part.sections:
                self.__find_and_replace_links_in_section(article_id, language, section, link_replacements)
        else:
            for section in part.sections:
                self.__find_and_replace_links_in_section(article_id, language, section, link_replacements)

    def get_metadata(self, url: str, resolve_related_items: bool = True) -> Front:
        article = self.__get_json(url, None)
        front = self.__fetch_front(article, resolve_related_items=resolve_related_items)
        return front

    def get_state(self, url: str) -> str | None:
        review_state = self.__get_json(url, None).get("review_state")
        if review_state is None:
            return None
        return REVIEW_STATE_MAPPING.get(review_state)

    def get_related_articles(self, path: str) -> tuple[list[str], list[str]]:
        path_set_related: set[str] = set()
        path_set_translations: set[str] = set()

        url = get_url_from_path(self.base_url, "@relations")
        response = self.httpx_client.get(url, params={"source": "/" + path.lstrip("/")})
        response.raise_for_status()
        data = response.json()
        for item in data.get("relations", {}).get("relatedItems", {}).get("items", []):
            path_set_related.add(get_path_from_plone_object(self.base_url, item["target"]))
        for item in data.get("relations", {}).get("related_items_translations", {}).get("items", []):
            path_set_translations.add(get_path_from_plone_object(self.base_url, item["target"]))

        url = get_url_from_path(self.base_url, "@relations")
        response = self.httpx_client.get(url, params={"target": "/" + path.lstrip("/")})
        response.raise_for_status()
        data = response.json()
        for item in data.get("relations", {}).get("relatedItems", {}).get("items", []):
            path_set_related.add(get_path_from_plone_object(self.base_url, item["source"]))
        for item in data.get("relations", {}).get("related_items_translations", {}).get("items", []):
            path_set_translations.add(get_path_from_plone_object(self.base_url, item["source"]))

        return list(path_set_related), list(path_set_translations)

    def get_path_from_webcode(self, webcode: str) -> str:
        url = f"{self.base_url}/@querystring-search"
        query = [
            {"i": "portal_type", "o": "plone.app.querystring.operation.selection.any", "v": ["Article"]},
            {"i": "webcode", "o": "plone.app.querystring.operation.string.is", "v": webcode},
        ]
        search_response = self.httpx_client.post(url, json={"query": query})
        search_response.raise_for_status()
        search_results = search_response.json().get("items", [])
        if not search_results:
            raise PathNotFoundExpection(webcode)
        if len(search_results) > 1:
            raise DuplicateException(webcode)

        result = search_results[0]
        path = get_path_from_plone_object(self.base_url, result)
        return path

    def __get_href_from_article_id(self, article_id: str, language: str) -> str | None:
        """Look up the URL of the article whose article_id matches, or None if not found."""
        url = f"{self.base_url}/@querystring-search"
        query = [
            {"i": "portal_type", "o": "plone.app.querystring.operation.selection.any", "v": ["Article"]},
            {"i": "article_id", "o": "plone.app.querystring.operation.string.is", "v": article_id},
        ]
        try:
            search_response = self.httpx_client.post(url, json={"query": query, "fullobjects": True})
            search_response.raise_for_status()
        except httpx.HTTPError as exc:
            logger.warning(f"Could not look up article_id '{article_id}': {exc}")
            return None
        search_results = search_response.json().get("items", [])

        if not search_results:
            return None
        if len(search_results) == 1:
            return search_results[0].get("@id")

        matching_language = next((item.get("@id") for item in search_results if item.get("xml_lang") == language), None)
        if matching_language:
            return matching_language
        german_match = next((item.get("@id") for item in search_results if item.get("xml_lang") == "de"), None)
        if german_match:
            return german_match

        return search_results[0].get("@id")
