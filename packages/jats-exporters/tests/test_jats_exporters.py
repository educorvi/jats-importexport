import base64

import pytest
from bs4 import BeautifulSoup
from jats_classes import (
    Appendix,
    AppendixGroup,
    Article,
    Back,
    Body,
    Front,
    Glossary,
    JATSDocument,
    RefList,
    Section,
)
from jats_exporters import (
    HtmlExporter,
    HtmlExporterStandalone,
    JatsExporter,
    MarkdownExporter,
    PdfExporter,
)
from lxml import etree

# ----------------------------------------------------
# Helpers to build a mock JATSDocument
# ----------------------------------------------------


def create_mock_document() -> JATSDocument:
    front = Front.empty()
    front.title = "Exporter Test Article"

    sub_section = Section(
        sec_type="subsection",
        label_title_raw="<label>1.1</label><title>Sub-title</title>",
        content_raw="<p>Nested section content.</p>",
        section_id="sub-sec-1.1",
        sections=[],
    )

    main_section = Section(
        sec_type="intro",
        label_title_raw="<label>1.</label><title>Intro title</title>",
        content_raw="<p>Intro content.</p>",
        section_id="sec-1",
        sections=[sub_section],
    )

    body = Body(sections=[main_section])

    app_sec = Section(
        sec_type=None,
        label_title_raw="<title>Appendix Subsection</title>",
        content_raw="<p>Appendix sub-content.</p>",
        section_id="app-sec-1",
        sections=[],
    )

    appendix = Appendix(
        sec_type="annex",
        label_title_raw="<label>A</label><title>Annex Title</title>",
        content_raw="<p>Appendix raw content.</p>",
        section_id="app-1",
        sections=[app_sec],
    )

    glossary = Glossary(
        label_title_raw="<label>G</label><title>Glossary Title</title>",
        content_raw="<p>Glossary content.</p>",
        section_id="glossary-1",
    )

    ref_list = RefList(
        label_title_raw="<label>R</label><title>References</title>",
        content_raw="<p>Reference content.</p>",
        section_id="ref-list-1",
    )

    app_group = AppendixGroup(
        sec_type="appendices",
        label_title_raw="<label>Group Label</label><title>Group Title</title>",
        content_raw="<p>Group content.</p>",
        section_id="app-group-1",
        sections=[appendix, ref_list],
    )

    back = Back(sections=[app_group, glossary])

    article = Article(front=front, body=body, back=back)
    return JATSDocument(article=article)




# ----------------------------------------------------
# Tests for HtmlExporter & HtmlExporterStandalone
# ----------------------------------------------------


def test_html_exporter_transform():
    doc = create_mock_document()
    exporter = HtmlExporter()

    html_output = exporter.export(doc)
    assert isinstance(html_output, str)
    # It should have transformed the JATS document to HTML.
    # The XSL stylesheet typically converts body, sections, titles, and paragraphs.
    assert "Intro title" in html_output
    assert "Annex Title" in html_output


def test_jats_exporter_preserves_section_ids():
    xml = JatsExporter().export(create_mock_document())

    root = etree.fromstring(xml.encode())
    assert set(root.xpath(".//@id")) >= {
        "sec-1",
        "sub-sec-1.1",
        "app-sec-1",
        "app-1",
        "glossary-1",
        "ref-list-1",
        "app-group-1",
    }


def test_html_exporter_renders_nested_toc_sections():
    xml = etree.fromstring(
        b"""<article>
            <front/>
            <body>
                <sec id="parent" sec-type="intro">
                    <title>Parent section</title>
                    <sec id="child" sec-type="subsection"><title>Child section</title></sec>
                </sec>
            </body>
        </article>"""
    )

    html_output = str(HtmlExporter().transform(xml))
    soup = BeautifulSoup(html_output, "html.parser")
    toc = soup.select_one(".article-toc")
    assert toc is not None
    parent = toc.find("a", href="#parent")
    assert parent is not None
    assert parent.get_text() == "Parent section"
    li = parent.find_parent("li")
    assert li is not None
    ul = li.select_one("ul a[href='#child']")
    assert ul is not None
    assert ul.get_text() == "Child section"


