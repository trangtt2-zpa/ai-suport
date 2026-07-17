"""Điều phối Domain Knowledge Assistant: KB local (Tier 1) + Confluence (Tier 2 escalation).

Chỉ escalate sang Confluence khi KB local không có section nào khớp tiêu đề —
tránh gọi Confluence tốn thời gian khi KB local đã có section liên quan trực tiếp.
"""

import service_kb as kbsvc
import service_confluence as csvc

CONFLUENCE_PAGES_TO_FETCH = 2


def gather_context(question):
    sections = kbsvc.search_relevant(question)

    context_blocks = [
        {"label": f"KB local — {s['title']}", "body": s["body"], "url": None}
        for s in sections
    ]

    confluence_pages = []
    if not kbsvc.has_title_match(question):
        keywords = " ".join(kbsvc.extract_keywords(question)) or question
        try:
            hits = csvc.search_pages(keywords, limit=3)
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

    return context_blocks, sections, confluence_pages
