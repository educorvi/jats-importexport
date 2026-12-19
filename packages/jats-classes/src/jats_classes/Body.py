"""JATS Body model.

Represents the article body containing nested Section structures.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from typing import override

from lxml import etree

from .JATSClassInterface import JATSClassInterface
from .section import Section
from .section.GenericSection import GenericSection

logger = logging.getLogger(__name__)


_DUMMY_TITLE = (
    """<title xmlns:mml="http://www.w3.org/1998/Math/MathML" xmlns:xlink="http://www.w3.org/1999/xlink"></title>"""
)


class Body(JATSClassInterface):
    """Represents a JATS <body> element containing nested Section structures."""

    sections: list[Section]

    def __init__(self, sections: list[Section]):
        """Initialize the Body model with a list of child sections."""
        self.sections = sections

    @classmethod
    def from_xml_element(cls, body: etree._Element) -> Body:
        """Construct a Body instance from an lxml <body> element.

        Args:
            body: lxml _Element node representing the <body> tag.

        Returns:
            A Body instance.
        """
        sections = [Section.from_xml_element(sec_elem) for sec_elem in body.findall("sec")]

        # move body content to a section
        body_content_raw = GenericSection.get_raw_content(body, keep_comments_and_pis=False)
        if body_content_raw:
            logger.warning(
                "Body element contains raw content outside of <sec> elements. Content will be moved to a new section."
            )
            body_as_section = Section(
                sec_type=None, label_title_raw=_DUMMY_TITLE, content_raw=body_content_raw, section_id=None, sections=[]
            )
            sections.insert(0, body_as_section)

        return cls(sections=sections)

    @override
    def to_xml(self) -> str:
        """Serialize the Body instance back to XML."""
        content = "\n".join(sec.to_xml() for sec in self.sections)
        if content:
            content = f"{content}\n"
        return f"<body>\n{content}</body>"

    def extract_keywords(self) -> list[str]:
        keywords = []
        for section in self.sections:
            section_keywords = section.extract_keywords()
            keywords.extend(k for k in section_keywords if k not in keywords)
        return keywords

    @override
    def replace_media_links(
        self,
        media_link_conversion: Callable[[etree.Element, str, tuple[bytes, str] | None], str],
        media_downloader: Callable[[str], tuple[bytes, str]] | None = None,
        cache: bool = True,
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
        for section in self.sections:
            section._replace_media_links(replaced_links, media_link_conversion, media_downloader)