def test_html_exporter_lists_toc_sections_without_sec_type_and_named_content_title():
    xml = etree.fromstring(
        b"""<article>
            <front/>
            <body>
                <sec id="scope">
                    <title><named-content content-type="span" specific-use="keyword">Scope</named-content></title>
                </sec>
            </body>
        </article>"""
    )

    html_output = str(HtmlExporter().transform(xml))
    soup = BeautifulSoup(html_output, "html.parser")
    entry = soup.select_one(".article-toc a[href='#scope']")
    assert entry is not None
    assert entry.get_text() == "Scope"


def test_html_exporter_moves_table_style_to_data_attribute():
    xml = etree.fromstring(
        b"""<article>
            <front/>
            <body>
                <table-wrap id="tw-1"><label>Table 1</label>
                    <table style="color: red; border: 0"><tbody><tr><td>cell</td></tr></tbody></table>
                </table-wrap>
            </body>
        </article>"""
    )

    soup = BeautifulSoup(str(HtmlExporter().transform(xml)), "html.parser")
    table = soup.find("table")
    assert table is not None
    assert not table.has_attr("style")
    assert table["data-style"] == "color: red; border: 0"


def test_html_exporter_drops_nested_graphics_from_toc_titles():
    xml = etree.fromstring(
        b"""<article xmlns:xlink="http://www.w3.org/1999/xlink">
            <front/>
            <body>
                <sec id="scope">
                    <title>Before <bold>nested <inline-graphic xlink:href="inline.png">
                        <alt-text>inline graphic alt text</alt-text>
                    </inline-graphic> text</bold><italic> after</italic></title>
                </sec>
            </body>
        </article>"""
    )

    soup = BeautifulSoup(str(HtmlExporter().transform(xml)), "html.parser")
    entry = soup.select_one(".article-toc a[href='#scope']")

    assert entry is not None
    assert entry.get_text(" ", strip=True) == "Before nested  text after"
    assert "graphic alt text" not in entry.get_text()
    assert entry.find(["img", "graphic", "inline-graphic"]) is None


def test_html_exporter_styles_glossary_titles_like_section_titles():
    xml = etree.fromstring(
        b"""<article>
            <front/>
            <body>
                <sec id="section" sec-type="intro">
                    <title>Section title</title>
                    <glossary id="nested-glossary">
                        <label>N</label><title>Nested glossary</title>
                    </glossary>
                </sec>
                <glossary id="body-glossary">
                    <label>B</label><title>Body glossary</title>
                </glossary>
            </body>
            <back>
                <title>Back title</title>
                <glossary id="back-glossary">
                    <label>R</label><title>Back glossary</title>
                </glossary>
            </back>
        </article>"""
    )

    soup = BeautifulSoup(str(HtmlExporter().transform(xml)), "html.parser")
    glossary_titles = {
        heading.get_text(" ", strip=True): heading.name
        for heading in soup.select(".article-body .glossary > .title")
    }
    glossary_labels = soup.select(
        ".article-body .glossary .label, .article-back > .section > .title .label"
    )

    heading = soup.select_one(".article-body > .section > h2.title")
    assert heading is not None
    assert heading.get_text(" ", strip=True) == "Section title"
    assert glossary_titles == {
        "N Nested glossary": "h3",
        "B Body glossary": "h2"
    }
    heading = soup.select_one(".article-back > .section > h2.title")
    assert heading is not None
    assert heading.get_text(" ", strip=True) == "R Back glossary"
    assert [label.get_text(strip=True) for label in glossary_labels] == ["N", "B", "R"]
    assert all(
        label.parent is not None and label.parent.name in {"h2", "h3"}
        for label in glossary_labels
    )


