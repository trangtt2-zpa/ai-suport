"""GET /kb (form) + GET /kb/stream (SSE câu trả lời)."""

import json

from fastapi import APIRouter, Request, HTTPException
from fastapi.responses import StreamingResponse

from web_core import render, require_login, _render_llm_markdown
from services import assistant
from services import llm
from services.service_confluence import ConfluenceError

router = APIRouter()


def _sse(event: str, data: dict) -> str:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


def _page_refs(pages: list[dict]) -> list[dict]:
    return [{"title": p["title"], "url": p["url"], "space": p.get("space", "")} for p in pages]


def _visible_answer(raw: str) -> str:
    """Phần câu trả lời được phép hiện lúc đang stream: cắt trước SOURCES_MARKER đầy đủ nếu đã
    thấy; nếu chưa, giữ lại phần đuôi của `raw` có thể là phần đầu của marker đang được sinh dở
    (đoạn đuôi dài nhất của `raw` trùng với một đoạn đầu của marker)."""
    marker = llm.SOURCES_MARKER
    idx = raw.find(marker)
    if idx >= 0:
        return raw[:idx]
    max_overlap = min(len(marker) - 1, len(raw))
    for overlap in range(max_overlap, 0, -1):
        if raw.endswith(marker[:overlap]):
            return raw[:-overlap]
    return raw


def _title_used(title: str, used_labels) -> bool:
    if not used_labels:
        return False
    return any(label in title or title in label for label in used_labels)


def _used_pages(confluence_pages: list[dict], used_labels):
    if used_labels is None:
        return confluence_pages
    return [p for p in confluence_pages if _title_used(p["title"], used_labels)]


@router.get("/kb")
async def kb_ask(request: Request, q: str = ""):
    require_login(request)
    return render(request, "kb.html", q=q)


def _kb_stream_events(question: str):
    try:
        context_blocks, pages = assistant.gather_context(question)
    except ConfluenceError as e:  # lỗi tra Confluence không được làm treo kết nối stream
        yield _sse("error", {"message": f"Lỗi tra cứu Confluence: {e}"})
        return
    yield _sse("sources", {"pages": _page_refs(pages)})

    visible_so_far = ""
    raw = ""
    try:
        for chunk in llm.answer_question_stream(question, context_blocks):
            raw += chunk
            visible = _visible_answer(raw)
            new_text = visible[len(visible_so_far):]
            if new_text:
                yield _sse("delta", {"text": new_text})
            visible_so_far = visible
    except llm.LLMError as e:  # lỗi gọi claude -p (timeout, không đăng nhập, hết quota, ...)
        yield _sse("error", {"message": f"Lỗi hỏi đáp: {e}"})
        return

    answer_text, used_labels = llm.parse_answer(raw)
    answer_html = _render_llm_markdown(answer_text)
    final_pages = _used_pages(pages, used_labels)
    yield _sse("done", {"answer_html": answer_html, "pages": _page_refs(final_pages)})


@router.get("/kb/stream")
async def kb_stream(request: Request, q: str = ""):
    require_login(request)
    question = q.strip()
    if not question:
        raise HTTPException(status_code=400, detail="Thiếu câu hỏi")

    return StreamingResponse(
        _kb_stream_events(question),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
