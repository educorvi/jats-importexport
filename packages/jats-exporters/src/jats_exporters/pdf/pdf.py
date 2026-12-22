"""PDF Exporter for JATS Documents."""

import base64
import datetime
import pathlib
from collections.abc import Callable
from typing import Any
from urllib.parse import urlsplit
from urllib.request import url2pathname
from xml.etree import ElementTree

from bs4 import BeautifulSoup
from jats_classes import Front, JATSClassInterface, JATSDocument
from jinja2 import Template
from weasyprint import HTML, URLFetcher
from ziamath import Math

from jats_exporters import HtmlExporter

ImageDownloader = Callable[[str], tuple[bytes, str]]


class SafeUrlFetcher(URLFetcher):
    def __init__(self, root: pathlib.Path):
        super().__init__(allowed_protocols=("data", "file"))
        self.root = root.resolve()

    def fetch(self, url, headers=None):
        parsed = urlsplit(url)
        if parsed.scheme == "data":
            return super().fetch(url, headers)
        if parsed.scheme == "file" and not parsed.netloc:
            path = pathlib.Path(url2pathname(parsed.path)).resolve()
            if path.is_relative_to(self.root):
                return super().fetch(path.as_uri(), headers)
        raise ValueError(f"URL {url} is not allowed")


class PdfExporter:
    """Exporter that converts a JATSDocument to a PDF using WeasyPrint."""

    ROOT = pathlib.Path(__file__).parent.resolve()
    TEMPLATE = ROOT / "template.html"

    html_exporter: HtmlExporter

    def __init__(self):
        """Initialize the PDF exporter with an HTML exporter."""
        self.html_exporter = HtmlExporter()

    def export(
        self, document: JATSDocument, pdf_variant: str = "pdf/ua-2", own_webcode_url: str | None = None
    ) -> tuple[bytes, str]:
        """Export the JATSDocument to a PDF file using WeasyPrint.
        Returns:
            A tuple containing the PDF bytes and the suggested filename.
        """
        front = document.article.front
        html = HTML(
            string=self._get_html(document, front, own_webcode_url=own_webcode_url),
            base_url=f"{self.ROOT.as_uri()}/",
            url_fetcher=SafeUrlFetcher(self.ROOT),
        )
        pdf_bytes = html.write_pdf(pdf_variant=pdf_variant)

        title_escaped = "".join(c if c.isalnum() else "_" for c in front.title or "Dokument")
        filename = f"{title_escaped}.pdf"

        return pdf_bytes, filename

    def export_partial(
        self,
        part: JATSClassInterface,
        front: Front,
        pdf_variant: str = "pdf/ua-2",
        own_webcode_url: str | None = None,
        extra_level: int = 0,
    ) -> tuple[bytes, str]:
        """Export a part of the JATSDocument to a PDF file using WeasyPrint.
        Returns:
            A tuple containing the PDF bytes and the suggested filename.
        """
        html = HTML(
            string=self._get_html(part, front, extra_level, own_webcode_url=own_webcode_url),
            base_url=f"{self.ROOT.as_uri()}/",
            url_fetcher=SafeUrlFetcher(self.ROOT),
        )
        pdf_bytes = html.write_pdf(pdf_variant=pdf_variant)

        title_escaped = "".join(c if c.isalnum() else "_" for c in front.title or "Dokument")
        filename = f"{title_escaped}.pdf"

        return pdf_bytes, filename

    def _get_html(
        self, part: JATSClassInterface, front: Front, extra_level: int = 0, own_webcode_url: str | None = None
    ) -> str:
        """Load and render the HTML for PDF generation."""
        context = self._get_template_context(part, front, extra_level, own_webcode_url=own_webcode_url)
        with open(self.TEMPLATE, encoding="utf-8") as template_file:
            template: Template = Template(template_file.read())
            return self._render_mathml(template.render(**context))

    def _render_mathml(self, html_content: str) -> str:
        """Typeset MathML as embedded vector images for WeasyPrint.

        WeasyPrint does not lay out MathML. Render at a reference font size
        and use em dimensions so equations scale with the surrounding text.
        """
        soup = BeautifulSoup(html_content, "html.parser")
        formulas = soup.find_all("math")
        if not formulas:
            return html_content

        size = 16
        for formula in formulas:
            mathml = ElementTree.fromstring(str(formula))
            equation = Math(mathml, size=size)
            svg = equation.svgxml()
            encoded = base64.b64encode(ElementTree.tostring(svg)).decode("ascii")
            image = soup.new_tag("img")
            image["src"] = f"data:image/svg+xml;base64,{encoded}"
            image["alt"] = formula.get("alttext") or formula.get_text(" ", strip=True)
            if formula.get("id"):
                image["id"] = formula["id"]
            width = float(svg.attrib["width"]) / size
            baseline = (equation.getyofst() - equation.margin) / size
            image["style"] = f"width: {width:.6f}em; vertical-align: {baseline:.6f}em;"
            formula.replace_with(image)
        return str(soup)

    def _get_template_context(
        self, part: JATSClassInterface, front: Front, extra_level: int = 0, own_webcode_url: str | None = None
    ) -> dict[str, Any]:
        """Prepare the context for rendering the PDF template."""
        article_meta = front.to_dict()
        pdf_meta = {}

        if isinstance(part, JATSDocument):
            html_toc, html_header, _, html_content = self.html_exporter.export_parts(part)
            soup = BeautifulSoup(html_header, "html.parser")
            dguv_hint_tag = soup.select_one(".dguv-hint")
            html_dguv_hint = str(dguv_hint_tag) if dguv_hint_tag else None
            pdf_meta["is_partial"] = False
        else:
            html_content = self.html_exporter.export_partial(part, extra_level)
            html_content = f'<div class="article-content"><div class="article-body">{html_content}</div></div>'
            html_toc = None
            html_dguv_hint = None
            pdf_meta["is_partial"] = True

        pdf_meta["head_generator"] = "DGUV Vorschriften- und Regelwerk PDF"
        pdf_meta["head_author"] = "Deutsche Gesetzliche Unfallversicherung e. V. (DGUV)"
        pdf_meta["head_created"] = front.pub_date_ausgabedatum or front.pub_date_aktualisierte_fassung or "1970-01-01"
        pdf_meta["head_modified"] = front.pub_date_aktualisierte_fassung or front.pub_date_ausgabedatum or "1970-01-01"
        titles = [front.journal_title, front.journal_subtitle, front.article_id, front.title]
        pdf_meta["head_title"] = " - ".join(filter(None, titles)) if any(titles) else "DGUV-Dokument"

        pdf_meta["front_dguv"] = pdf_meta["head_author"]
        pdf_meta["front_vur"] = "Vorschriften- und Regelwerk"

        ausgabedatum_german = self._to_german_date(front.pub_date_ausgabedatum)
        pdf_meta["pub_date_ausgabedatum"] = f"Ausgabe: {ausgabedatum_german}" if ausgabedatum_german else None
        aktualisierte_fassung_german = self._to_german_date(front.pub_date_aktualisierte_fassung)
        pdf_meta["pub_date_aktualisierte_fassung"] = (
            f"Aktualisierte Fassung: {aktualisierte_fassung_german}" if aktualisierte_fassung_german else None
        )
        pdf_meta["publisher_name"] = f"Herausgegeben von: {front.publisher_name}" if front.publisher_name else None
        pdf_meta["copyright_1"] = "Diese Publikation ist urheberrechtlich geschützt."
        pdf_meta["copyright_2"] = (
            "Die Vervielfältigung, auch auszugsweise, ist nur mit ausdrücklicher Genehmigung gestattet."
        )
        pdf_meta["copyright_3"] = "Siehe Nutzungsbestimmungen unter: https://publikationen.dguv.de/nutzungsbestimmungen"
        pdf_meta["generated_at"] = f"PDF erzeugt am {self._to_german_date(datetime.datetime.now())}"
        pdf_meta["fachbereich"] = f"Fachbereich {front.fachbereich}" if front.fachbereich else None
        pdf_meta["sachgebiet"] = f"Sachgebiet {front.sachgebiet}" if front.sachgebiet else None
        pdf_meta["own_webcode_url"] = own_webcode_url
        if front.article_id:
            if pdf_meta["is_partial"]:
                pdf_meta["footer_article_id"] = f"Auszug aus {front.article_id}"
            else:
                pdf_meta["footer_article_id"] = front.article_id
        else:
            if pdf_meta["is_partial"]:
                pdf_meta["footer_article_id"] = "Auszug"
            else:
                pdf_meta["footer_article_id"] = ""
        pdf_meta["footer_article_id"] = (
            f":root {{--footer-article-id: {self._to_css_string(pdf_meta['footer_article_id'])};}}"
        )

        return {
            "article_meta": article_meta,
            "pdf_meta": pdf_meta,
            "html_toc": html_toc,
            "html_dguv_hint": html_dguv_hint,
            "html_content": html_content,
        }

    def _to_css_string(self, value: str) -> str:
        """Quote a value as a CSS string that is safe to embed in a <style> element."""
        escaped = []
        for char in value:
            if char in '"\\<>&' or ord(char) < 0x20:
                escaped.append(f"\\{ord(char):x} ")
            else:
                escaped.append(char)
        return f'"{"".join(escaped)}"'

    def _to_german_date(self, date_obj: datetime.date | datetime.datetime | None) -> str | None:
        """Convert a datetime.date object to a German date string (DD. MMMM YYYY)."""
        if date_obj is None:
            return None
        GERMAN_MONTHS = {
            1: "Januar",
            2: "Februar",
            3: "März",
            4: "April",
            5: "Mai",
            6: "Juni",
            7: "Juli",
            8: "August",
            9: "September",
            10: "Oktober",
            11: "November",
            12: "Dezember",
        }
        if isinstance(date_obj, datetime.datetime):
            return f"{date_obj.strftime('%d.')} {GERMAN_MONTHS[date_obj.month]} {date_obj.strftime('%Y %H:%M:%S')}"
        else:
            return f"{date_obj.strftime('%d.')} {GERMAN_MONTHS[date_obj.month]} {date_obj.strftime('%Y')}"
