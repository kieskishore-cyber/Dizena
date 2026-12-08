"""Safe HTML inspection — never executes scripts."""
from __future__ import annotations

import re
from html.parser import HTMLParser
from typing import Any, Dict, List, Optional, Set


SCRIPT_STYLE = re.compile(
    r"<\s*(script|style|iframe|object|embed|link|meta)[^>]*>.*?<\s*/\s*\1\s*>",
    re.I | re.S,
)
TAG_STRIP = re.compile(r"<[^>]+>")
COLOUR_RE = re.compile(
    r"#(?:[0-9a-fA-F]{3,8})\b|rgba?\(\s*\d+\s*,\s*\d+\s*,\s*\d+(?:\s*,\s*[\d.]+)?\s*\)",
    re.I,
)
FONT_RE = re.compile(
    r"font-family\s*:\s*([^;}\"']+)",
    re.I,
)


class _Inspector(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.headings: List[Dict[str, str]] = []
        self.nav_links: List[str] = []
        self.images: List[Dict[str, str]] = []
        self.sections: List[str] = []
        self.colours: Set[str] = set()
        self.fonts: Set[str] = set()
        self.title: str = ""
        self._in_title = False
        self._in_nav = False
        self._current_heading: Optional[str] = None
        self._heading_buf: List[str] = []
        self._skip_depth = 0
        self._in_a = False
        self._a_href = ""
        self._a_buf: List[str] = []

    def handle_starttag(self, tag: str, attrs: List[tuple]) -> None:
        ad = {k.lower(): (v or "") for k, v in attrs}
        t = tag.lower()
        if t in ("script", "style", "iframe", "object", "embed", "noscript"):
            self._skip_depth += 1
            return
        if self._skip_depth:
            return
        if t == "title":
            self._in_title = True
        if t == "nav":
            self._in_nav = True
        if t in ("h1", "h2", "h3", "h4", "h5", "h6"):
            self._current_heading = t
            self._heading_buf = []
        if t in ("section", "article", "main", "header", "footer", "aside"):
            self.sections.append(t)
        if t == "a":
            self._in_a = True
            self._a_href = ad.get("href", "")
            self._a_buf = []
            if ad.get("aria-label"):
                self._a_buf.append(ad["aria-label"])
        if t == "img":
            self.images.append(
                {
                    "src": ad.get("src", "")[:500],
                    "alt": ad.get("alt", "")[:200],
                }
            )
        style = ad.get("style", "")
        if style:
            self.colours.update(COLOUR_RE.findall(style)[:20])
            for m in FONT_RE.findall(style):
                self.fonts.add(m.strip().strip("'\"")[:80])
        if t == "link" and "stylesheet" in ad.get("rel", "").lower():
            pass  # never fetch linked CSS for execution; colours only from inline/html

    def handle_endtag(self, tag: str) -> None:
        t = tag.lower()
        if t in ("script", "style", "iframe", "object", "embed", "noscript"):
            if self._skip_depth:
                self._skip_depth -= 1
            return
        if self._skip_depth:
            return
        if t == "title":
            self._in_title = False
        if t == "nav":
            self._in_nav = False
        if t == "a" and self._in_a:
            label = " ".join(self._a_buf).strip() or self._a_href
            if self._in_nav and label:
                self.nav_links.append(label[:200])
            self._in_a = False
            self._a_href = ""
            self._a_buf = []
        if t in ("h1", "h2", "h3", "h4", "h5", "h6") and self._current_heading:
            text = " ".join(self._heading_buf).strip()
            if text:
                self.headings.append({"tag": t, "text": text[:300]})
            self._current_heading = None
            self._heading_buf = []

    def handle_data(self, data: str) -> None:
        if self._skip_depth:
            return
        if self._in_title:
            self.title += data
        if self._current_heading is not None:
            self._heading_buf.append(data.strip())
        if self._in_a and data.strip():
            self._a_buf.append(data.strip())


def sanitize_html_source(html: str) -> str:
    """Remove executable blocks; keep markup for structural parse only."""
    cleaned = SCRIPT_STYLE.sub("", html or "")
    # Strip event handlers
    cleaned = re.sub(r"\son\w+\s*=\s*(['\"]).*?\1", "", cleaned, flags=re.I | re.S)
    cleaned = re.sub(r"\son\w+\s*=\s*[^\s>]+", "", cleaned, flags=re.I)
    cleaned = re.sub(r"javascript:", "", cleaned, flags=re.I)
    return cleaned


def inspect_html(html: str, *, source_name: str = "upload") -> Dict[str, Any]:
    cleaned = sanitize_html_source(html)
    # Collect colours/fonts from full cleaned source
    colours = list(dict.fromkeys(COLOUR_RE.findall(cleaned)))[:24]
    fonts = list(dict.fromkeys(m.strip().strip("'\"") for m in FONT_RE.findall(cleaned)))[:12]

    parser = _Inspector()
    try:
        parser.feed(cleaned)
        parser.close()
    except Exception:
        # Tolerant parse — return partial results
        pass

    all_colours = list(dict.fromkeys(colours + list(parser.colours)))[:24]
    all_fonts = list(dict.fromkeys(fonts + list(parser.fonts)))[:12]

    patterns: List[str] = []
    tags = {h["tag"] for h in parser.headings}
    if "h1" in tags:
        patterns.append("Primary page heading present")
    if parser.nav_links:
        patterns.append("Navigation links detected")
    if parser.images:
        patterns.append(f"{len(parser.images)} image reference(s)")
    if parser.sections:
        patterns.append("Semantic sectioning elements present")

    return {
        "kind": "html",
        "source": source_name,
        "title": (parser.title or "").strip()[:300],
        "headings": parser.headings[:40],
        "sections": list(dict.fromkeys(parser.sections))[:30],
        "navigation": parser.nav_links[:30],
        "colours": all_colours,
        "typography": all_fonts,
        "images": parser.images[:40],
        "patterns": patterns,
        "scripts_removed": True,
        "executed": False,
        "observations": {
            "heading_count": len(parser.headings),
            "image_count": len(parser.images),
            "nav_link_count": len(parser.nav_links),
        },
        # Explicit separation — no invented recommendations here
        "interpretations": [],
        "recommendations": [],
    }