def test_html_exporter_renders_back_ref_list_and_nested_ref_list():
    xml = etree.fromstring(
        b"""<article>
            <front/>
            <body/>
            <back>
                <ref-list id="references">
                    <ref id="ref-one">
                        <label>1</label>
                        <mixed-citation>First citation.</mixed-citation>
                    </ref>
                    <ref-list id="online-references">
                        <title>Online references</title>
                        <ref id="ref-two">
                            <label>2</label>
                            <mixed-citation>Second citation.</mixed-citation>
                        </ref>
                    </ref-list>
                </ref-list>
            </back>
        </article>"""
    )

    soup = BeautifulSoup(str(HtmlExporter().transform(xml)), "html.parser")
    back = soup.select_one(".article-back")
    assert back is not None
    ref_list = back.select_one(".section.ref-list")
    assert ref_list is not None
    nested_ref_list = ref_list.select_one(".ref-list")
    assert nested_ref_list is not None

    heading = back.select_one("h2")
    assert heading is not None
    assert heading.get_text(" ", strip=True) == "Literaturverzeichnis"
    assert [item.get_text(" ", strip=True) for item in ref_list.select(":scope > ul > li")] == [
        "1 First citation."
    ]
    heading_nested = nested_ref_list.select_one(":scope > h3.title")
    assert heading_nested is not None
    assert heading_nested.get_text(" ", strip=True) == "Online references"
    assert [item.get_text(" ", strip=True) for item in nested_ref_list.select(":scope > ul > li")] == [
        "2 Second citation."
    ]


def test_html_exporter_standalone_transform():
    doc = create_mock_document()
    exporter = HtmlExporterStandalone()

    html_output = exporter.export(doc)
    assert isinstance(html_output, str)
    # Standalone stylesheet converts document to HTML with doctype, html, head, and body tags.
    assert "<!DOCTYPE html" in html_output or "<html" in html_output
    assert "Intro title" in html_output




@pytest.mark.parametrize("exporter_class", [HtmlExporter, HtmlExporterStandalone])
@pytest.mark.parametrize("prefix", ["mml:", "other:", ""])
@pytest.mark.parametrize("formula, display", [("disp-formula", "block"), ("inline-formula", "inline")])
def test_html_exporter_uses_unprefixed_mathml(exporter_class, prefix, formula, display):
    namespace = "http://www.w3.org/1998/Math/MathML"
    declaration = f"xmlns:{prefix[:-1]}" if prefix else "xmlns"
    math_xml = f"""<{prefix}math {declaration}="{namespace}" display="{display}">
        <{prefix}mrow><{prefix}mfrac>
            <{prefix}mi mathvariant="italic">E</{prefix}mi>
            <{prefix}mn>2</{prefix}mn>
        </{prefix}mfrac><{prefix}mo>≤</{prefix}mo><{prefix}mn>1</{prefix}mn></{prefix}mrow>
    </{prefix}math>"""
    xml = etree.fromstring(
        f"<article><body><p><{formula}>{math_xml}</{formula}></p></body></article>".encode()
    )

    result = exporter_class().transform(xml)
    math_nodes = result.xpath("//m:math", namespaces={"m": namespace})
    assert len(math_nodes) == 1
    math = math_nodes[0]
    assert math.get("display") == display
    for element in math.iter():
        assert etree.QName(element).namespace == namespace
        assert element.prefix is None
    assert math.find(f".//{{{namespace}}}mi").get("mathvariant") == "italic"
    assert math.find(f".//{{{namespace}}}mo").text == "≤"
    assert "<math " in str(result)
    assert "<mfrac>" in str(result)


def test_html_exporter_only_renders_non_empty_permissions():
    exporter = HtmlExporter()
    xml = etree.fromstring(
        b"""<article xmlns:xlink="http://www.w3.org/1999/xlink">
            <body>
                <fig id="empty"><graphic xlink:href="empty.png"/><permissions/></fig>
                <fig id="set">
                    <graphic xlink:href="set.png"/>
                    <permissions>
                        <copyright-statement>Example Copyright</copyright-statement>
                        <copyright-holder>Example GmbH</copyright-holder>
                    </permissions>
                </fig>
            </body>
        </article>"""
    )

    html_output = str(exporter.transform(xml))

    assert html_output.count('class="permissions"') == 1
    assert "Example Copyright" in html_output
    assert "Example GmbH" not in html_output


