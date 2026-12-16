import re
import unicodedata
from dataclasses import dataclass

import lxml.html
from lxml import etree

SKIPPED_TAGS = frozenset(
    {"head", "script", "style", "template", "noscript", "title", "svg", "iframe", "object"}
)
BLOCK_TAGS = frozenset(
    {
        "address", "article", "aside", "blockquote", "dd", "div", "dl", "dt", "fieldset",
        "figcaption", "figure", "footer", "form", "h1", "h2", "h3", "h4", "h5", "h6",
        "header", "hr", "li", "main", "nav", "ol", "p", "pre", "section", "table", "tr", "ul",
    }
)  # fmt: skip
CELL_TAGS = frozenset({"td", "th"})

# JMAP has already decoded the body, so any charset the HTML declares about itself is stale.
UTF8_PARSER = lxml.html.HTMLParser(encoding="utf-8")

DOCUMENT_END = re.compile(r"</\s*(?:body|html)\s*>", re.IGNORECASE)

ZERO_LENGTH = re.compile(r"^-?0*\.?0+(px|pt|em|rem|%|ex|ch|vh|vw)?$")


def normalize_text(text: str) -> str:
    """NFKC plus removal of invisible format characters, so rules see what a reader sees."""
    text = unicodedata.normalize("NFKC", text)
    return "".join(ch for ch in text if unicodedata.category(ch) != "Cf")


def body_text(email: dict) -> str:
    """The text that is classified and published: JMAP textBody, with HTML parts converted."""
    texts = []
    for part in email["textBody"]:
        if part["type"] == "text/plain":
            texts.append(email["bodyValues"][part["partId"]]["value"])
        elif part["type"] == "text/html":
            texts.append(html_to_text(email["bodyValues"][part["partId"]]["value"]))
    return normalize_text("\n\n".join(texts)).strip()


def html_to_text(html: str) -> str:
    if not html.strip():
        return ""
    # Browsers keep rendering content after </html>; libxml2 drops it. Some senders concatenate documents.
    html = DOCUMENT_END.sub(" ", html)
    out: list[str] = []
    _emit(lxml.html.document_fromstring(html.encode(), parser=UTF8_PARSER), out, Inherited())
    return _tidy("".join(out))


@dataclass(frozen=True)
class Inherited:
    """Hiding properties that descendants inherit but can override (unlike display or opacity)."""

    zero_font: bool = False
    invisible: bool = False

    @property
    def shows_text(self) -> bool:
        return not (self.zero_font or self.invisible)

    def apply(self, style: dict[str, str]) -> "Inherited":
        return Inherited(
            zero_font=_is_zero(style["font-size"]) if "font-size" in style else self.zero_font,
            invisible=(
                style["visibility"] in ("hidden", "collapse")
                if "visibility" in style
                else self.invisible
            ),
        )


def _emit(el: etree._Element, out: list[str], parent: Inherited) -> None:
    if isinstance(el.tag, str) and el.tag not in SKIPPED_TAGS:
        style = _parse_style(el.get("style") or "")
        if not _removes_subtree(el, style):
            inherited = parent.apply(style)
            tag = el.tag
            if tag in BLOCK_TAGS or tag == "br":
                out.append("\n")
            if tag == "li":
                out.append("- ")
            start = len(out)
            if el.text and inherited.shows_text:
                out.append(_collapse(el.text))
            for child in el:
                _emit(child, out, inherited)
            if tag == "a" and inherited.shows_text:
                href = (el.get("href") or "").strip()
                if href and not href.startswith("#") and href not in "".join(out[start:]):
                    out.append(f" <{href}>")
            if tag in CELL_TAGS:
                out.append(" ")
            if tag in BLOCK_TAGS:
                out.append("\n")
    if el.tail and parent.shows_text:
        out.append(_collapse(el.tail))


def _removes_subtree(el: etree._Element, style: dict[str, str]) -> bool:
    if el.get("hidden") is not None:
        return True
    if style.get("display") == "none" or style.get("mso-hide") == "all":
        return True
    if _is_zero(style.get("opacity")):
        return True
    clipped = style.get("overflow") == "hidden"
    return clipped and any(
        _is_zero(style.get(p)) for p in ("height", "max-height", "width", "max-width")
    )


def _parse_style(style: str) -> dict[str, str]:
    declarations = {}
    for declaration in style.lower().split(";"):
        name, _, value = declaration.partition(":")
        declarations[name.strip()] = value.replace("!important", "").strip()
    return declarations


def _is_zero(value: str | None) -> bool:
    return value is not None and bool(ZERO_LENGTH.match(value))


def _collapse(text: str) -> str:
    return re.sub(r"\s+", " ", normalize_text(text))


def _tidy(text: str) -> str:
    lines = (re.sub(r" {2,}", " ", line).strip() for line in text.split("\n"))
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()
