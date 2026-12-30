"""Sanitizer policy for the HTML emitted by the JATS stylesheets."""

import re

from nh3 import Cleaner

_HTML_TAGS = set(
    """
    a aside b blockquote br caption col colgroup dd div dl dt h1 h2 h3 h4 h5 h6
    i img li nav ol p span style sub sup table tbody td tfoot th thead tr ul
""".split()
)

# Presentation and content vocabulary from the bundled MathML 3 schemas.
_MATH_TAGS = set(
    """
    math semantics annotation annotation-xml
    maction maligngroup malignmark menclose merror mfenced mfrac mglyph mi mlabeledtr mlongdiv
    mmultiscripts mn mo mover mpadded mphantom mprescripts mroot mrow ms mscarries
    mscarry msgroup msline mspace msqrt msrow mstack mstyle msub msubsup msup mtable
    mtd mtext mtr munder munderover none
    abs and apply approx arccos arccosh arccot arccoth arccsc arccsch arcsec arcsech
    arcsin arcsinh arctan arctanh arg bind bvar card cartesianproduct cbytes ceiling
    cerror ci cn codomain complexes compose condition conjugate cos cosh cot coth
    cs csc csch csymbol curl declare degree determinant diff divergence divide
    domain domainofapplication emptyset eq equivalent eulergamma exists exp
    exponentiale factorial factorof false floor fn forall gcd geq grad gt ident
    image imaginary imaginaryi implies in infinity int integers intersect interval inverse
    lambda laplacian lcm leq limit list ln log logbase lowlimit lt matrix matrixrow
    max mean median min minus mode moment momentabout naturalnumbers neq not
    notanumber notin notprsubset notsubset or otherwise outerproduct partialdiff pi
    piece piecewise plus power primes product prsubset quotient rationals real reals
    reln rem root scalarproduct sdev sec sech selector sep set setdiff sin sinh
    subset sum tan tanh tendsto times transpose true union uplimit variance vector
    vectorproduct xor
""".split()
)

_MATH_ATTRIBUTES: set[str] = set(
    """
    accent accentunder align alignmentscope alt alttext background base bevelled cd
    cdgroup charalign charspacing close closure color columnalign columnlines
    columnspacing columnspan columnwidth crossout decimalpoint denomalign depth dir
    display displaystyle edge equalcolumns equalrows fence fontfamily fontsize
    fontstyle fontweight form frame framespacing groupalign height href indentalign
    indentalignfirst indentalignlast indentshift indentshiftfirst indentshiftlast
    indenttarget index infixlinebreakstyle largeop leftoverhang length linebreak
    linebreakmultchar linebreakstyle lineleading linethickness location longdivstyle
    lquote lspace mathbackground mathcolor mathsize mathvariant maxsize maxwidth
    mediummathspace minlabelspacing minsize mode movablelimits mslinethickness name
    nargs notation numalign occurrence open order overflow position rightoverhang
    rowalign rowlines rowspacing rowspan rquote rspace scope scriptlevel scriptminsize
    scriptsizemultiplier separator separators shift side stackalign stretchy style
    subscriptshift superscriptshift symmetric thickmathspace thinmathspace type
    valign verythickmathspace verythinmathspace veryverythickmathspace
    veryverythinmathspace voffset width xref
""".split()
)

