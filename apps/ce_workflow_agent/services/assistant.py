"""Điều phối Domain Knowledge Assistant: Confluence là nguồn kiến thức CE duy nhất.

Trước đây có thêm KB local làm Tier 1 (đọc từ cùng nội dung Confluence, chỉ escalate
khi không khớp tiêu đề). Đã bỏ để tránh 2 nguồn lệch nhau — search_pages/get_page_text
tự cache TTL nên không tốn round-trip API cho câu hỏi lặp lại.
"""

from services import service_confluence as csvc

CONFLUENCE_PAGES_TO_FETCH = 3


def gather_context(question):
    keywords = " ".join(csvc.extract_keywords(question)) or question

    context_blocks = []
    confluence_pages = []
    try:
        hits = csvc.search_pages(keywords, limit=5)
    except csvc.ConfluenceError:
        hits = []
    for h in hits[:CONFLUENCE_PAGES_TO_FETCH]:
        try:
            page = csvc.get_page_text(h["id"])
        except csvc.ConfluenceError:
            continue
        confluence_pages.append(page)
        context_blocks.append({
            "label": f"Confluence — {page['title']}",
            "body": page["text"],
            "url": page["url"],
        })

    return context_blocks, confluence_pages
