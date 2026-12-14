"""Gom ngữ cảnh Confluence (cây Merchant Platform) cho câu hỏi của user."""

from services import service_confluence as csvc

CONFLUENCE_PAGES_TO_FETCH = 3


def gather_context(question: str):
    keywords = csvc.extract_keywords(question)
    query = " ".join(keywords) if keywords else question
    pages = csvc.search_pages(query, limit=CONFLUENCE_PAGES_TO_FETCH)[:CONFLUENCE_PAGES_TO_FETCH]

    context_blocks = []
    for page in pages:
        body = csvc.get_page_text(page["id"])
        context_blocks.append({
            "label": f"Confluence — {page['title']}",
            "body": body,
            "url": page["url"],
        })

    return context_blocks, pages