_TABLE_PARTS = {"table", "caption", "col", "colgroup", "thead", "tbody", "tfoot", "tr", "td", "th"}
_TABLE_ATTRIBUTES = {
    "align",
    "bgcolor",
    "char",
    "charoff",
    "data-style",
    "height",
    "style",
    "valign",
    "width",
    "xml:lang",
}
_CELL_ATTRIBUTES = {"abbr", "axis", "colspan", "headers", "nowrap", "rowspan", "scope"}
_ATTRIBUTES: dict[str, set[str]] = {
    "*": {"class", "id", "lang", "dir", "title"},
    "a": {"aria-label", "href"},
    "div": {
        "aria-level",
        "aria-labelledby",
        "data-content-type",
        "data-hint-level",
        "data-list-level",
        "data-list-type",
        "data-meta-field",
        "data-sec-type",
    },
    "img": {"alt", "height", "src", "width"},
    "nav": {"aria-label"},
    "ol": {"start", "style"},
    "p": {"aria-level", "data-content-type"},
    "span": {"data-content-type", "data-style-type", "data-toc-level", "style"},
    "style": {"media", "type"},
    "ul": {"style"},
}
_MATH_TAGS.add("share")
_ATTRIBUTES.update(dict.fromkeys(_MATH_TAGS, _MATH_ATTRIBUTES))
_ATTRIBUTES["share"] = _MATH_ATTRIBUTES | {"src"}
_ATTRIBUTES.update(dict.fromkeys(_TABLE_PARTS, _TABLE_ATTRIBUTES))
_ATTRIBUTES["annotation"] = _MATH_ATTRIBUTES | {"encoding"}
_ATTRIBUTES["maction"] = _MATH_ATTRIBUTES | {"actiontype", "selection"}
_ATTRIBUTES["math"] = _MATH_ATTRIBUTES | {"altimg", "altimg-width", "altimg-height", "altimg-valign"}
_ATTRIBUTES["mglyph"] = _MATH_ATTRIBUTES | {"src"}
_ATTRIBUTES["col"] = _ATTRIBUTES["colgroup"] = _TABLE_ATTRIBUTES | {"span"}
_ATTRIBUTES["table"] = _TABLE_ATTRIBUTES | {
    "border",
    "cellpadding",
    "cellspacing",
    "frame",
    "rules",
    "specific-use",
    "summary",
}
_ATTRIBUTES["td"] = _ATTRIBUTES["th"] = _TABLE_ATTRIBUTES | _CELL_ATTRIBUTES

_URL_WHITESPACE = str.maketrans("", "", "\t\n\r")
_URL_EDGE_WHITESPACE = "".join(map(chr, range(33)))
_URL_SCHEME = re.compile(r"[A-Za-z][A-Za-z0-9+.-]*:")
_DATA_IMAGE = re.compile(
    r"data:image/(?:avif|bmp|gif|jpeg|png|svg\+xml|tiff|webp);base64,[a-z0-9+/]+={0,2}",
    re.IGNORECASE | re.ASCII,
)
_MATH_IMAGE_ATTRIBUTES = {("math", "altimg"), ("mglyph", "src")}


def _filter_attribute(tag: str, attribute: str, value: str) -> str | None:
    if attribute in {"href", "src", "altimg"}:
        normalized = value.translate(_URL_WHITESPACE).strip(_URL_EDGE_WHITESPACE)
        math_image = (tag, attribute) in _MATH_IMAGE_ATTRIBUTES
        if normalized.lower().startswith("data:"):
            if (math_image or (tag, attribute) == ("img", "src")) and _DATA_IMAGE.fullmatch(normalized):
                return normalized
            return None
        if math_image:
            # nh3 checks src, but MathML's altimg needs its own scheme check.
            scheme = _URL_SCHEME.match(normalized)
            if scheme and scheme[0].lower() not in {"http:", "https:"}:
                return None

    return value


HTML_CLEANER = Cleaner(
    tags=_HTML_TAGS | _MATH_TAGS,
    clean_content_tags={"script", "iframe", "object", "embed", "template", "svg"},
    attributes=_ATTRIBUTES,
    tag_attribute_values={
        "a": {"target": {"xrefwindow"}},
        "annotation-xml": {"encoding": {"MathML-Content", "MathML-Presentation", "application/mathml+xml"}},
        "div": {"role": {"figure", "heading"}, "tabindex": {"0"}},
        "math": {"xmlns": {"http://www.w3.org/1998/Math/MathML"}},
        "ol": {"role": {"list"}},
        "p": {"role": {"heading"}},
        "span": {"aria-hidden": {"true"}},
        "ul": {"role": {"list"}},
    },
    attribute_filter=_filter_attribute,
    link_rel="noopener noreferrer",
    url_schemes={"http", "https", "mailto", "data", "tel"},
)