@pytest.mark.parametrize("display", ["inline", "block"])
def test_markdown_exporter_preserves_mathml(display, monkeypatch):
    math = (
        f"<math xmlns='http://www.w3.org/1998/Math/MathML' display='{display}'>\n"
        '  <mrow><mi>x_y</mi><mo>&lt;</mo><mn>2</mn></mrow>\n'
        '</math>'
    )
    second_math = '<math><mi>a*b</mi><mo>&amp;</mo><mi>c</mi></math>'
    html = f'<p><strong>Before</strong> {math} between {second_math} after.</p>'
    monkeypatch.setattr(HtmlExporter, "export", lambda self, document: html)

    result = MarkdownExporter().export(create_mock_document())

    assert result == f'**Before** {math} between {second_math} after.'


# ----------------------------------------------------
# Tests for PdfExporter image embedding
# ----------------------------------------------------


@pytest.fixture
def mathml_equation():
    return """<math xmlns="http://www.w3.org/1998/Math/MathML" display="block" id="equation-1"
        alttext="Sum of squared field ratios is at most one">
        <mrow><munder><mo>∑</mo><mi mathvariant="italic">k</mi></munder>
        <msup><mrow><mo stretchy="false">(</mo><mfrac>
        <msub><mi mathvariant="italic">E</mi><mi mathvariant="italic">k</mi></msub>
        <msub><mi mathvariant="italic">E</mi><mrow><mi mathvariant="italic">a</mi>
        <mo>,</mo><mi mathvariant="italic">k</mi></mrow></msub>
        </mfrac><mo stretchy="false">)</mo></mrow><mn>2</mn></msup>
        <mo>≤</mo><mn>1</mn></mrow></math>"""


def test_pdf_exporter_typesets_mathml_as_svg(mathml_equation):
    equation = mathml_equation
    exporter = PdfExporter()
    result = exporter._render_mathml(f"<p>Before {equation} after.</p>")
    soup = BeautifulSoup(result, "html.parser")

    assert soup.find("math") is None
    assert soup.p is not None
    assert soup.p.get_text() == "Before  after."
    image = soup.find("img")
    assert image is not None
    assert image["id"] == "equation-1"
    assert image["alt"] == "Sum of squared field ratios is at most one"
    assert "vertical-align: -" in image["style"]
    svg = etree.fromstring(base64.b64decode(str(image["src"]).split(",", 1)[1]))
    assert svg.tag == "{http://www.w3.org/2000/svg}svg"
    width = svg.get("width")
    height = svg.get("height")
    assert width is not None and float(width) > 0
    assert height is not None and float(height) > 0
    assert svg.findall(".//{http://www.w3.org/2000/svg}path")


def test_pdf_exporter_renders_mathml_document(mathml_equation, monkeypatch, caplog):
    doc = create_mock_document()
    exporter = PdfExporter()
    fragment = f"<div>{mathml_equation}</div>"
    monkeypatch.setattr(exporter.html_exporter, "export_parts", lambda document: ("", "", "", fragment))

    html = exporter._get_html(doc, doc.article.front)
    assert "<math" not in html
    assert "data:image/svg+xml;base64," in html
    pdf, filename = exporter.export(doc)
    assert pdf.startswith(b"%PDF-")
    assert filename == "Exporter_Test_Article.pdf"
    assert not [record for record in caplog.records if record.levelname == "ERROR"]


def test_pdf_exporter_leaves_html_without_mathml_untouched():
    html = '<p>Text <img src="figure.png"></p>'
    assert PdfExporter()._render_mathml(html) == html


@pytest.fixture
def document_with_rich_html(mathml_equation):
    doc = create_mock_document()
    doc.article.front.title = "Figures & <Formulas>"
    doc.article.front.xml_lang = "en"
    section = doc.article.body.sections[0]
    section.content_raw = f"""
        <p xmlns:xlink="http://www.w3.org/1999/xlink">
            <styled-content style-type="warning" style="color: red">Styled</styled-content>
            <xref rid="sub-sec-1.1">Nested section</xref>
            <ext-link xlink:href="https://example.test/">External</ext-link>
        </p>
        <list list-type="alpha-lower"><list-item><p>Item</p></list-item></list>
        <fig xmlns:xlink="http://www.w3.org/1999/xlink"><caption><title>Diagram</title></caption>
            <graphic xlink:href="images/diagram.png" specific-use="image-size:l"/>
        </fig>
        <table-wrap><table>
            <colgroup><col width="25%"/></colgroup>
            <thead><tr><th id="column-heading" scope="col">Heading</th></tr></thead>
            <tbody><tr><td headers="column-heading" rowspan="2">Cell</td></tr></tbody>
            <tfoot><tr><td>Footer</td></tr></tfoot>
        </table></table-wrap>
        <disp-formula>{mathml_equation}</disp-formula>
        <p><inline-formula><math xmlns="http://www.w3.org/1998/Math/MathML"
            display="inline"><mtext>A&#160;B</mtext></math></inline-formula></p>
    """
    return doc


