"""JATS Section model.

Defines a basic JATS <sec> (Section) element and its parser/converter logic.
"""

from __future__ import annotations

from lxml import etree

from ..common import element_attribute
from ..JATSClassInterface import JATSClassInterface
from .GenericSection import GenericSection
from .Glossary import Glossary
from .RefList import RefList

_DUMMY_TITLE = (
    """<title xmlns:mml="http://www.w3.org/1998/Math/MathML" xmlns:xlink="http://www.w3.org/1999/xlink"></title>"""
)


class Section(GenericSection, JATSClassInterface):
    """Represents a basic JATS <sec> element which can recursively nest subsections."""

    _sections: list[Section | Glossary | RefList]

    def __init__(
        self,
        sec_type: str | None,
        label_title_raw: str,
        content_raw: str | None,
        section_id: str | None,
        sections: list[Section | Glossary | RefList],
    ):
        """Initialize Section with type, title, label, contents, and nested sections."""
        super().__init__(
            sec_type=sec_type,
            label_title_raw=label_title_raw,
            content_raw=content_raw,
            section_id=section_id,
        )
        self._sections = sections

    @property
    def sections(self) -> list[GenericSection]:
        return list(self._sections)

    @property
    def _tag_name(self) -> str:
        return "sec"

    @property
    def _sec_type_attr_name(self) -> str:
        return "sec-type"

    @classmethod
    def from_xml_element(cls, section: etree._Element) -> Section:
        """Construct a Section from an lxml element representing a JATS <sec> tag.

        Args:
            section: lxml _Element node representing the <sec> tag.

        Returns:
            A Section instance.
        """
        sec_type = element_attribute(section, ".", "sec-type")
        section_id = element_attribute(section, ".", "id")
        label_title_raw = cls._get_raw_label_title(section)
        content_raw = cls._get_raw_content(section)

        sections: list[Section | Glossary | RefList] = []
        for child in section:
            if child.tag == "sec":
                sections.append(cls.from_xml_element(child))
            elif child.tag == "ref-list":
                sections.append(RefList.from_xml_element(child))
            elif child.tag == "glossary":
                sections.append(Glossary.from_xml_element(child))

        return cls(
            sec_type=sec_type,
            label_title_raw=label_title_raw,
            content_raw=content_raw,
            sections=sections,
            section_id=section_id,
        )

    def extract_keywords(self) -> list[str]:
        keywords = super().extract_keywords()
        for section in self._sections:
            section_keywords = section.extract_keywords()
            keywords.extend(k for k in section_keywords if k not in keywords)
        return keywords
