"""Tra cứu Confluence, giới hạn cây con Merchant Platform (ancestor=67704481).

Dùng trực tiếp ca.search(cql) với CQL tự dựng (ancestor filter) thay vì
ca.search_pages() của confluence_api.py (chỉ hỗ trợ space in (...)) — không
sửa confluence_api.py dùng chung với ce_workflow_agent.
"""

import re
import sys
import time
from html.parser import HTMLParser

from app_paths import REPO_ROOT

sys.path.insert(0, str(REPO_ROOT / "packages" / "ce_clients"))
import confluence_api as ca  # noqa: E402

MERCHANT_ANCESTOR_PAGE_ID = 67704481

_CACHE_TTL = 2 * 3600
_search_cache: dict[str, tuple[float, list[dict]]] = {}
_page_cache: dict[str, tuple[float, str]] = {}


class ConfluenceError(Exception):
    pass


_STOPWORDS = {
    "là", "và", "của", "cho", "với", "trong", "khi", "nào", "gì", "như", "thế",
    "một", "có", "được", "qua", "này", "do", "đến", "theo", "trên", "sau", "trước",
    "the", "is", "are", "the", "a", "an", "of", "to", "in", "on", "for", "and", "or",
    "what", "how", "when", "where", "does", "do", "did",
}


def _tokenize(text: str) -> list[str]:
    # giữ dấu tiếng Việt và gạch nối để không tách rời tên service dạng "owl-freeze-balance"
    return re.findall(r"[a-zA-ZÀ-ỹ0-9]+(?:-[a-zA-ZÀ-ỹ0-9]+)*", text.lower())


def extract_keywords(question: str, max_terms: int = 4) -> list[str]:
    tokens = _tokenize(question)
    technical = [t for t in tokens if ("-" in t or any(c.isdigit() for c in t)) and t not in _STOPWORDS]
    plain = [t for t in tokens if t not in _STOPWORDS and len(t) > 2 and t not in technical]
    ordered = technical + plain
    seen = set()
    result = []
    for t in ordered:
        if t in seen:
            continue
        seen.add(t)
        result.append(t)
        if len(result) >= max_terms:
            break
    return result


class _TextExtractor(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts: list[str] = []

    def handle_data(self, data):
        self.parts.append(data)


def _html_to_text(html: str) -> str:
    extractor = _TextExtractor()
    extractor.feed(html)
    text = " ".join(extractor.parts)
    return re.sub(r"\s+", " ", text).strip()


def search_pages(query: str, limit: int = 5) -> list[dict]:
    cache_key = f"{query}|{limit}"
    cached = _search_cache.get(cache_key)
    if cached and time.time() - cached[0] < _CACHE_TTL:
        return cached[1]

    escaped = query.replace('"', '\\"')
    cql = f'type = page AND text ~ "{escaped}" AND ancestor = {MERCHANT_ANCESTOR_PAGE_ID}'
    try:
        data = ca.search(cql, limit=limit)
    except ca.ConfluenceError as exc:
        raise ConfluenceError(str(exc)) from exc

    pages = []
    for item in data.get("results", []):
        page_id = item.get("id")
        title = item.get("title", "")
        webui = item.get("_links", {}).get("webui", "")
        url = f"{ca.CONFLUENCE_URL}{webui}" if webui else ""
        pages.append({"id": page_id, "title": title, "url": url})

    _search_cache[cache_key] = (time.time(), pages)
    return pages


def get_page_text(page_id: str, max_chars: int = 6000) -> str:
    cached = _page_cache.get(page_id)
    if cached and time.time() - cached[0] < _CACHE_TTL:
        return cached[1]

    try:
        data = ca.get_page(page_id, expand="body.storage,space")
    except ca.ConfluenceError as exc:
        raise ConfluenceError(str(exc)) from exc

    html = data.get("body", {}).get("storage", {}).get("value", "")
    text = _html_to_text(html)[:max_chars]

    _page_cache[page_id] = (time.time(), text)
    return text
