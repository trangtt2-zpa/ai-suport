"""Phần dùng chung của web app: Jinja templates, render, flash, require_login và helper dùng chung giữa các router."""
import markdown
from pathlib import Path
from fastapi import Request
from fastapi.templating import Jinja2Templates
from services import llm


BASE_DIR = Path(__file__).resolve().parent

templates = Jinja2Templates(directory=str(BASE_DIR / "templates"))

STATUS_LABEL = {"p": "✅ Pass", "f": "❌ Fail", "b": "⚠️ Blocked", "n": "⬜ Not Run"}

templates.env.filters["status_label"] = lambda s: STATUS_LABEL.get(s, s)

def _static_version(name):
    """Mtime của file static, gắn vào link CSS/JS (`?v=`) để trình duyệt tải lại khi file đổi —
    không có tham số này trình duyệt giữ bản style.css cũ trong cache (gặp 2026-10-05)."""
    try:
        return int((BASE_DIR / "static" / name).stat().st_mtime)
    except OSError:
        return 0

templates.env.globals["static_version"] = _static_version

class NotAuthenticated(Exception):
    pass

def require_login(request: Request) -> str:
    user = request.session.get("user")
    if not user:
        raise NotAuthenticated()
    return user

def flash(request: Request, message: str, category: str = "success"):
    flashes = request.session.get("_flashes", [])
    flashes.append({"category": category, "message": message})
    request.session["_flashes"] = flashes

def pop_flashes(request: Request):
    flashes = request.session.get("_flashes", [])
    request.session["_flashes"] = []
    return flashes

def render(request: Request, name: str, **ctx):
    ctx.setdefault("flashes", pop_flashes(request))
    ctx.setdefault("user", request.session.get("user"))
    ctx.setdefault("section", "testlink")
    return templates.TemplateResponse(request, name, ctx)

def _title_used(title, used_labels):
    """So khớp lỏng: model có thể không copy y hệt label (bỏ tiền tố, thêm url...),
    nên chỉ cần tiêu đề xuất hiện như substring trong 1 trong các label đã khai báo."""
    title_l = title.lower()
    return any(title_l in lbl.lower() for lbl in used_labels)

def _render_llm_markdown(text):
    """Render markdown do LLM sinh ra. Chuẩn hoá trước để danh sách liền sau 1 đoạn văn (không
    có dòng trống, kiểu GFM) vẫn thành <ul>/<ol> thay vì chữ thường — xem
    llm.normalize_markdown_lists()."""
    return markdown.markdown(llm.normalize_markdown_lists(text), extensions=["nl2br", "sane_lists", "fenced_code"])