@pytest.mark.parametrize("exporter_class", [HtmlExporter, HtmlExporterStandalone])
def test_cleaned_html_preserves_stylesheet_output(exporter_class, document_with_rich_html):
    doc = document_with_rich_html
    exporter = exporter_class()
    html = exporter.export(doc)
    soup = BeautifulSoup(html, "html.parser")
    assert soup.select_one(".article-toc[aria-label] a[href='#sub-sec-1.1']")
    for link in soup.select("a[href^='#']"):
        assert soup.find(id=link["href"][1:])
    assert soup.select_one(".section[data-sec-type='intro']")
    assert soup.select_one(".toc-entry[data-toc-level]")
    assert soup.select_one('[data-style-type="warning"]')["style"] == "color: red"
    assert soup.select_one("ol[role='list']")["style"] == "list-style-type: lower-alpha"
    external_link = soup.select_one("a.jats-ext-link")
    assert external_link["target"] == "xrefwindow"
    assert set(external_link["rel"]) == {"noopener", "noreferrer"}
    assert soup.select_one("img.image-size-large")["src"] == "images/diagram.png"
    figure = soup.select_one("div.fig[role='figure']")
    assert figure.find(id=figure["aria-labelledby"])
    assert soup.select_one(".table-responsive")["tabindex"] == "0"
    assert soup.col["style"] == "width: 25%"
    assert soup.select_one("td[headers='column-heading']")["rowspan"] == "2"
    assert soup.tfoot.get_text(strip=True) == "Footer"
    assert soup.select_one("math[display='block'] mfrac mi[mathvariant=italic]")
    assert soup.select_one("math[display='inline'] mtext").text == "A\u00a0B"

    partial = exporter.export_partial(doc.article.body.sections[0])
    assert "<!DOCTYPE" not in partial
    assert BeautifulSoup(partial, "html.parser").select_one("math mfrac")
    if exporter_class is HtmlExporterStandalone:
        assert html.startswith("<!DOCTYPE html>")
        assert soup.html["lang"] == "en"
        assert soup.head.title.string == doc.article.front.title
        assert soup.head.meta["charset"].lower() == "utf-8"
        assert soup.body.select_one(".article-content")


@pytest.mark.parametrize("exporter_class", [HtmlExporter, HtmlExporterStandalone])
@pytest.mark.parametrize(("hint_level", "expected"), [(None, "info"), ("warning", "warning")])
def test_cleaned_html_preserves_dguv_hint_level(exporter_class, hint_level, expected):
    doc = create_mock_document()
    doc.article.front.dguv_hint_title = "Important"
    doc.article.front.dguv_hint_level = hint_level

    soup = BeautifulSoup(exporter_class().export(doc), "html.parser")
    hint = soup.select_one(".dguv-hint")
    assert hint is not None
    assert hint["data-hint-level"] == expected


def test_cleaned_html_reaches_parts_markdown_and_pdf(document_with_rich_html, caplog):
    doc = document_with_rich_html
    parts = HtmlExporter().export_parts(doc)
    part_classes = ("article-toc", "article-header", "article-metadata", "article-content")
    for part, css_class in zip(parts, part_classes, strict=True):
        assert BeautifulSoup(part, "html.parser").select_one(f".{css_class}")
    assert "<mfrac>" in MarkdownExporter().export(doc)

    # Use an inline image so WeasyPrint has no external assets to load.
    section = doc.article.body.sections[0]
    section.content_raw = section.content_raw.replace(
        "images/diagram.png",
        "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAIAAACQd1Pe"
        "AAAADElEQVR4nGNgYGAAAAAEAAH2FzhVAAAAAElFTkSuQmCC",
    )
    exporter = PdfExporter()
    html = exporter._get_html(doc, doc.article.front)
    assert "data:image/svg+xml;base64," in html
    assert "<math" not in html
    pdf, _ = exporter.export(doc)
    assert pdf.startswith(b"%PDF-")
    assert not [record for record in caplog.records if record.levelname == "ERROR"]


