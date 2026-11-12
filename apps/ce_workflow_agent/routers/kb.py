"""CE Knowledge: hỏi đáp từ Confluence (/kb)."""
from fastapi import APIRouter
import json
from fastapi import Request, Depends, HTTPException
from fastapi.responses import StreamingResponse
from services import assistant
from services import llm
from web_core import (
    _render_llm_markdown,
    _title_used,
    render,
    require_login,
)
router = APIRouter()


def _used_pages(confluence_pages, used_labels):
    if used_labels is None:
        # Model không tuân thủ format khai báo nguồn -> fallback hiển thị hết để không mất thông tin
        return confluence_pages
    return [p for p in confluence_pages if _title_used(p["title"], used_labels)]

@router.get("/kb")
async def kb_ask(request: Request, q: str = "", user: str = Depends(require_login)):
    """Chỉ trả trang; câu trả lời do JS trong kb.html lấy qua /kb/stream (streaming) để người
    dùng thấy danh sách nguồn và chữ đầu tiên sau vài giây thay vì chờ cả câu trả lời (~20s)."""
    return render(request, "kb.html", section="kb", q=q.strip())

def _sse(event, data):
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"

def _page_refs(pages):
    return [{"title": p["title"], "url": p["url"], "space": p.get("space", "")} for p in pages]

def _visible_answer(raw):
    """Phần câu trả lời được phép hiện lúc đang stream: cắt trước SOURCES_MARKER; khi chưa thấy
    marker thì giữ lại vài ký tự cuối (có thể là đầu của marker đang được sinh dở)."""
    idx = raw.find(llm.SOURCES_MARKER)
    if idx >= 0:
        return raw[:idx]
    return raw[:max(0, len(raw) - (len(llm.SOURCES_MARKER) - 1))]

def _kb_stream_events(question):
    """Sinh các event SSE cho /kb/stream: "sources" (trang Confluence tìm được, gửi ngay sau
    khi tra Confluence xong), nhiều "delta" (đoạn chữ của câu trả lời), cuối cùng "done" (câu
    trả lời đã render HTML + chỉ các trang model thực sự dùng) hoặc "error"."""
    try:
        context_blocks, confluence_pages = assistant.gather_context(question)
    except Exception as e:  # lỗi tra Confluence không được làm treo kết nối stream
        yield _sse("error", {"message": f"Lỗi tra cứu Confluence: {e}"})
        return
    yield _sse("sources", {"pages": _page_refs(confluence_pages)})

    raw = ""
    sent = 0
    try:
        for chunk in llm.answer_question_stream(question, context_blocks):
            raw += chunk
            visible = _visible_answer(raw)
            if len(visible) > sent:
                yield _sse("delta", {"text": visible[sent:]})
                sent = len(visible)
    except llm.LLMError as e:
        yield _sse("error", {"message": f"Lỗi hỏi đáp: {e}"})
        return

    answer, used_labels = llm.parse_answer(raw)
    yield _sse("done", {
        "answer_html": _render_llm_markdown(answer),
        "pages": _page_refs(_used_pages(confluence_pages, used_labels)),
    })

@router.get("/kb/stream")
async def kb_stream(q: str = "", user: str = Depends(require_login)):
    question = q.strip()
    if not question:
        raise HTTPException(status_code=400, detail="Thiếu câu hỏi")
    return StreamingResponse(
        _kb_stream_events(question), media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
