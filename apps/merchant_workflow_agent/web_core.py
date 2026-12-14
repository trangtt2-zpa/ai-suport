"""Jinja templates, render helper, flash messages, auth guard — dùng chung mọi router."""

import os
import time

from fastapi import Request
from fastapi.templating import Jinja2Templates

from app_paths import APP_DIR

templates = Jinja2Templates(directory=str(APP_DIR / "templates"))


def _static_version(filename: str) -> str:
    path = APP_DIR / "static" / filename
    try:
        return str(int(path.stat().st_mtime))
    except OSError:
        return "0"


templates.env.globals["static_version"] = _static_version


class NotAuthenticated(Exception):
    """Raised by require_login when the session has no user; app.py maps this to a redirect."""


def require_login(request: Request) -> str:
    user = request.session.get("user")
    if not user:
        raise NotAuthenticated()
    return user


def flash(request: Request, message: str, category: str = "info") -> None:
    flashes = request.session.setdefault("_flashes", [])
    flashes.append({"message": message, "category": category})


def pop_flashes(request: Request) -> list[dict]:
    flashes = request.session.pop("_flashes", [])
    return flashes


def render(request: Request, name: str, **ctx):
    ctx.setdefault("flashes", pop_flashes(request))
    ctx.setdefault("user", request.session.get("user"))
    ctx.setdefault("section", "kb")
    return templates.TemplateResponse(request, name, ctx)


def _render_llm_markdown(text: str) -> str:
    import markdown as _markdown
    from services.llm import normalize_markdown_lists

    normalized = normalize_markdown_lists(text)
    return _markdown.markdown(normalized, extensions=["nl2br", "sane_lists", "fenced_code"])
