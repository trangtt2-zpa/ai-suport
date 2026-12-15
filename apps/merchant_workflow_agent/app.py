"""Merchant Ops Agent — giao diện web cho team Merchant Operation: trợ lý tri thức AI."""

import os

from fastapi import FastAPI, Request, Form
from fastapi.responses import RedirectResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.sessions import SessionMiddleware

from app_paths import APP_DIR
from web_core import render, flash, NotAuthenticated
from routers.kb import router as kb_router

WEB_USER = os.getenv("WEB_USER", "admin")
WEB_PASSWORD = os.getenv("WEB_PASSWORD", "")
WEB_SECRET_KEY = os.getenv("WEB_SECRET_KEY", "")

if not WEB_PASSWORD:
    raise RuntimeError(
        "WEB_PASSWORD chưa được set. Thêm WEB_USER / WEB_PASSWORD / WEB_SECRET_KEY vào file .env ở project root."
    )
if not WEB_SECRET_KEY:
    raise RuntimeError("WEB_SECRET_KEY chưa được set. Thêm 1 chuỗi ngẫu nhiên bất kỳ vào .env.")

app = FastAPI(title="Merchant Ops Agent")
app.add_middleware(SessionMiddleware, secret_key=WEB_SECRET_KEY, session_cookie="mo_workflow_session")
app.mount("/static", StaticFiles(directory=str(APP_DIR / "static")), name="static")


def _safe_next(next_url, fallback):
    """Chỉ cho phép `next` là đường dẫn cùng gốc (bắt đầu bằng "/" và không phải "//..." —
    dạng protocol-relative mà trình duyệt vẫn hiểu là domain khác); nếu không, trả về fallback
    để tránh open redirect qua tham số `next`."""
    if next_url and next_url.startswith("/") and not next_url.startswith("//"):
        return next_url
    return fallback


@app.exception_handler(NotAuthenticated)
async def auth_exception_handler(request: Request, exc: NotAuthenticated):
    return RedirectResponse(url=f"/login?next={_safe_next(request.url.path, '/kb')}", status_code=302)


app.include_router(kb_router)


@app.get("/")
async def root():
    return RedirectResponse(url="/kb", status_code=302)


@app.get("/login")
async def login_form(request: Request, next: str = "/kb"):
    safe_next = _safe_next(next, "/kb")
    if request.session.get("user"):
        return RedirectResponse(url=safe_next, status_code=302)
    return render(request, "login.html", next=safe_next)


@app.post("/login")
async def login_submit(request: Request, username: str = Form(...), password: str = Form(...), next: str = Form("/kb")):
    safe_next = _safe_next(next, "/kb")
    if username == WEB_USER and password == WEB_PASSWORD:
        request.session["user"] = username
        return RedirectResponse(url=safe_next, status_code=302)
    flash(request, "Sai tài khoản hoặc mật khẩu.", "error")
    return RedirectResponse(url=f"/login?next={safe_next}", status_code=302)


@app.get("/logout")
async def logout(request: Request):
    request.session.clear()
    return RedirectResponse(url="/login", status_code=302)
