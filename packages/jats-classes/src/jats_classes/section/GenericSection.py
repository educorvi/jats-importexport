"""Generic JATS section base class.

Defines properties and helper methods for extraction and representation shared by
Section and Appendix nodes.
"""

from __future__ import annotations

import abc
import logging
from collections.abc import Callable
from typing import cast, override

from lxml import etree
from shared.XMLParser import create_xml_parser

from jats_classes.common import clean_string, clean_string_and_repair, try_repair_mojibake, try_repair_mojibake_element
from jats_classes.JATSClassInterface import JATSClassInterface

logger = logging.getLogger(__name__)

XLINK_NAMESPACE = "http://www.w3.org/1999/xlink"
MML_NAMESPACE = "http://www.w3.org/1998/Math/MathML"
XLINK_HREF_ATTRIBUTE = f"{{{XLINK_NAMESPACE}}}href"
XLINK_HREF_LITERAL = "xlink:href"
ASSET_ELEMENT_TAGS = frozenset({"graphic", "inline-graphic", "media"})


class GenericSection(JATSClassInterface, metaclass=abc.ABCMeta):
    """Base class for JATS Section, Appendix and AppendixGroup components.

    Holds common fields such as label, title, section type, and raw markup content,
    and provides utility methods to extract these elements from raw XML elements.
    """

    sec_type: str | None
    label_title_raw: str
    content_raw: str | None
    section_id: str | None

    @property
    def title(self) -> str | None:
        """Recursively resolve textual title content from the raw label+title XML.

        Iterates through <named-content> and <styled-content> tags and ignores all other tags.
        """
        try:
            element = etree.fromstring(f"<root>{self.label_title_raw}</root>")
            title = element.find("title")
            if title is None:
                return None
        except etree.XMLSyntaxError:
            return None

        def collect_text(element: etree._Element) -> str:
            parts = []
            if element.text:
                parts.append(element.text)
            for child in element:
                if child.tag in ["named-content", "styled-content"]:
                    parts.append(collect_text(child))
                if child.tail:
                    parts.append(child.tail)
            return "".join(parts)

        return clean_string(collect_text(title)) or None

    @property
    def label(self) -> str | None:
        """Get the textual label content from the raw label+title XML."""
        try:
            element = etree.fromstring(f"<root>{self.label_title_raw}</root>")
            label = element.find("label")
            if label is None:
                return None
        except etree.XMLSyntaxError:
            return None

        return clean_string(label.text) if label.text else None

    def __init__(
        self,
        sec_type: str | None,
        label_title_raw: str,
        content_raw: str | None,
        section_id: str | None,
    ):
        """Initialize the GenericSection base properties."""
        self.sec_type = sec_type
        self.label_title_raw = label_title_raw
        self.content_raw = content_raw
        self.section_id = section_id

    @property
    @abc.abstractmethod
    def sections(self) -> list[GenericSection]:
        """Return the list of nested sections."""
        raise NotImplementedError

    @property
    @abc.abstractmethod
    def _tag_name(self) -> str:
        """Return the XML tag name for this section type."""
        raise NotImplementedError

    @property
    @abc.abstractmethod
    def _sec_type_attr_name(self) -> str:
        """Return the name of the XML attribute that specifies the section type."""
        raise NotImplementedError

    @override
    def to_xml(self) -> str:
        """Serialize the GenericSection back to XML."""
        sec_type = f' {self._sec_type_attr_name}="{self.sec_type}"' if self.sec_type else ""
        sec_id = f' id="{self.section_id}"' if self.section_id else ""
        sub_content = "\n".join(section.to_xml() for section in self.sections)
        if sub_content:
            sub_content = f"{sub_content}\n"
        content = self.content_raw or ""
        if content:
            content = f"{content}\n"
        return (
            f"<{self._tag_name}{sec_type}{sec_id}>\n{self.label_title_raw}\n{content}{sub_content}</{self._tag_name}>"
        )

    @classmethod
    def _get_raw_label_title(cls, section: etree._Element) -> str:
        """Extract raw label and title xml."""
        label_element = try_repair_mojibake_element(section.find("label"))
        label_string = etree.tostring(label_element, encoding="unicode") if label_element is not None else ""
        title_element = try_repair_mojibake_element(section.find("title"))
        title_string = etree.tostring(title_element, encoding="unicode") if title_element is not None else ""
        return label_string + title_string

    @classmethod
    def _get_raw_content(
        cls, section: etree._Element, not_break_tags: list[str] = [], keep_comments_and_pis: bool = True
    ) -> str | None:
        """Extract inner raw XML content, ignoring label, title, and nested sections."""
        result = ""
        nodes = section.xpath("./node()")
        if not isinstance(nodes, list):
            return None

        for node in nodes:
            if isinstance(node, str):
                result += try_repair_mojibake(node)
                continue

            if not keep_comments_and_pis and isinstance(node, (etree._Comment, etree._ProcessingInstruction)):
                continue

            if not isinstance(node, etree._Element):
                continue

            if node.tag in ["label", "title"]:
                if node.tail:
                    result += try_repair_mojibake(node.tail)
                continue

            break_tags = ["sec", "app", "glossary", "ref-list"]
            if node.tag in break_tags and node.tag not in not_break_tags:
                break

            repaired = try_repair_mojibake_element(node)
            if repaired is None:
                continue
            result += etree.tostring(repaired, encoding="unicode")

        if result.strip() == "":
            return None
        return result

    @classmethod
    def get_raw_content(cls, element: etree._Element, keep_comments_and_pis: bool = True) -> str | None:
        """Public method to get the raw content of a section like element."""
        return cls._get_raw_content(element, keep_comments_and_pis=keep_comments_and_pis)

    def extract_keywords(self) -> list[str]:
        keywords: list[str] = []
        try:
            root = etree.fromstring(f"<root>{self.label_title_raw}{self.content_raw or ''}</root>")
            for element in cast(list[etree._Element], root.xpath('.//named-content[@specific-use="keyword"]')):
                keyword = clean_string_and_repair(element.text)
                if keyword and keyword != "" and keyword not in keywords:
                    keywords.append(keyword)
        except etree.XMLSyntaxError:
            pass

        return keywords

    @override
    def replace_media_links(
        self,
        media_link_conversion: Callable[[etree.Element, str, tuple[bytes, str] | None], str],
        media_downloader: Callable[[str], tuple[bytes, str]] | None = None,
        cache=True,
    ) -> dict[str, tuple[str, tuple[bytes, str] | None]] | None:
        if cache:
            replaced_links = {}
        else:
            replaced_links = None
        self._replace_media_links(replaced_links, media_link_conversion, media_downloader)
        return replaced_links

    def _replace_media_links(
        self,
        replaced_links: dict[str, tuple[str, tuple[bytes, str] | None]] | None,
        media_link_conversion: Callable[[etree.Element, str, tuple[bytes, str] | None], str],
        media_downloader: Callable[[str], tuple[bytes, str]] | None = None,
    ) -> None:
        self._replace_media_links_in_content(replaced_links, media_link_conversion, media_downloader)
        self._replace_media_links_in_label_title_raw(replaced_links, media_link_conversion, media_downloader)
        for section in self.sections:
            section._replace_media_links(replaced_links, media_link_conversion, media_downloader)

    def _replace_media_links_in_label_title_raw(
        self,
        replaced_links: dict[str, tuple[str, tuple[bytes, str] | None]] | None,
        media_link_conversion: Callable[[etree.Element, str, tuple[bytes, str] | None], str],
        media_downloader: Callable[[str], tuple[bytes, str]] | None = None,
    ) -> None:
        updated_label_title_raw = self._replace_media_links_in_raw_xml(
            self.label_title_raw, replaced_links, media_link_conversion, media_downloader, "label/title"
        )
        if updated_label_title_raw is not None:
            self.label_title_raw = updated_label_title_raw

    def _replace_media_links_in_content(
        self,
        replaced_links: dict[str, tuple[str, tuple[bytes, str] | None]] | None,
        media_link_conversion: Callable[[etree.Element, str, tuple[bytes, str] | None], str],
        media_downloader: Callable[[str], tuple[bytes, str]] | None = None,
    ) -> None:
        if not self.content_raw:
            return

        updated_content = self._replace_media_links_in_raw_xml(
            self.content_raw, replaced_links, media_link_conversion, media_downloader, "content"
        )
        if updated_content is not None:
            self.content_raw = updated_content

    def _replace_media_links_in_raw_xml(
        self,
        raw_xml: str,
        replaced_links: dict[str, tuple[str, tuple[bytes, str] | None]] | None,
        media_link_conversion: Callable[[etree.Element, str, tuple[bytes, str] | None], str],
        media_downloader: Callable[[str], tuple[bytes, str]] | None,
        location: str,
    ) -> str | None:
        """Replace media links in a raw XML fragment using the provided conversion function.
        If a media_downloader is provided, it will be used to download the media content for the given links.

        Only elements of ``ASSET_ELEMENT_TAGS`` are considered, so hrefs of link elements
        (``ext-link``, ``uri``, ``related-article``, ...) are not mistaken for assets.
        """
        namespace_declarations = ""
        if "mml:" in raw_xml and "xmlns:mml" not in raw_xml:
            namespace_declarations += f' xmlns:mml="{MML_NAMESPACE}"'
        if "xlink:" in raw_xml and "xmlns:xlink" not in raw_xml:
            namespace_declarations += f' xmlns:xlink="{XLINK_NAMESPACE}"'

        try:
            root = etree.fromstring(
                f"<root{namespace_declarations}>{raw_xml}</root>",
                parser=create_xml_parser(),
            )
        except etree.XMLSyntaxError as e:
            logger.warning(f"Could not parse {location} XML to replace media links: {e}")
            return None
        if root is None:
            return None

        for element in root.iter(tag=etree.Element):
            tag = etree.QName(element).localname.lower() if isinstance(element.tag, str) else ""
            if tag not in ASSET_ELEMENT_TAGS:
                continue
            for attr in [XLINK_HREF_ATTRIBUTE, XLINK_HREF_LITERAL]:
                href_value = element.get(attr)
                if not href_value or not isinstance(href_value, str) or href_value.startswith("#"):
                    continue

                if replaced_links is not None and href_value in replaced_links:
                    new_href, _ = replaced_links[href_value]
                else:
                    if media_downloader:
                        try:
                            media_content = media_downloader(href_value)
                        except Exception as e:
                            logger.warning(f"Failed to download media from {href_value}: {e}")
                            media_content = None
                    else:
                        media_content = None
                    new_href = media_link_conversion(element, href_value, media_content)
                    if replaced_links is not None:
                        replaced_links[href_value] = (new_href, media_content)

                element.set(attr, new_href)

        return (root.text or "") + "".join(
            [etree.tostring(child, encoding="unicode", with_tail=True, pretty_print=True) for child in root]
        )
