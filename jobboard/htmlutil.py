"""Small HTML helpers using only the standard library."""
from __future__ import annotations

import html as _html
import json
import re
from html.parser import HTMLParser
from urllib.parse import urljoin

_BLOCK = {"p", "div", "br", "li", "ul", "ol", "h1", "h2", "h3", "h4", "h5", "h6", "tr", "section", "article"}
_SKIP = {"script", "style", "noscript", "svg", "head"}


class _Text(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self._skip = 0

    def handle_starttag(self, tag, attrs):
        if tag in _SKIP:
            self._skip += 1
        elif tag in _BLOCK:
            self.parts.append("\n")
        if tag == "li":
            self.parts.append("- ")

    def handle_endtag(self, tag):
        if tag in _SKIP and self._skip:
            self._skip -= 1
        elif tag in _BLOCK:
            self.parts.append("\n")

    def handle_data(self, data):
        if not self._skip:
            self.parts.append(data)


def html_to_text(markup: str | None) -> str:
    """Readable plain text from HTML (also unescapes Greenhouse's escaped HTML)."""
    if not markup:
        return ""
    if "&lt;" in markup and "<" not in markup:
        markup = _html.unescape(markup)
    p = _Text()
    try:
        p.feed(markup)
        p.close()
    except Exception:  # noqa: BLE001 - broken HTML: fall back to tag stripping
        return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", markup)).strip()
    text = "".join(p.parts)
    text = re.sub(r"[ \t\r\f\v]+", " ", text)
    text = re.sub(r"\n\s*\n\s*\n+", "\n\n", text)
    return "\n".join(line.strip() for line in text.splitlines()).strip()


class _Links(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.links: list[tuple[str, str]] = []
        self._href: str | None = None
        self._text: list[str] = []

    def handle_starttag(self, tag, attrs):
        if tag == "a":
            self._href = dict(attrs).get("href")
            self._text = []

    def handle_data(self, data):
        if self._href is not None:
            self._text.append(data)

    def handle_endtag(self, tag):
        if tag == "a" and self._href:
            self.links.append((self._href, " ".join("".join(self._text).split())))
            self._href = None


def extract_links(markup: str, base_url: str) -> list[tuple[str, str]]:
    p = _Links()
    try:
        p.feed(markup)
    except Exception:  # noqa: BLE001
        pass
    return [(urljoin(base_url, h), t) for h, t in p.links if h and not h.startswith(("mailto:", "tel:", "javascript:"))]


_LD = re.compile(r'<script[^>]+type=["\']application/ld\+json["\'][^>]*>(.*?)</script>', re.I | re.S)


def json_ld_objects(markup: str) -> list[dict]:
    """All JSON-LD objects on a page, with @graph and lists flattened."""
    out: list[dict] = []

    def walk(o):
        if isinstance(o, list):
            for x in o:
                walk(x)
        elif isinstance(o, dict):
            if "@graph" in o:
                walk(o["@graph"])
            out.append(o)

    for block in _LD.findall(markup or ""):
        try:
            walk(json.loads(block.strip()))
        except ValueError:
            # some sites put raw newlines inside strings
            try:
                walk(json.loads(re.sub(r"[\r\n\t]+", " ", block.strip())))
            except ValueError:
                continue
    return out


def page_title(markup: str) -> str:
    for pat in (r"<h1[^>]*>(.*?)</h1>", r"<title[^>]*>(.*?)</title>"):
        m = re.search(pat, markup or "", re.I | re.S)
        if m:
            t = html_to_text(m.group(1))
            if t:
                return t.split("|")[0].split(" - ")[0].strip()
    return ""