def test_cleaned_html_filters_unapproved_markup():
    doc = create_mock_document()
    doc.article.body.sections[0].content_raw = """
        <table onclick="ignored"><tbody><tr><td style="color: red; position: fixed;
          background-color: url(https://example.test/); width: var(--custom);
          text-align: center">
            <ext-link xlink:href="javascript:invalid">Unsafe link</ext-link>
            <ext-link xlink:href="data:text/html,invalid">Data link</ext-link>
            <inline-graphic xlink:href="data:image/svg+xml;base64,AAAA"/>
            <inline-graphic xlink:href="data:image/png;base64,AAAA"/>
            <inline-graphic xlink:href="data:image/bmp;base64,AAAA"/>
            <inline-graphic xlink:href="data:image/tiff;base64,AAAA"/>
            <inline-graphic xlink:href="data:text/html;base64,AAAA"/>
            <math xmlns="http://www.w3.org/1998/Math/MathML" onclick="ignored">
                <mrow><mi>x</mi><script>removed-script-content</script></mrow>
            </math>
        </td></tr></tbody></table>
    """
    soup = BeautifulSoup(HtmlExporter().export(doc), "html.parser")
    assert soup.select_one("table[onclick], math[onclick], script") is None
    assert "removed-script-content" not in soup.get_text()
    assert "background-color: url(https://example.test/)" in soup.select_one("td")["style"]
    assert soup.select_one(".jats-ext-link[href]") is None
    assert [image.get("src") for image in soup.find_all("img")] == [
        "data:image/svg+xml;base64,AAAA",
        "data:image/png;base64,AAAA",
        "data:image/bmp;base64,AAAA",
        "data:image/tiff;base64,AAAA",
        None,
    ]


@pytest.mark.parametrize("exporter_class", [HtmlExporter, HtmlExporterStandalone])
def test_cleaned_html_preserves_legacy_and_math_cell_styles(exporter_class):
    doc = create_mock_document()
    doc.article.body.sections[0].content_raw = """
        <table style="_4octextparaTabelleOhneRahmen"><tbody><tr><td>Borderless</td></tr></tbody></table>
        <table style="_4octextparaTabelleKopfgrau"><tbody><tr><th>Gray heading</th></tr></tbody></table>
        <table style="#D40A11;"><tbody><tr><td>Legacy color</td></tr></tbody></table>
        <table style="position:fixed"><tbody><tr><td>Other</td></tr></tbody></table>
        <p><styled-content style="WFarbeRot">Kategorie 3</styled-content>
            <styled-content style="position:fixed">Arbitrary CSS</styled-content></p>
        <disp-formula>
            <math xmlns="http://www.w3.org/1998/Math/MathML"><mtable><mtr>
                <mtd columnalign="right" style="text-align:right;padding-right:0"><mi>x</mi></mtd>
                <mtd columnalign="left" style="text-align:left;padding-left:1em;position:fixed"><mi>y</mi></mtd>
            </mtr></mtable></math>
        </disp-formula>
    """
    soup = BeautifulSoup(exporter_class().export(doc), "html.parser")
    assert [table.get("data-style") for table in soup.find_all("table")] == [
        "_4octextparaTabelleOhneRahmen",
        "_4octextparaTabelleKopfgrau",
        "#D40A11;",
        "position:fixed",
    ]
    assert soup.select_one('mtd[columnalign="right"]')["style"] == "text-align:right;padding-right:0"
    assert soup.select_one('mtd[columnalign="left"]')["style"] == "text-align:left;padding-left:1em;position:fixed"
    assert soup.find("span", string="Kategorie 3")["style"] == "WFarbeRot"
    assert soup.find("span", string="Arbitrary CSS")["style"] == "position:fixed"


