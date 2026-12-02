"""JATS Appendix model.

Defines a JATS <app> (Appendix) element and its parser/converter logic.
"""

from __future__ import annotations

from lxml import etree

from jats_classes.common import element_attribute

from ..JATSClassInterface import JATSClassInterface
from .GenericSection import GenericSection
from .Glossary import Glossary
from .RefList import RefList
from .Section import Section


class Appendix(GenericSection, JATSClassInterface):
    """Represents a JATS <app> (Appendix) element containing nested Sections."""

    _sections: list[Section | RefList | Glossary]

    def __init__(
        self,
        sec_type: str | None,
        label_title_raw: str,
        content_raw: str | None,
        section_id: str | None,
        sections: list[Section | RefList | Glossary],
    ):
        """Initialize Appendix with metadata and nested sections."""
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
        return "app"

    @property
    def _sec_type_attr_name(self) -> str:
        return "content-type"

    @classmethod
    def from_xml_element(cls, app: etree._Element) -> Appendix:
        """Construct an Appendix from an lxml element representing a JATS <app> tag.

        Args:
            app: lxml _Element node representing the <app> tag.

        Returns:
            An Appendix instance.
        """
        app_type = app.attrib.get("content-type")
        section_id = element_attribute(app, ".", "id")
        label_title_raw = cls._get_raw_label_title(app)
        content_raw = cls._get_raw_content(app)

        sections: list[Section | RefList | Glossary] = []
        for child in app:
            if child.tag == "sec":
                sections.append(Section.from_xml_element(child))
            if child.tag == "ref-list":
                sections.append(RefList.from_xml_element(child))
            elif child.tag == "glossary":
                sections.append(Glossary.from_xml_element(child))

        return cls(
            sec_type=app_type,
            label_title_raw=label_title_raw,
            content_raw=content_raw,
            section_id=section_id,
            sections=sections,
        )

    def extract_keywords(self) -> list[str]:
        keywords = super().extract_keywords()
        for section in self._sections:
            section_keywords = section.extract_keywords()
            keywords.extend(k for k in section_keywords if k not in keywords)
        return keywords
