"""JATS Front model.

Represents article front-matter metadata, publisher, author, and journal info.
"""

from __future__ import annotations

import datetime
import logging
from collections.abc import Callable
from dataclasses import dataclass, fields
from typing import Any, override

from lxml import etree

from .common import (
    element_attribute,
    element_date,
    element_dict,
    element_itertext,
    element_itertext_list,
    element_text,
    element_text_list,
)
from .JATSClassInterface import JATSClassInterface

logger = logging.getLogger(__name__)

_XLINK_NS = "http://www.w3.org/1999/xlink"
_XLINK_HREF = f"{{{_XLINK_NS}}}href"
_XML_LANG = "{http://www.w3.org/XML/1998/namespace}lang"


def _create_tag(
    tag: str,
    text: str | None = None,
    nsmap: dict[str, str] = {},
    attributes: dict[str, str] = {},
    children: list[etree._Element | None] = [],
) -> etree._Element:
    elem = etree.Element(tag, nsmap=nsmap, attrib=attributes)
    elem.text = text
    for child in children:
        if child is not None:
            elem.append(child)
    return elem


@dataclass
class Front(JATSClassInterface):
    """Represents a JATS <front> element containing article metadata."""

    # XML language attribute (xml:lang)
    xml_lang: str

    # -- Journal Metadata (JATS: journal-meta) --
    # JATS: journal-id
    journal_id: str | None
    # JATS: journal-title-group/journal-title
    journal_title: str | None
    # JATS: journal-title-group/journal-subtitle
    journal_subtitle: str | None
    # JATS: issn
    issn: str | None
    # JATS: publisher/publisher-name
    publisher_name: str | None
    # JATS: publisher/publisher-loc/institution
    publisher_institution: str | None
    # JATS: publisher/publisher-loc/addr-line
    publisher_addr_line: str | None
    # JATS: publisher/publisher-loc/postal-code
    publisher_postal_code: str | None
    # JATS: publisher/publisher-loc/city
    publisher_city: str | None
    # JATS: publisher/publisher-loc/phone
    publisher_phone: str | None
    # JATS: publisher/publisher-loc/email
    publisher_email: str | None
    # JATS: publisher/publisher-loc/uri
    publisher_uri: str | None

    # -- Article Metadata (JATS: article-meta) --

    # --- General Article Metadata ---
    # JATS: article-id@pub-id-type="publisher-id"
    article_id: str | None
    # JATS: title-group/article-title
    title: str | None
    # JATS: title-group/subtitle
    article_subtitle: list[str]
    # JATS: contrib-group/contrib[@contrib-type='Autor']/name/surname # TODO
    author_surname: str | None
    # JATS: contrib-group/contrib[@contrib-type='Co-Autor']/name/surname # TODO
    co_author_surname: str | None
    # JATS: contrib-group/contrib[@contrib-type='Co-Autor']/aff # TODO
    co_author_aff: str | None
    # JATS: self-uri[@href]
    self_uri: str | None
    # JATS: article-categories
    # Raw xml snippet
    article_categories: str | None

    # mapping from related article translation hrefs to their titles and languages
    related_articles_translations_map: dict[str, tuple[str, str]] | None
    # mapping from related article hrefs to their titles and languages
    related_articles_map: dict[str, str] | None

    # JATS: related-article[@href, @related-article-type='translation']
    @property
    def related_articles_translations(self) -> list[str] | None:
        return list(self.related_articles_translations_map.keys()) if self.related_articles_translations_map else None

    # JATS: related-article[@href]
    @property
    def related_articles(self) -> list[str] | None:
        return list(self.related_articles_map.keys()) if self.related_articles_map else None

    # --- Publication Dates ---
    # JATS: pub-date@date-type="Ausgabedatum"
    pub_date_ausgabedatum: datetime.date | None
    # JATS: pub-date@date-type="AktualisierteFassung"
    pub_date_aktualisierte_fassung: datetime.date | None
    # JATS: history/date@date-type="initial-publication"/year
    history_initial_publication: str | None
    # JATS: history/date@date-type="correction"/year
    history_correction: str | None
    # JATS: history/date@date-type="latest-version"/year
    history_latest_version: str | None

    # --- Copyright ---
    # JATS: permissions/copyright-statement
    copyright_statement: str | None
    # JATS: permissions/copyright-holder
    copyright_holder: str | None

    # --- Abstracts & Keywords ---
    # JATS: abstract@abstract-type="short"/title
    abstract_short_title: str | None
    # JATS: abstract@abstract-type="short"/p
    abstract_short: str | None
    # JATS: abstract@abstract-type="summary"/title
    abstract_summary_title: str | None
    # JATS: abstract@abstract-type="summary"/p
    abstract_summary: str | None
    # JATS: kwd-group@kwd-group-type="author-generated"/kwd
    subjects: list[str] | None  # formerly keywords: list[str] | None

    # --- DGUV Metadata ---
    # JATS: custom-meta-group/custom-meta/meta-name - /meta-value
    # JATS: meta-name > "Beschreibender Typ"
    beschreibender_typ: str | None
    # JATS: meta-name > "Bisherige Bestellnummer"
    bisherige_bestellnummer: str | None
    # JATS: meta-name > "Webcode"
    webcode: str | None
    # JATS: meta-name > "Organisationseinheit"
    organisationseinheit: str | None
    # JATS: meta-name > "Fachbereich"
    fachbereich: str | None
    # JATS: meta-name > "Sachgebiet"
    sachgebiet: str | None
    # JATS: meta-name > "Status"
    veroeffentlichungsstatus: str | None
    # JATS: meta-name > "Bildnachweis"
    bildnachweis: str | None
    # JATS: meta-name > "Überschriften mit Nummerierung"
    ueberschriften_mit_nummerierung: bool | None

    # DGUV Hint
    # JATS: meta-name > "dguv-hint-level"
    dguv_hint_level: str | None
    # JATS: meta-name > "dguv-hint-type"
    dguv_hint_type: str | None
    # JATS: meta-name > "dguv-hint-title"
    dguv_hint_title: str | None
    # JATS: meta-name > "dguv-hint-text"
    dguv_hint_text: str | None

    @classmethod
    def from_xml_element(cls, element: etree._Element, xml_lang: str = "de") -> Front:
        """Construct a Front instance from an lxml element representing a JATS <front>.

        Args:
            element: lxml _Element node representing the <front> tag.
            xml_lang: The XML language attribute (xml:lang) of the <article> element.

        Returns:
            A Front instance.
        """

        journal_meta = element.find("journal-meta")
        if journal_meta is None:
            raise ValueError("Front element must contain 'journal-meta' element")
        article_meta = element.find("article-meta")
        if article_meta is None:
            raise ValueError("Front element must contain 'article-meta' element")

        # Journal Metadata
        journal_id = element_text(journal_meta, "journal-id")
        journal_title = element_text(journal_meta, "journal-title-group/journal-title")
        journal_subtitle = element_text(journal_meta, "journal-title-group/journal-subtitle")
        issn = element_text(journal_meta, "issn")
        publisher_name = element_text(journal_meta, "publisher/publisher-name")

        _publisher_loc = journal_meta.find("publisher/publisher-loc")
        publisher_institution = element_text(_publisher_loc, "institution")
        publisher_addr_line = element_text(_publisher_loc, "addr-line")
        publisher_postal_code = element_text(_publisher_loc, "postal-code")
        publisher_city = element_text(_publisher_loc, "city")
        publisher_phone = element_text(_publisher_loc, "phone")
        publisher_email = element_text(_publisher_loc, "email")
        publisher_uri = element_text(_publisher_loc, "uri")

        # Article Metadata
        article_id = element_text(article_meta, "article-id[@pub-id-type='publisher-id']")
        title = element_itertext(article_meta, "title-group/article-title")
        article_subtitle = element_itertext_list(article_meta, "title-group/subtitle")
        author_surname = element_text(article_meta, "contrib-group/contrib[@contrib-type='Autor']/name/surname")
        co_author_surname = element_text(article_meta, "contrib-group/contrib[@contrib-type='Co-Autor']/name/surname")
        co_author_aff = element_text(article_meta, "contrib-group/contrib[@contrib-type='Co-Autor']/aff")
        self_uri = element_attribute(article_meta, "self-uri", _XLINK_HREF)
        _article_categories = article_meta.find("article-categories")
        article_categories = (
            etree.tostring(_article_categories, encoding="unicode", with_tail=False)
            if _article_categories is not None
            else None
        )
        _related_articles = article_meta.findall("related-article")
        related_articles_map = {}
        related_articles_translations_map = {}
        for ra in _related_articles:
            _href = element_attribute(ra, ".", _XLINK_HREF)
            _title = element_text(ra, "title")
            _lang = element_attribute(ra, ".", _XML_LANG)
            related_article_type = element_attribute(ra, ".", "related-article-type")
            if _href is not None:
                if related_article_type == "translated-article":
                    related_articles_translations_map[_href] = (_title or "", _lang or "")
                else:
                    related_articles_map[_href] = _title or ""

        # Publication Dates: prefer an explicit Ausgabedatum, otherwise use a pub-date without date-type
        pub_dates = article_meta.findall("pub-date") if article_meta is not None else []
        ausgabedatum_candidates = [p for p in pub_dates if p.get("date-type") == "Ausgabedatum"] + [
            p for p in pub_dates if p.get("date-type") is None
        ]
        pub_date_ausgabedatum = next(
            (date for date in (element_date(p, ".") for p in ausgabedatum_candidates) if date is not None), None
        )
        pub_date_aktualisierte_fassung = element_date(article_meta, "pub-date[@date-type='AktualisierteFassung']")
        history_initial_publication = element_text(article_meta, "history/date[@date-type='initial-publication']/year")
        history_correction = element_text(article_meta, "history/date[@date-type='correction']/year")
        history_latest_version = element_text(article_meta, "history/date[@date-type='latest-version']/year")

        # Copyright
        copyright_statement = element_text(article_meta, "permissions/copyright-statement")
        copyright_holder = element_text(article_meta, "permissions/copyright-holder")

        # Abstracts & Keywords
        abstract_short_title = element_text(article_meta, "abstract[@abstract-type='short']/title")
        abstract_short = element_itertext(article_meta, "abstract[@abstract-type='short']/p")
        abstract_summary_title = element_text(article_meta, "abstract[@abstract-type='summary']/title")
        abstract_summary = element_itertext(article_meta, "abstract[@abstract-type='summary']/p")
        subjects = element_text_list(article_meta, "kwd-group[@kwd-group-type='author-generated']/kwd")

        # DGUV Metadata
        _custom_meta_dict = element_dict(article_meta, "custom-meta-group/custom-meta", "meta-name", "meta-value")
        beschreibender_typ = _custom_meta_dict.get("Beschreibender Typ")
        bisherige_bestellnummer = _custom_meta_dict.get("Bisherige Bestellnummer")
        webcode = _custom_meta_dict.get("Webcode")
        organisationseinheit = _custom_meta_dict.get("Organisationseinheit")
        fachbereich = _custom_meta_dict.get("Fachbereich")
        sachgebiet = _custom_meta_dict.get("Sachgebiet")
        veroeffentlichungsstatus = _custom_meta_dict.get("Status")
        bildnachweis = _custom_meta_dict.get("Bildnachweis")
        _ueberschriften_mit_nummerierung_str = _custom_meta_dict.get("Überschriften mit Nummerierung")
        ueberschriften_mit_nummerierung = (
            _ueberschriften_mit_nummerierung_str is not None and _ueberschriften_mit_nummerierung_str.lower() == "ja"
        )
        dguv_hint_level = _custom_meta_dict.get("dguv-hint-level")
        dguv_hint_type = _custom_meta_dict.get("dguv-hint-type")
        dguv_hint_title = _custom_meta_dict.get("dguv-hint-title")
        dguv_hint_text = _custom_meta_dict.get("dguv-hint-text")

        return cls(
            xml_lang=xml_lang,
            journal_id=journal_id,
            journal_title=journal_title,
            journal_subtitle=journal_subtitle,
            issn=issn,
            publisher_name=publisher_name,
            publisher_institution=publisher_institution,
            publisher_addr_line=publisher_addr_line,
            publisher_postal_code=publisher_postal_code,
            publisher_city=publisher_city,
            publisher_phone=publisher_phone,
            publisher_email=publisher_email,
            publisher_uri=publisher_uri,
            article_id=article_id,
            title=title,
            article_subtitle=article_subtitle,
            author_surname=author_surname,
            co_author_surname=co_author_surname,
            co_author_aff=co_author_aff,
            self_uri=self_uri,
            article_categories=article_categories,
            related_articles_map=related_articles_map,
            related_articles_translations_map=related_articles_translations_map,
            pub_date_ausgabedatum=pub_date_ausgabedatum,
            pub_date_aktualisierte_fassung=pub_date_aktualisierte_fassung,
            history_initial_publication=history_initial_publication,
            history_correction=history_correction,
            history_latest_version=history_latest_version,
            copyright_statement=copyright_statement,
            copyright_holder=copyright_holder,
            abstract_short_title=abstract_short_title,
            abstract_short=abstract_short,
            abstract_summary_title=abstract_summary_title,
            abstract_summary=abstract_summary,
            subjects=subjects,
            beschreibender_typ=beschreibender_typ,
            bisherige_bestellnummer=bisherige_bestellnummer,
            webcode=webcode,
            organisationseinheit=organisationseinheit,
            fachbereich=fachbereich,
            sachgebiet=sachgebiet,
            veroeffentlichungsstatus=veroeffentlichungsstatus,
            bildnachweis=bildnachweis,
            ueberschriften_mit_nummerierung=ueberschriften_mit_nummerierung,
            dguv_hint_level=dguv_hint_level,
            dguv_hint_type=dguv_hint_type,
            dguv_hint_title=dguv_hint_title,
            dguv_hint_text=dguv_hint_text,
        )

    # fmt: off
    @override
    def to_xml(self) -> str:
        """Serialize the Front instance to a JATS <front> XML string."""
        front = _create_tag("front", children=[
            _create_tag("journal-meta", children=[
                _create_tag("journal-id", text=self.journal_id),
                _create_tag("journal-title-group", children=[
                    _create_tag("journal-title", text=self.journal_title),
                    _create_tag("journal-subtitle", text=self.journal_subtitle),
                ]),
                _create_tag("issn", text=self.issn),
                _create_tag("publisher", children=[
                    _create_tag("publisher-name", text=self.publisher_name),
                    _create_tag("publisher-loc", children=[
                        _create_tag("institution", text=self.publisher_institution),
                        _create_tag("addr-line", text=self.publisher_addr_line),
                        _create_tag("postal-code", text=self.publisher_postal_code),
                        _create_tag("city", text=self.publisher_city),
                        _create_tag("phone", text=self.publisher_phone),
                        _create_tag("email", text=self.publisher_email),
                        _create_tag("uri", text=self.publisher_uri),
                    ]),
                ]),
            ]),
            _create_tag("article-meta", children=[
                _create_tag("article-id", text=self.article_id, attributes={"pub-id-type": "publisher-id"}),
                *([etree.fromstring(self.article_categories)] if self.article_categories else []),
                _create_tag("title-group", children=[
                    _create_tag("article-title", text=self.title),
                    *[_create_tag("subtitle", text=subtitle) for subtitle in self.article_subtitle or [None]],
                ]),
                _create_tag("contrib-group", children=[
                    _create_tag("contrib", attributes={"contrib-type": "Autor"}, children=[
                        _create_tag("name", children=[
                            _create_tag("surname", text=self.author_surname),
                        ]),
                    ]),
                    _create_tag("contrib", attributes={"contrib-type": "Co-Autor"}, children=[
                        _create_tag("name", children=[
                            _create_tag("surname", text=self.co_author_surname),
                        ]),
                        _create_tag("aff", text=self.co_author_aff),
                    ]),
                ]),
                _create_tag("pub-date", attributes={"date-type": "Ausgabedatum"}, children=[
                    _create_tag("day", text=str(self.pub_date_ausgabedatum.day) if self.pub_date_ausgabedatum else None), # noqa: E501
                    _create_tag("month", text=str(self.pub_date_ausgabedatum.month) if self.pub_date_ausgabedatum else None), # noqa: E501
                    _create_tag("year", text=str(self.pub_date_ausgabedatum.year) if self.pub_date_ausgabedatum else None),  # noqa: E501
                ]) if self.pub_date_ausgabedatum else None,
                _create_tag("pub-date", attributes={"date-type": "AktualisierteFassung"}, children=[
                    _create_tag("day", text=str(self.pub_date_aktualisierte_fassung.day) if self.pub_date_aktualisierte_fassung else None), # noqa: E501
                    _create_tag("month", text=str(self.pub_date_aktualisierte_fassung.month) if self.pub_date_aktualisierte_fassung else None), # noqa: E501
                    _create_tag("year", text=str(self.pub_date_aktualisierte_fassung.year) if self.pub_date_aktualisierte_fassung else None), # noqa: E501
                ]) if self.pub_date_aktualisierte_fassung else None,
                _create_tag("history", children=[
                    _create_tag("date", attributes={"date-type": "initial-publication"}, children=[
                        _create_tag("year", text=self.history_initial_publication),
                    ]),
                    _create_tag("date", attributes={"date-type": "correction"}, children=[
                        _create_tag("year", text=self.history_correction),
                    ]),
                    _create_tag("date", attributes={"date-type": "latest-version"}, children=[
                        _create_tag("year", text=self.history_latest_version),
                    ]),
                ]),
                _create_tag("permissions", children=[
                    _create_tag("copyright-statement", text=self.copyright_statement),
                    _create_tag("copyright-holder", text=self.copyright_holder),
                ]),
                _create_tag("self-uri", nsmap={"xlink": _XLINK_NS}, attributes={_XLINK_HREF: self.self_uri or ""}),
                *[_create_tag("related-article",
                              text=title,
                              nsmap={"xlink": _XLINK_NS},
                              attributes={"related-article-type": "translated-article",
                                          "ext-link-type": "Webcode",
                                          _XML_LANG: lang,
                                          _XLINK_HREF: href} )
                                          for href, (title, lang)
                                          in (self.related_articles_translations_map or {}).items()],
                *[_create_tag("related-article",
                              text=title,
                              nsmap={"xlink": _XLINK_NS},
                              attributes={"related-article-type": "companion",
                                          "ext-link-type": "Webcode",
                                          _XLINK_HREF: href} )
                                          for href, title in (self.related_articles_map or {}).items()],
                _create_tag("abstract", attributes={"abstract-type": "short"}, children=[
                    _create_tag("title", text=self.abstract_short_title),
                    _create_tag("p", text=self.abstract_short),
                ]),
                _create_tag("abstract", attributes={"abstract-type": "summary"}, children=[
                    _create_tag("title", text=self.abstract_summary_title),
                    _create_tag("p", text=self.abstract_summary),
                ]),
                _create_tag("kwd-group", attributes={"kwd-group-type": "author-generated"}, children=[
                    *[_create_tag("kwd", text=kw) for kw in self.subjects or []],
                ]) if self.subjects else None,
                _create_tag("custom-meta-group", children=[
                    _create_tag("custom-meta", children=[
                        _create_tag("meta-name", text="Beschreibender Typ"),
                        _create_tag("meta-value", text=self.beschreibender_typ),
                    ]),
                    _create_tag("custom-meta", children=[
                        _create_tag("meta-name", text="Bisherige Bestellnummer"),
                        _create_tag("meta-value", text=self.bisherige_bestellnummer),
                    ]),
                    _create_tag("custom-meta", children=[
                        _create_tag("meta-name", text="Webcode"),
                        _create_tag("meta-value", text=self.webcode),
                    ]),
                    _create_tag("custom-meta", children=[
                        _create_tag("meta-name", text="Organisationseinheit"),
                        _create_tag("meta-value", text=self.organisationseinheit),
                    ]),
                    _create_tag("custom-meta", children=[
                        _create_tag("meta-name", text="Fachbereich"),
                        _create_tag("meta-value", text=self.fachbereich),
                    ]),
                    _create_tag("custom-meta", children=[
                        _create_tag("meta-name", text="Sachgebiet"),
                        _create_tag("meta-value", text=self.sachgebiet),
                    ]),
                    _create_tag("custom-meta", children=[
                        _create_tag("meta-name", text="Status"),
                        _create_tag("meta-value", text=self.veroeffentlichungsstatus),
                    ]),
                    _create_tag("custom-meta", children=[
                        _create_tag("meta-name", text="Bildnachweis"),
                        _create_tag("meta-value", text=self.bildnachweis),
                    ]),
                    _create_tag("custom-meta", children=[
                        _create_tag("meta-name", text="Überschriften mit Nummerierung"),
                        _create_tag("meta-value", text="ja" if self.ueberschriften_mit_nummerierung else "nein"),
                    ]),
                    _create_tag("custom-meta", children=[
                        _create_tag("meta-name", text="dguv-hint-level"),
                        _create_tag("meta-value", text=self.dguv_hint_level),
                    ]),
                    _create_tag("custom-meta", children=[
                        _create_tag("meta-name", text="dguv-hint-type"),
                        _create_tag("meta-value", text=self.dguv_hint_type),
                    ]),
                    _create_tag("custom-meta", children=[
                        _create_tag("meta-name", text="dguv-hint-title"),
                        _create_tag("meta-value", text=self.dguv_hint_title),
                    ]),
                    _create_tag("custom-meta", children=[
                        _create_tag("meta-name", text="dguv-hint-text"),
                        _create_tag("meta-value", text=self.dguv_hint_text),
                    ]),
                ]),
            ]),
        ])
        return etree.tostring(front, pretty_print=True, encoding="unicode")
    # fmt: on

    @classmethod
    def empty(cls) -> Front:
        """Return an empty Front instance with all fields set to None or empty."""
        return cls(
            xml_lang="de",
            journal_id=None,
            journal_title=None,
            journal_subtitle=None,
            issn=None,
            publisher_name=None,
            publisher_institution=None,
            publisher_addr_line=None,
            publisher_postal_code=None,
            publisher_city=None,
            publisher_phone=None,
            publisher_email=None,
            publisher_uri=None,
            article_id=None,
            title=None,
            article_subtitle=[],
            author_surname=None,
            co_author_surname=None,
            co_author_aff=None,
            self_uri=None,
            article_categories=None,
            related_articles_translations_map=None,
            related_articles_map=None,
            pub_date_ausgabedatum=None,
            pub_date_aktualisierte_fassung=None,
            history_initial_publication=None,
            history_correction=None,
            history_latest_version=None,
            copyright_statement=None,
            copyright_holder=None,
            abstract_short_title=None,
            abstract_short=None,
            abstract_summary_title=None,
            abstract_summary=None,
            subjects=[],
            beschreibender_typ=None,
            bisherige_bestellnummer=None,
            webcode=None,
            organisationseinheit=None,
            fachbereich=None,
            sachgebiet=None,
            veroeffentlichungsstatus=None,
            bildnachweis=None,
            ueberschriften_mit_nummerierung=False,
            dguv_hint_level=None,
            dguv_hint_type=None,
            dguv_hint_title=None,
            dguv_hint_text=None,
        )

    def to_dict(self) -> dict[str, Any]:
        """Return a dictionary representation of the Front instance."""
        result = {f.name: getattr(self, f.name) for f in fields(self)}
        result["pub_date_ausgabedatum"] = self.pub_date_ausgabedatum.isoformat() if self.pub_date_ausgabedatum else None
        result["pub_date_aktualisierte_fassung"] = (
            self.pub_date_aktualisierte_fassung.isoformat() if self.pub_date_aktualisierte_fassung else None
        )
        result["related_articles_translations_map"] = None
        result["related_articles_map"] = None
        result["related_articles_translations"] = self.related_articles_translations
        result["related_articles"] = self.related_articles
        return result

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Front:
        """Construct a Front instance from a dictionary of metadata."""
        front = cls.empty()

        # XML language attribute (xml:lang)
        if isinstance((xml_lang := data.get("xml_lang")), str):
            front.xml_lang = xml_lang

        # Journal Metadata
        if isinstance((journal_id := data.get("journal_id")), str):
            front.journal_id = journal_id
        if isinstance((journal_title := data.get("journal_title")), str):
            front.journal_title = journal_title
        if isinstance((journal_subtitle := data.get("journal_subtitle")), str):
            front.journal_subtitle = journal_subtitle
        if isinstance((issn := data.get("issn")), str):
            front.issn = issn
        if isinstance((publisher_name := data.get("publisher_name")), str):
            front.publisher_name = publisher_name
        if isinstance((publisher_institution := data.get("publisher_institution")), str):
            front.publisher_institution = publisher_institution
        if isinstance((publisher_addr_line := data.get("publisher_addr_line")), str):
            front.publisher_addr_line = publisher_addr_line
        if isinstance((publisher_postal_code := data.get("publisher_postal_code")), str):
            front.publisher_postal_code = publisher_postal_code
        if isinstance((publisher_city := data.get("publisher_city")), str):
            front.publisher_city = publisher_city
        if isinstance((publisher_phone := data.get("publisher_phone")), str):
            front.publisher_phone = publisher_phone
        if isinstance((publisher_email := data.get("publisher_email")), str):
            front.publisher_email = publisher_email
        if isinstance((publisher_uri := data.get("publisher_uri")), str):
            front.publisher_uri = publisher_uri

        # Article Metadata
        if isinstance((article_id := data.get("article_id")), str):
            front.article_id = article_id
        if isinstance((title := data.get("title")), str):
            front.title = title
        article_subtitle = data.get("article_subtitle")
        if isinstance(article_subtitle, list):
            front.article_subtitle = [subtitle for subtitle in article_subtitle if isinstance(subtitle, str)]
        elif isinstance(article_subtitle, str):
            # Compatibility with Plone records created before subtitles became a list.
            front.article_subtitle = [article_subtitle]
        if isinstance((author_surname := data.get("author_surname")), str):
            front.author_surname = author_surname
        if isinstance((co_author_surname := data.get("co_author_surname")), str):
            front.co_author_surname = co_author_surname
        if isinstance((co_author_aff := data.get("co_author_aff")), str):
            front.co_author_aff = co_author_aff
        if isinstance((self_uri := data.get("self_uri")), str):
            front.self_uri = self_uri
        if isinstance((article_categories := data.get("article_categories")), str):
            front.article_categories = article_categories
        related_articles = data.get("related_articles")
        if isinstance(related_articles, list):
            front.related_articles_map = {ra: "" for ra in related_articles if isinstance(ra, str)}
        related_articles_translations = data.get("related_articles_translations")
        if isinstance(related_articles_translations, list):
            front.related_articles_translations_map = {
                rat: ("", "") for rat in related_articles_translations if isinstance(rat, str)
            }

        # Publication Dates
        if isinstance((pub_date_ausgabedatum := data.get("pub_date_ausgabedatum")), datetime.date):
            front.pub_date_ausgabedatum = pub_date_ausgabedatum
        elif isinstance(pub_date_ausgabedatum, str):
            try:
                front.pub_date_ausgabedatum = datetime.date.fromisoformat(pub_date_ausgabedatum)
            except ValueError:
                logger.warning(f"Invalid date for pub_date_ausgabedatum: {pub_date_ausgabedatum}")
        if isinstance(
            (pub_date_aktualisierte_fassung := data.get("pub_date_aktualisierte_fassung")),
            datetime.date,
        ):
            front.pub_date_aktualisierte_fassung = pub_date_aktualisierte_fassung
        elif isinstance(pub_date_aktualisierte_fassung, str):
            try:
                front.pub_date_aktualisierte_fassung = datetime.date.fromisoformat(pub_date_aktualisierte_fassung)
            except ValueError:
                logger.warning(f"Invalid date for pub_date_aktualisierte_fassung: {pub_date_aktualisierte_fassung}")
        if isinstance(
            (history_initial_publication := data.get("history_initial_publication")),
            str,
        ):
            front.history_initial_publication = history_initial_publication
        if isinstance((history_correction := data.get("history_correction")), str):
            front.history_correction = history_correction
        if isinstance((history_latest_version := data.get("history_latest_version")), str):
            front.history_latest_version = history_latest_version

        # Copyright
        if isinstance((copyright_statement := data.get("copyright_statement")), str):
            front.copyright_statement = copyright_statement
        if isinstance((copyright_holder := data.get("copyright_holder")), str):
            front.copyright_holder = copyright_holder

        # Abstracts & Keywords
        if isinstance((abstract_short_title := data.get("abstract_short_title")), str):
            front.abstract_short_title = abstract_short_title
        if isinstance((abstract_short := data.get("abstract_short")), str):
            front.abstract_short = abstract_short
        if isinstance((abstract_summary_title := data.get("abstract_summary_title")), str):
            front.abstract_summary_title = abstract_summary_title
        if isinstance((abstract_summary := data.get("abstract_summary")), str):
            front.abstract_summary = abstract_summary
        if isinstance((subjects := data.get("subjects")), list):
            front.subjects = [kw for kw in subjects if isinstance(kw, str)]

        # DGUV Metadata
        if isinstance((beschreibender_typ := data.get("beschreibender_typ")), str):
            front.beschreibender_typ = beschreibender_typ
        if isinstance((bisherige_bestellnummer := data.get("bisherige_bestellnummer")), str):
            front.bisherige_bestellnummer = bisherige_bestellnummer
        if isinstance((webcode := data.get("webcode")), str):
            front.webcode = webcode
        if isinstance((organisationseinheit := data.get("organisationseinheit")), str):
            front.organisationseinheit = organisationseinheit
        if isinstance((fachbereich := data.get("fachbereich")), str):
            front.fachbereich = fachbereich
        if isinstance((sachgebiet := data.get("sachgebiet")), str):
            front.sachgebiet = sachgebiet
        if isinstance((veroeffentlichungsstatus := data.get("veroeffentlichungsstatus")), str):
            front.veroeffentlichungsstatus = veroeffentlichungsstatus
        if isinstance((bildnachweis := data.get("bildnachweis")), str):
            front.bildnachweis = bildnachweis
        if isinstance(
            (ueberschriften_mit_nummerierung := data.get("ueberschriften_mit_nummerierung")),
            bool,
        ):
            front.ueberschriften_mit_nummerierung = ueberschriften_mit_nummerierung
        if isinstance((dguv_hint_level := data.get("dguv_hint_level")), str):
            front.dguv_hint_level = dguv_hint_level
        if isinstance((dguv_hint_type := data.get("dguv_hint_type")), str):
            front.dguv_hint_type = dguv_hint_type
        if isinstance((dguv_hint_title := data.get("dguv_hint_title")), str):
            front.dguv_hint_title = dguv_hint_title
        if isinstance((dguv_hint_text := data.get("dguv_hint_text")), str):
            front.dguv_hint_text = dguv_hint_text

        return front

    @override
    def replace_media_links(
        self,
        media_link_conversion: Callable[[etree.Element, str, tuple[bytes, str] | None], str],
        media_downloader: Callable[[str], tuple[bytes, str]] | None = None,
        cache: bool = True,
    ) -> dict[str, tuple[str, tuple[bytes, str] | None]] | None:
        """The Front has no media links to replace."""
        if cache:
            return {}
        return None

    @property
    def has_dguv_hint(self) -> bool:
        """Return whether the front has a DGUV hint."""
        return self.dguv_hint_title is not None or self.dguv_hint_text is not None