def test_html_cleaner_preserves_stylesheets_and_styles_on_allowed_elements():
    css = 'div::before { content: "&nbsp; <!DOCTYPE html>"; }'
    exporter = HtmlExporter()
    html = exporter._add_doctype(
        exporter._clean_fragment(
            f'<style media="print">{css}</style>'
        )
    )
    soup = BeautifulSoup(html, "html.parser")
    assert soup.style["media"] == "print"
    assert soup.style.string == css


@pytest.mark.parametrize("exporter_class", [HtmlExporter, HtmlExporterStandalone])
def test_cleaned_html_preserves_legacy_table_attributes_and_mathml_fallbacks(exporter_class):
    doc = create_mock_document()
    doc.article.body.sections[0].content_raw = """
        <table bgcolor="#eeeeee" xml:lang="de" specific-use="print">
            <tbody><tr><td nowrap="nowrap" bgcolor="#ffffff" xml:lang="fr">Cell</td></tr></tbody>
        </table>
        <disp-formula><math xmlns="http://www.w3.org/1998/Math/MathML"
            altimg="equation.png" altimg-width="24px" altimg-height="16px" altimg-valign="top">
            <maction actiontype="toggle" selection="2"><mi>x</mi><mi>y</mi></maction>
            <mi><mglyph src="https://example.test/glyph.png" alt="Glyph"/></mi>
        </math></disp-formula>
        <disp-formula><math xmlns="http://www.w3.org/1998/Math/MathML" altimg="javascript:invalid">
            <mi><mglyph src="data:text/html;base64,AAAA" alt="Blocked glyph"/></mi>
        </math></disp-formula>
    """
    soup = BeautifulSoup(exporter_class().export(doc), "html.parser")
    assert soup.select_one('table[bgcolor="#eeeeee"][specific-use="print"]')["xml:lang"] == "de"
    assert soup.select_one('td[nowrap][bgcolor="#ffffff"]')["xml:lang"] == "fr"

    formula, blocked_formula = soup.find_all("math")
    assert formula["altimg"] == "equation.png"
    assert [formula[attr] for attr in ("altimg-width", "altimg-height", "altimg-valign")] == ["24px", "16px", "top"]
    action = formula.select_one('maction[actiontype="toggle"][selection="2"]')
    assert [identifier.text for identifier in action.find_all("mi", recursive=False)] == ["x", "y"]
    assert formula.select_one('mglyph[alt="Glyph"]')["src"] == "https://example.test/glyph.png"
    assert not blocked_formula.has_attr("altimg")
    assert not blocked_formula.mglyph.has_attr("src")


# def test_pdf_exporter_embeds_remote_images_as_data_uris():
#     calls = []

#     def fake_downloader(url: str) -> tuple[bytes, str]:
#         calls.append(url)
#         return b"fake-bytes", "image/png"

#     exporter = PdfExporter(image_downloader=fake_downloader)
#     html_content = '<div><img src="http://plone.example.com/assets/figure.png" alt=""></div>'

#     result = exporter._embed_remote_images(html_content)

#     assert calls == ["http://plone.example.com/assets/figure.png"]
#     assert "data:image/png;base64," in result
#     assert "http://plone.example.com/assets/figure.png" not in result


# def test_pdf_exporter_leaves_html_untouched_without_downloader():
#     exporter = PdfExporter()
#     html_content = '<div><img src="http://plone.example.com/assets/figure.png" alt=""></div>'

#     result = exporter._embed_remote_images(html_content)

#     assert result == html_content


# def test_pdf_exporter_skips_image_on_download_failure():
#     def failing_downloader(url: str) -> tuple[bytes, str]:
#         raise ValueError("outside of allowed domain")

#     exporter = PdfExporter(image_downloader=failing_downloader)
#     html_content = '<div><img src="http://evil.example.com/figure.png" alt=""></div>'

#     result = exporter._embed_remote_images(html_content)

#     # Left as-is; WeasyPrint will simply fail to load this one image.
#     assert "http://evil.example.com/figure.png" in result
