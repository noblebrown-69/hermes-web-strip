"""Stdlib HTML-to-text extractor: no trafilatura, no extra dependencies."""
from __future__ import annotations

import re
from html.parser import HTMLParser
from typing import List


class HTMLTextExtractor(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self._chunks: List[str] = []
        self._skip = 0
        self.title = ""
        self._in_title = False

    def handle_starttag(self, tag, attrs):
        t = tag.lower()
        if t in {"script", "style", "noscript", "svg"}:
            self._skip += 1
        if t == "title":
            self._in_title = True
        if t in {"p", "br", "div", "li", "tr", "h1", "h2", "h3", "h4", "h5", "h6"}:
            self._chunks.append("\n")

    def handle_endtag(self, tag):
        t = tag.lower()
        if t in {"script", "style", "noscript", "svg"} and self._skip:
            self._skip -= 1
        if t == "title":
            self._in_title = False

    def handle_data(self, data):
        if self._skip:
            return
        text = data.strip()
        if not text:
            return
        if self._in_title and not self.title:
            self.title = text
        self._chunks.append(text + " ")

    def text(self) -> str:
        raw = "".join(self._chunks)
        raw = re.sub(r"[ \t]+", " ", raw)
        raw = re.sub(r"\n{3,}", "\n\n", raw)
        return raw.strip()


def html_to_text(body: str) -> tuple[str, str]:
    """Return (title, visible_text) from an HTML document."""
    parser = HTMLTextExtractor()
    try:
        parser.feed(body)
        parser.close()
    except Exception:
        pass
    return parser.title, parser.text()
