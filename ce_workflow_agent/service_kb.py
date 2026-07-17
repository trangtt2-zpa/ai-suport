"""Đọc KB local (kb-customer-experience.md) và tìm section liên quan tới câu hỏi.

Không dùng vector DB / embeddings vì KB chỉ ~400 dòng — keyword overlap đơn giản
theo section (chia theo heading "## ") là đủ chính xác cho quy mô này.
"""

import os
import re
from pathlib import Path

DEFAULT_KB_PATH = Path.home() / ".claude" / "skills" / "ce-knowledge-base" / "references" / "kb-customer-experience.md"
KB_PATH = Path(os.getenv("KB_PATH", str(DEFAULT_KB_PATH)))

_STOPWORDS = {
    "là", "gì", "của", "và", "cho", "các", "một", "trong", "có", "được", "để",
    "khi", "này", "những", "với", "hay", "hoặc", "như", "thế", "nào", "sao",
    "the", "a", "an", "is", "are", "of", "for", "what", "how", "do", "does",
}


def load_kb():
    if not KB_PATH.exists():
        return ""
    return KB_PATH.read_text(encoding="utf-8")


def split_sections(text):
    """Chia KB thành các section theo heading cấp 2 (## ...)."""
    sections = []
    title, lines = None, []
    for line in text.splitlines():
        m = re.match(r"^##\s+(.*)", line)
        if m:
            if title is not None:
                sections.append({"title": title, "body": "\n".join(lines).strip()})
            title, lines = m.group(1).strip(), []
        else:
            lines.append(line)
    if title is not None:
        sections.append({"title": title, "body": "\n".join(lines).strip()})
    return sections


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


def search_relevant_scored(question, top_k=4):
    """Tìm top_k section liên quan nhất, kèm điểm overlap (để đánh giá độ tin cậy)."""
    text = load_kb()
    if not text:
        return []
    sections = split_sections(text)
    q_tokens = set(_tokenize(question))
    if not q_tokens:
        return [(0, s) for s in sections[:top_k]]

    scored = []
    for sec in sections:
        body_tokens = _tokenize(sec["body"])
        title_tokens = set(_tokenize(sec["title"]))
        body_overlap = min(sum(1 for t in body_tokens if t in q_tokens), 3)  # cap để section to không luôn thắng
        title_overlap = 3 * len(title_tokens & q_tokens)  # khớp tiêu đề là tín hiệu chính
        scored.append((title_overlap + body_overlap, sec))

    scored.sort(key=lambda x: x[0], reverse=True)
    return scored[:top_k]


def search_relevant(question, top_k=4):
    """Tìm top_k section liên quan nhất tới câu hỏi bằng keyword overlap."""
    scored = search_relevant_scored(question, top_k)
    top = [s for score, s in scored if score > 0]
    return top if top else [s for _, s in scored]


def has_title_match(question):
    """True nếu có ít nhất 1 section mà tiêu đề chứa từ khóa trùng câu hỏi.

    Dùng làm tín hiệu quyết định escalate sang Confluence — rõ ràng hơn so với
    ngưỡng điểm số (điểm overlap theo body dễ bị lệch bởi section quá dài).
    """
    text = load_kb()
    if not text:
        return False
    sections = split_sections(text)
    q_tokens = set(_tokenize(question))
    if not q_tokens:
        return True
    return any(set(_tokenize(sec["title"])) & q_tokens for sec in sections)
