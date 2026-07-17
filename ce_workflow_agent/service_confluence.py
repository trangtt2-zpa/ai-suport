"""Lớp service bọc confluence_api.py — chuẩn hoá dữ liệu, chuyển storage HTML sang text thuần."""

import sys
import re
from pathlib import Path
from html import unescape
from html.parser import HTMLParser

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import confluence_api as ca  # noqa: E402  (load_env() chạy khi import)

CONFLUENCE_URL = ca.CONFLUENCE_URL


class ConfluenceError(Exception):
    pass


class _TextExtractor(HTMLParser):
    BLOCK_TAGS = {"p", "div", "li", "h1", "h2", "h3", "h4", "tr", "br"}

    def __init__(self):
        super().__init__()
        self.parts = []

    def handle_data(self, data):
        self.parts.append(data)

    def handle_starttag(self, tag, attrs):
        if tag in self.BLOCK_TAGS:
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag in self.BLOCK_TAGS:
            self.parts.append("\n")

    def text(self):
        raw = unescape("".join(self.parts))
        return re.sub(r"\n{3,}", "\n\n", raw).strip()


def _html_to_text(html_content):
    parser = _TextExtractor()
    parser.feed(html_content or "")
    return parser.text()


def search_pages(query, limit=5):
    try:
        raw = ca.search_pages(query, limit=limit)
    except ca.ConfluenceError as e:
        raise ConfluenceError(str(e)) from None
    results = []
    for r in raw.get("results", []):
        webui = r.get("_links", {}).get("webui", "")
        results.append({
            "id": r.get("id"),
            "title": r.get("title", ""),
            "url": f"{CONFLUENCE_URL}{webui}" if webui else "",
        })
    return results


def get_page_text(page_id, max_chars=6000):
    try:
        raw = ca.get_page(page_id, expand="body.storage,space")
    except ca.ConfluenceError as e:
        raise ConfluenceError(str(e)) from None
    body_html = raw.get("body", {}).get("storage", {}).get("value", "")
    webui = raw.get("_links", {}).get("webui", "")
    return {
        "id": raw.get("id"),
        "title": raw.get("title", ""),
        "space": raw.get("space", {}).get("key", ""),
        "url": f"{CONFLUENCE_URL}{webui}" if webui else "",
        "text": _html_to_text(body_html)[:max_chars],
    }
