"""Lớp service bọc confluence_api.py — chuẩn hoá dữ liệu, chuyển storage HTML sang text thuần.

Confluence là nguồn kiến thức CE duy nhất (không còn KB local) — search_pages/get_page_text
có cache TTL trong bộ nhớ process để câu hỏi lặp lại không phải gọi API mỗi lần.
"""

import sys
import re
import time
from pathlib import Path
from html import unescape
from html.parser import HTMLParser

sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent / "packages" / "ce_clients"))
import confluence_api as ca  # noqa: E402  (load_env() chạy khi import)

CONFLUENCE_URL = ca.CONFLUENCE_URL

_CACHE_TTL = 2 * 3600  # 2 giờ — đủ mới với nội dung Confluence, đỡ tốn round-trip API
_search_cache = {}  # (query, limit) -> (timestamp, results)
_page_cache = {}  # page_id -> (timestamp, page)
_meta_cache = {}  # page_id -> (timestamp, iso_when str hoặc None)


class ConfluenceError(Exception):
    pass


_STOPWORDS = {
    "là", "gì", "của", "và", "cho", "các", "một", "trong", "có", "được", "để",
    "khi", "này", "những", "với", "hay", "hoặc", "như", "thế", "nào", "sao",
    "the", "a", "an", "is", "are", "of", "for", "what", "how", "do", "does",
}


def _tokenize(s):
    # giữ nguyên gạch nối để không tách rời tên service dạng "owl-freeze-balance"
    words = re.findall(r"[a-zA-ZÀ-ỹ0-9]+(?:-[a-zA-ZÀ-ỹ0-9]+)*", s.lower())
    return [w for w in words if w not in _STOPWORDS and len(w) > 1]


def extract_keywords(question, max_terms=4):
    """Trích từ khóa chính từ câu hỏi (bỏ stopword, giữ thứ tự, không trùng).

    Dùng để build query cho Confluence CQL search — gửi nguyên cả câu hỏi dài
    làm phrase search thường ra 0 kết quả. Ưu tiên từ khóa kỹ thuật (ASCII hoặc
    có gạch nối, vd "owl-freeze-balance") lên trước vì thường khớp đúng tên
    service/tiêu đề trang Confluence hơn từ tiếng Việt chung chung.
    """
    seen = []
    for t in _tokenize(question):
        if t not in seen:
            seen.append(t)

    def is_technical(t):
        return "-" in t or t.isascii()

    technical = [t for t in seen if is_technical(t)]
    other = [t for t in seen if not is_technical(t)]
    return (technical + other)[:max_terms]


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
    cache_key = (query, limit)
    now = time.time()
    cached = _search_cache.get(cache_key)
    if cached and now - cached[0] < _CACHE_TTL:
        return cached[1]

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
    _search_cache[cache_key] = (now, results)
    return results


def get_page_text(page_id, max_chars=6000):
    now = time.time()
    cached = _page_cache.get(page_id)
    if cached and now - cached[0] < _CACHE_TTL:
        return cached[1]

    try:
        raw = ca.get_page(page_id, expand="body.storage,space")
    except ca.ConfluenceError as e:
        raise ConfluenceError(str(e)) from None
    body_html = raw.get("body", {}).get("storage", {}).get("value", "")
    webui = raw.get("_links", {}).get("webui", "")
    page = {
        "id": raw.get("id"),
        "title": raw.get("title", ""),
        "space": raw.get("space", {}).get("key", ""),
        "url": f"{CONFLUENCE_URL}{webui}" if webui else "",
        "text": _html_to_text(body_html)[:max_chars],
    }
    _page_cache[page_id] = (now, page)
    return page


def get_page_last_modified(page_id):
    """Trả về ISO datetime string (server Confluence) của lần sửa cuối trang, dùng để so
    sánh với ngày sửa cuối của doc curated tương ứng — cảnh báo khi Confluence mới hơn
    (xem badge "có thể đã lỗi thời" ở feature_detail). None nếu Confluence không trả version."""
    now = time.time()
    cached = _meta_cache.get(page_id)
    if cached and now - cached[0] < _CACHE_TTL:
        return cached[1]

    try:
        raw = ca.get_page(page_id, expand="version")
    except ca.ConfluenceError as e:
        raise ConfluenceError(str(e)) from None
    when = raw.get("version", {}).get("when")
    _meta_cache[page_id] = (now, when)
    return when
