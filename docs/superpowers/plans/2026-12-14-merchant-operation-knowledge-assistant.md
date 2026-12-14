# Merchant Operation Knowledge Assistant Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Stand up a new FastAPI web app, `apps/merchant_workflow_agent/`, that gives Merchant Operation staff the same Confluence-backed "ask a question, get a streamed answer with cited sources" experience the CE team already has in `ce_workflow_agent`'s `/kb`, scoped to the Merchant Platform Confluence subtree instead of CE's `PD`/`DOCS` spaces.

**Architecture:** Mirror `ce_workflow_agent`'s proven KB-only slice (`app_paths.py`, `web_core.py`, `routers/kb.py`, `services/service_confluence.py`, `services/llm.py`, `services/assistant.py`, `templates/`) file-for-file, with three deliberate differences: (1) `service_confluence.py` scopes Confluence search by `ancestor = 67704481` (CQL) instead of `space in (PD, DOCS)`; (2) `llm.py`'s `SYSTEM_PROMPT` is rewritten for the Merchant Operation domain; (3) the app only wires the KB router — no TestLink/Jira/automation routers, no Overview page. It shares the root `.env` (`WEB_USER`/`WEB_PASSWORD`/`WEB_SECRET_KEY`/`CONFLUENCE_URL`/`CONFLUENCE_API_TOKEN`) and the existing `packages/ce_clients/confluence_api.py` with `ce_workflow_agent`, but keeps its own copies of every app-layer file (YAGNI — only 2 consumers, don't extract a shared package yet, per the design doc).

**Tech Stack:** FastAPI, Jinja2, Starlette `SessionMiddleware`, `markdown` (Python-Markdown), `claude -p` headless CLI subprocess (no `ANTHROPIC_API_KEY`), stdlib `unittest`.

## Global Constraints

- New app lives at `apps/merchant_workflow_agent/`, runs via `uvicorn app:app --host 0.0.0.0 --port 8801 --app-dir apps/merchant_workflow_agent` (port 8801, distinct from CE's 8800).
- Session cookie name is `"mo_workflow_session"` (distinct from CE's `"ce_workflow_session"`).
- Shares `.env` at repo root — no new env vars; reuses `WEB_USER`, `WEB_PASSWORD`, `WEB_SECRET_KEY`, `CONFLUENCE_URL`, `CONFLUENCE_API_TOKEN`.
- Shares `packages/ce_clients/confluence_api.py` as-is — **never modify it**. All Merchant-specific CQL logic lives in the new app's own `service_confluence.py`, calling `ca.search(cql, limit=limit)` directly.
- Confluence scope: CQL `ancestor = 67704481` (the "[Merchant] Merchant Platform" page, space PD) — not a `space` filter.
- v1 scope is Knowledge-assistant-only: no TestLink, no Jira, no browser automation, no Overview page. Landing page after login is `/kb`.
- Only the streaming path is ported from `llm.py` (`_stream_claude` / `answer_question_stream` / `parse_answer`) — the non-streaming `_run_claude`/`answer_question` functions are **not** ported, since only `/kb/stream` is used by the UI (YAGNI).
- Tests run via `.venv/bin/python -m unittest discover -s apps/merchant_workflow_agent -p 'test_*.py'`.
- Every new Python file needs `REPO_ROOT`/`APP_DIR` from `app_paths.py` — never `Path(__file__)` ad hoc (per CLAUDE.md convention).
- Follow the "Reused-CLI-as-library" pattern: never duplicate Confluence call logic — always go through `packages/ce_clients/confluence_api.py`.

---

### Task 1: App skeleton — `app_paths.py`, directory structure, empty `__init__.py`s

**Files:**
- Create: `apps/merchant_workflow_agent/app_paths.py`
- Create: `apps/merchant_workflow_agent/services/__init__.py` (empty)
- Create: `apps/merchant_workflow_agent/routers/__init__.py` (empty)
- Create: `apps/merchant_workflow_agent/tests/__init__.py` (empty)
- Create: `apps/merchant_workflow_agent/static/.gitkeep`
- Test: `apps/merchant_workflow_agent/tests/test_app_paths.py`

**Interfaces:**
- Produces: `APP_DIR: Path` (directory containing `app.py`), `REPO_ROOT: Path` (repo root, two levels up) — every later file imports these two names from `app_paths`.

- [ ] **Step 1: Write the failing test**

```python
# apps/merchant_workflow_agent/tests/test_app_paths.py
import unittest
from pathlib import Path

from app_paths import APP_DIR, REPO_ROOT


class TestAppPaths(unittest.TestCase):
    def test_app_dir_contains_app_py(self):
        self.assertTrue((APP_DIR / "app_paths.py").exists())

    def test_repo_root_contains_packages_dir(self):
        self.assertTrue((REPO_ROOT / "packages" / "ce_clients").is_dir())

    def test_repo_root_is_two_levels_up(self):
        self.assertEqual(REPO_ROOT, APP_DIR.parent.parent)


if __name__ == "__main__":
    unittest.main()
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd /Users/lap15188/Documents/ai-suport && .venv/bin/python -m unittest apps.merchant_workflow_agent.tests.test_app_paths -v`
Expected: FAIL / ERROR — `ModuleNotFoundError: No module named 'app_paths'` (file doesn't exist yet).

- [ ] **Step 3: Write minimal implementation**

```python
# apps/merchant_workflow_agent/app_paths.py
"""Đường dẫn dùng chung — mọi module cần path phải import từ đây, không tự suy Path(__file__)."""

from pathlib import Path

APP_DIR = Path(__file__).resolve().parent
REPO_ROOT = APP_DIR.parent.parent
```

Also create the empty package markers and static placeholder:

```bash
mkdir -p apps/merchant_workflow_agent/services apps/merchant_workflow_agent/routers apps/merchant_workflow_agent/tests apps/merchant_workflow_agent/static apps/merchant_workflow_agent/templates
touch apps/merchant_workflow_agent/services/__init__.py apps/merchant_workflow_agent/routers/__init__.py apps/merchant_workflow_agent/tests/__init__.py apps/merchant_workflow_agent/static/.gitkeep
```

- [ ] **Step 4: Run test to verify it passes**

Run: `cd /Users/lap15188/Documents/ai-suport && .venv/bin/python -m unittest apps.merchant_workflow_agent.tests.test_app_paths -v`
Expected: PASS (3 tests)

Note: because `apps/merchant_workflow_agent/tests/test_app_paths.py` does `from app_paths import ...` (not `from apps.merchant_workflow_agent.app_paths import ...`, matching CE's own test import style), running it as `python -m unittest discover -s apps/merchant_workflow_agent -p 'test_*.py'` from that directory is the form that will actually resolve imports in every later task — use that invocation from here on (CLAUDE.md's documented test command), not the dotted-module form used only for this bootstrap step.

Run: `cd /Users/lap15188/Documents/ai-suport && .venv/bin/python -m unittest discover -s apps/merchant_workflow_agent -p 'test_*.py' -v`
Expected: PASS (3 tests)

- [ ] **Step 5: Commit**

```bash
git add apps/merchant_workflow_agent/app_paths.py apps/merchant_workflow_agent/services/__init__.py apps/merchant_workflow_agent/routers/__init__.py apps/merchant_workflow_agent/tests/__init__.py apps/merchant_workflow_agent/tests/test_app_paths.py apps/merchant_workflow_agent/static/.gitkeep
git commit -m "feat(merchant-agent): add app skeleton and app_paths"
```

---

### Task 2: `web_core.py` — templates, render, flash, auth guard

**Files:**
- Create: `apps/merchant_workflow_agent/web_core.py`
- Create: `apps/merchant_workflow_agent/templates/base.html`
- Test: `apps/merchant_workflow_agent/tests/test_web_core.py`

**Interfaces:**
- Consumes: `APP_DIR` from `app_paths` (Task 1).
- Produces: `templates: Jinja2Templates`, `class NotAuthenticated(Exception)`, `require_login(request: Request) -> str` (returns username, raises `NotAuthenticated` if not logged in), `flash(request: Request, message: str, category: str = "info") -> None`, `pop_flashes(request: Request) -> list[dict]`, `render(request: Request, name: str, **ctx) -> TemplateResponse` (sets defaults `flashes`, `user`, `section`), `_render_llm_markdown(text: str) -> str` (depends on `services.llm.normalize_markdown_lists`, built in Task 4 — until Task 4 exists, this function is written but only exercised once `llm.py` exists; its own unit test in this task passes a plain string through `markdown.markdown` directly, not through `normalize_markdown_lists`, by using a local lazy import, so Task 2 has no hard dependency on Task 4). Later tasks (`routers/kb.py`) rely on all of these names and signatures exactly.

- [ ] **Step 1: Write the failing test**

```python
# apps/merchant_workflow_agent/tests/test_web_core.py
import unittest
from fastapi import FastAPI, Request
from fastapi.testclient import TestClient
from starlette.middleware.sessions import SessionMiddleware

from web_core import NotAuthenticated, require_login, flash, pop_flashes, render, templates


def _build_app():
    app = FastAPI()
    app.add_middleware(SessionMiddleware, secret_key="test-secret", session_cookie="mo_test_session")

    @app.exception_handler(NotAuthenticated)
    async def _auth_handler(request: Request, exc: NotAuthenticated):
        from fastapi.responses import RedirectResponse
        return RedirectResponse(url="/login", status_code=302)

    @app.get("/whoami")
    async def whoami(request: Request):
        user = require_login(request)
        return {"user": user}

    @app.get("/set-session")
    async def set_session(request: Request):
        request.session["user"] = "trangtt2"
        return {"ok": True}

    @app.get("/flash-test")
    async def flash_test(request: Request):
        flash(request, "hello", "error")
        return {"ok": True}

    @app.get("/flash-read")
    async def flash_read(request: Request):
        return {"flashes": pop_flashes(request)}

    return app


class TestWebCore(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(_build_app())

    def test_require_login_redirects_when_not_authenticated(self):
        resp = self.client.get("/whoami", follow_redirects=False)
        self.assertEqual(resp.status_code, 302)
        self.assertEqual(resp.headers["location"], "/login")

    def test_require_login_passes_when_authenticated(self):
        self.client.get("/set-session")
        resp = self.client.get("/whoami")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json()["user"], "trangtt2")

    def test_flash_round_trip(self):
        self.client.get("/flash-test")
        resp = self.client.get("/flash-read")
        flashes = resp.json()["flashes"]
        self.assertEqual(len(flashes), 1)
        self.assertEqual(flashes[0]["message"], "hello")
        self.assertEqual(flashes[0]["category"], "error")
        # second read is empty — flashes are popped, not peeked
        resp2 = self.client.get("/flash-read")
        self.assertEqual(resp2.json()["flashes"], [])

    def test_templates_loader_configured(self):
        self.assertIsNotNone(templates.env.loader)


if __name__ == "__main__":
    unittest.main()
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd /Users/lap15188/Documents/ai-suport && .venv/bin/python -m unittest discover -s apps/merchant_workflow_agent -p 'test_*.py' -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'web_core'`

- [ ] **Step 3: Write minimal implementation**

```python
# apps/merchant_workflow_agent/web_core.py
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
```

```html
<!-- apps/merchant_workflow_agent/templates/base.html -->
<!doctype html>
<html lang="vi">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{% block title %}Merchant Ops Agent{% endblock %}</title>
  <link rel="stylesheet" href="/static/style.css{% if static_version is defined %}?v={{ static_version('style.css') }}{% endif %}">
</head>
<body>
{% if user %}
  <div class="app-shell">
    <aside class="sidebar">
      <div class="sidebar-brand">
        <a href="/kb">Merchant Ops Agent</a>
      </div>
      <nav class="sidenav">
        <a href="/kb" class="{{ 'active' if section == 'kb' }}">Merchant Knowledge</a>
      </nav>
      <div class="sidebar-footer">
        <span>{{ user }}</span>
        <a href="/logout">Đăng xuất</a>
      </div>
    </aside>
    <main class="main-content">
      {% for f in flashes %}
        <div class="flash flash-{{ f.category }}">{{ f.message }}</div>
      {% endfor %}
      {% block content %}{% endblock %}
    </main>
  </div>
{% else %}
  {% for f in flashes %}
    <div class="flash flash-{{ f.category }}">{{ f.message }}</div>
  {% endfor %}
  {% block content %}{% endblock %}
{% endif %}
</body>
</html>
```

- [ ] **Step 4: Run test to verify it passes**

Run: `cd /Users/lap15188/Documents/ai-suport && .venv/bin/python -m unittest discover -s apps/merchant_workflow_agent -p 'test_*.py' -v`
Expected: PASS (all tests from Task 1 and Task 2)

- [ ] **Step 5: Commit**

```bash
git add apps/merchant_workflow_agent/web_core.py apps/merchant_workflow_agent/templates/base.html apps/merchant_workflow_agent/tests/test_web_core.py
git commit -m "feat(merchant-agent): add web_core render/auth/flash helpers"
```

---

### Task 3: `services/service_confluence.py` — ancestor-scoped Confluence search

**Files:**
- Create: `apps/merchant_workflow_agent/services/service_confluence.py`
- Test: `apps/merchant_workflow_agent/tests/test_service_confluence.py`

**Interfaces:**
- Consumes: `REPO_ROOT` from `app_paths` (Task 1); `packages/ce_clients/confluence_api.py`'s `search(cql, limit=10, expand=None)`, `get_page(page_id, expand=...)`, `ConfluenceError` (read-only, unmodified).
- Produces: `MERCHANT_ANCESTOR_PAGE_ID = 67704481`, `class ConfluenceError(Exception)`, `extract_keywords(question: str, max_terms: int = 4) -> list[str]`, `search_pages(query: str, limit: int = 5) -> list[dict]` (each `{"id": str, "title": str, "url": str}`), `get_page_text(page_id: str, max_chars: int = 6000) -> str`. These three function names/signatures are exactly what `services/assistant.py` (Task 5) imports and calls.

- [ ] **Step 1: Write the failing test**

```python
# apps/merchant_workflow_agent/tests/test_service_confluence.py
import unittest
from unittest.mock import patch

import services.service_confluence as svc


class TestExtractKeywords(unittest.TestCase):
    def test_extracts_technical_terms_over_stopwords(self):
        terms = svc.extract_keywords("Luồng Settlement V4 chạy qua service nào?")
        self.assertIn("settlement", [t.lower() for t in terms])

    def test_respects_max_terms(self):
        terms = svc.extract_keywords("merchant onboarding kyc settlement reconciliation wallet disbursement", max_terms=3)
        self.assertLessEqual(len(terms), 3)


class TestSearchPages(unittest.TestCase):
    @patch("services.service_confluence.ca")
    def test_search_pages_scopes_by_ancestor(self, mock_ca):
        mock_ca.search.return_value = {
            "results": [
                {"id": "111", "title": "Settlement V4 PRD", "_links": {"webui": "/x/abc"}},
            ]
        }
        pages = svc.search_pages("settlement v4")
        self.assertEqual(len(pages), 1)
        self.assertEqual(pages[0]["id"], "111")
        self.assertEqual(pages[0]["title"], "Settlement V4 PRD")
        called_cql = mock_ca.search.call_args.args[0]
        self.assertIn("ancestor = 67704481", called_cql)
        self.assertIn("type = page", called_cql)

    @patch("services.service_confluence.ca")
    def test_search_pages_caches_identical_query(self, mock_ca):
        mock_ca.search.return_value = {"results": []}
        svc._search_cache.clear()
        svc.search_pages("disbursement flow")
        svc.search_pages("disbursement flow")
        self.assertEqual(mock_ca.search.call_count, 1)


class TestGetPageText(unittest.TestCase):
    @patch("services.service_confluence.ca")
    def test_strips_html_to_text(self, mock_ca):
        mock_ca.get_page.return_value = {
            "body": {"storage": {"value": "<p>Hello <b>world</b></p>"}},
            "space": {"key": "PD"},
        }
        svc._page_cache.clear()
        text = svc.get_page_text("111")
        self.assertIn("Hello", text)
        self.assertIn("world", text)
        self.assertNotIn("<p>", text)


if __name__ == "__main__":
    unittest.main()
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd /Users/lap15188/Documents/ai-suport && .venv/bin/python -m unittest discover -s apps/merchant_workflow_agent -p 'test_*.py' -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'services.service_confluence'`

- [ ] **Step 3: Write minimal implementation**

```python
# apps/merchant_workflow_agent/services/service_confluence.py
"""Tra cứu Confluence, giới hạn cây con Merchant Platform (ancestor=67704481).

Dùng trực tiếp ca.search(cql) với CQL tự dựng (ancestor filter) thay vì
ca.search_pages() của confluence_api.py (chỉ hỗ trợ space in (...)) — không
sửa confluence_api.py dùng chung với ce_workflow_agent.
"""

import re
import sys
import time
from html.parser import HTMLParser
from pathlib import Path

from app_paths import REPO_ROOT

sys.path.insert(0, str(REPO_ROOT / "packages" / "ce_clients"))
import confluence_api as ca  # noqa: E402

MERCHANT_ANCESTOR_PAGE_ID = 67704481

_CACHE_TTL = 2 * 3600
_search_cache: dict[str, tuple[float, list[dict]]] = {}
_page_cache: dict[str, tuple[float, str]] = {}


class ConfluenceError(Exception):
    pass


_STOPWORDS = {
    "la", "va", "cua", "cho", "voi", "trong", "khi", "nao", "gi", "nhu", "the",
    "mot", "co", "duoc", "qua", "nay", "do", "den", "theo", "tren", "sau", "truoc",
    "the", "is", "are", "the", "a", "an", "of", "to", "in", "on", "for", "and", "or",
    "what", "how", "when", "where", "does", "do", "did",
}


def _tokenize(text: str) -> list[str]:
    return re.findall(r"[a-zA-Z0-9\-]+", text.lower())


def extract_keywords(question: str, max_terms: int = 4) -> list[str]:
    tokens = _tokenize(question)
    technical = [t for t in tokens if ("-" in t or any(c.isdigit() for c in t)) and t not in _STOPWORDS]
    plain = [t for t in tokens if t not in _STOPWORDS and len(t) > 2 and t not in technical]
    ordered = technical + plain
    seen = set()
    result = []
    for t in ordered:
        if t in seen:
            continue
        seen.add(t)
        result.append(t)
        if len(result) >= max_terms:
            break
    return result


class _TextExtractor(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts: list[str] = []

    def handle_data(self, data):
        self.parts.append(data)


def _html_to_text(html: str) -> str:
    extractor = _TextExtractor()
    extractor.feed(html)
    text = " ".join(extractor.parts)
    return re.sub(r"\s+", " ", text).strip()


def search_pages(query: str, limit: int = 5) -> list[dict]:
    cache_key = f"{query}|{limit}"
    cached = _search_cache.get(cache_key)
    if cached and time.time() - cached[0] < _CACHE_TTL:
        return cached[1]

    escaped = query.replace('"', '\\"')
    cql = f'type = page AND text ~ "{escaped}" AND ancestor = {MERCHANT_ANCESTOR_PAGE_ID}'
    try:
        data = ca.search(cql, limit=limit)
    except ca.ConfluenceError as exc:
        raise ConfluenceError(str(exc)) from exc

    pages = []
    for item in data.get("results", []):
        page_id = item.get("id")
        title = item.get("title", "")
        webui = item.get("_links", {}).get("webui", "")
        url = f"{ca.CONFLUENCE_URL}{webui}" if webui else ""
        pages.append({"id": page_id, "title": title, "url": url})

    _search_cache[cache_key] = (time.time(), pages)
    return pages


def get_page_text(page_id: str, max_chars: int = 6000) -> str:
    cached = _page_cache.get(page_id)
    if cached and time.time() - cached[0] < _CACHE_TTL:
        return cached[1]

    try:
        data = ca.get_page(page_id, expand="body.storage,space")
    except ca.ConfluenceError as exc:
        raise ConfluenceError(str(exc)) from exc

    html = data.get("body", {}).get("storage", {}).get("value", "")
    text = _html_to_text(html)[:max_chars]

    _page_cache[page_id] = (time.time(), text)
    return text
```

- [ ] **Step 4: Run test to verify it passes**

Run: `cd /Users/lap15188/Documents/ai-suport && .venv/bin/python -m unittest discover -s apps/merchant_workflow_agent -p 'test_*.py' -v`
Expected: PASS (all tests so far)

- [ ] **Step 5: Commit**

```bash
git add apps/merchant_workflow_agent/services/service_confluence.py apps/merchant_workflow_agent/tests/test_service_confluence.py
git commit -m "feat(merchant-agent): add ancestor-scoped Confluence search service"
```

---

### Task 4: `services/llm.py` — Claude CLI streaming + Merchant Operation system prompt

**Files:**
- Create: `apps/merchant_workflow_agent/services/llm.py`
- Test: `apps/merchant_workflow_agent/tests/test_llm.py`

**Interfaces:**
- Consumes: nothing from earlier tasks (standalone subprocess wrapper).
- Produces: `SOURCES_MARKER = "===NGUỒN_ĐÃ_DÙNG==="`, `SYSTEM_PROMPT: str`, `DISALLOWED_TOOLS: str`, `TIMEOUT_SECONDS = 60`, `class LLMError(Exception)`, `class LLMTimeoutError(LLMError)`, `_context_blocks_to_text(context_blocks: list[dict]) -> str`, `_question_prompt(question: str, context_blocks: list[dict]) -> str`, `_iter_stream_json(lines) -> Iterator[tuple[str, str|dict]]`, `_stream_claude(prompt: str, system_prompt: str, timeout: int = TIMEOUT_SECONDS) -> Iterator[str]`, `answer_question_stream(question: str, context_blocks: list[dict]) -> Iterator[str]`, `parse_answer(raw: str) -> tuple[str, list[str] | None]`, `normalize_markdown_lists(text: str) -> str`. These exact names are relied on by `web_core._render_llm_markdown` (Task 2, already written against `normalize_markdown_lists`), `services/assistant.py` (Task 5, consumes `_context_blocks_to_text` indirectly via `answer_question_stream`), and `routers/kb.py` (Task 6, calls `answer_question_stream` + `parse_answer`).

- [ ] **Step 1: Write the failing test**

Only the pure-function parts are tested directly (`_iter_stream_json`, `parse_answer`, `normalize_markdown_lists`, `_context_blocks_to_text`) — `_stream_claude` shells out to the real `claude` CLI and is exercised indirectly in Task 7's end-to-end test via mocking `services.llm.answer_question_stream` itself, not by mocking subprocess internals here.

```python
# apps/merchant_workflow_agent/tests/test_llm.py
import unittest

from services import llm


class TestContextBlocksToText(unittest.TestCase):
    def test_joins_labeled_blocks(self):
        blocks = [
            {"label": "Confluence — Settlement V4", "body": "nội dung A", "url": "https://x/1"},
            {"label": "Confluence — Refund Process", "body": "nội dung B", "url": "https://x/2"},
        ]
        text = llm._context_blocks_to_text(blocks)
        self.assertIn("### Confluence — Settlement V4 (https://x/1)", text)
        self.assertIn("nội dung A", text)
        self.assertIn("### Confluence — Refund Process (https://x/2)", text)

    def test_empty_blocks_fallback(self):
        text = llm._context_blocks_to_text([])
        self.assertIn("Không tìm thấy tài liệu nào liên quan", text)


class TestIterStreamJson(unittest.TestCase):
    def test_yields_text_deltas_and_result(self):
        lines = [
            '{"type":"content_block_delta","delta":{"type":"text_delta","text":"Xin "}}',
            '{"type":"content_block_delta","delta":{"type":"text_delta","text":"chào"}}',
            '{"type":"result","result":"Xin chào"}',
        ]
        events = list(llm._iter_stream_json(lines))
        kinds = [k for k, _ in events]
        self.assertEqual(kinds, ["text", "text", "result"])
        self.assertEqual(events[0][1], "Xin ")
        self.assertEqual(events[1][1], "chào")

    def test_skips_malformed_lines(self):
        events = list(llm._iter_stream_json(["not json", ""]))
        self.assertEqual(events, [])


class TestParseAnswer(unittest.TestCase):
    def test_no_marker_returns_raw_and_none(self):
        answer, labels = llm.parse_answer("Câu trả lời không có marker.")
        self.assertEqual(answer, "Câu trả lời không có marker.")
        self.assertIsNone(labels)

    def test_splits_answer_and_labels(self):
        raw = (
            "Đây là câu trả lời.\n"
            f"{llm.SOURCES_MARKER}\n"
            "- Confluence — Settlement V4\n"
            "Confluence — Refund Process\n"
        )
        answer, labels = llm.parse_answer(raw)
        self.assertEqual(answer, "Đây là câu trả lời.")
        self.assertEqual(labels, ["Confluence — Settlement V4", "Confluence — Refund Process"])

    def test_khong_co_yields_empty_labels(self):
        raw = f"Trả lời.\n{llm.SOURCES_MARKER}\nKhông có"
        _, labels = llm.parse_answer(raw)
        self.assertEqual(labels, [])


class TestNormalizeMarkdownLists(unittest.TestCase):
    def test_inserts_blank_line_before_list(self):
        text = "Ý chính:\n- a\n- b"
        normalized = llm.normalize_markdown_lists(text)
        self.assertEqual(normalized, "Ý chính:\n\n- a\n- b")

    def test_skips_fenced_code_blocks(self):
        text = "```\nfoo:\n- not a list\n```"
        normalized = llm.normalize_markdown_lists(text)
        self.assertEqual(normalized, text)


if __name__ == "__main__":
    unittest.main()
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd /Users/lap15188/Documents/ai-suport && .venv/bin/python -m unittest discover -s apps/merchant_workflow_agent -p 'test_*.py' -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'services.llm'`

- [ ] **Step 3: Write minimal implementation**

```python
# apps/merchant_workflow_agent/services/llm.py
"""Bọc Claude Code headless (`claude -p`) — sinh câu trả lời Q&A domain Merchant Operation.

Giống hệt cơ chế của ce_workflow_agent/services/llm.py (subprocess claude -p,
không cần ANTHROPIC_API_KEY riêng) — chỉ khác SYSTEM_PROMPT cho domain Merchant
Operation. Chỉ port phần streaming (_stream_claude/answer_question_stream),
không port _run_claude/answer_question không-stream vì /kb/stream là nơi
duy nhất UI dùng tới.
"""

import json
import re
import subprocess
import tempfile
import threading

SOURCES_MARKER = "===NGUỒN_ĐÃ_DÙNG==="

SYSTEM_PROMPT = (
    "Bạn là trợ lý tra cứu kiến thức domain Merchant Operation của Zalopay (onboarding, "
    "quản lý merchant, thanh toán/hoàn tiền, đối soát/settlement/ví merchant, hợp đồng/billing, "
    "ứng dụng/website merchant, công cụ nội bộ, vận hành & hỗ trợ merchant), dùng cho team vận "
    "hành nội bộ. Bạn CHỈ được trả lời dựa đúng trên nội dung tài liệu Confluence đã dán trong "
    "tin nhắn này — bạn KHÔNG có khả năng truy cập internet, MCP, hay bất kỳ công cụ nào khác "
    "ngoài văn bản đã cho. Nếu tài liệu không đủ thông tin để trả lời, chỉ cần nói rõ là không "
    "tìm thấy trong tài liệu đã cung cấp — KHÔNG được nói rằng bạn 'đã thử truy cập' hay 'cần "
    "quyền truy cập' Confluence/công cụ nào khác, vì bạn không hề thực hiện thao tác đó. Đừng "
    "tự suy luận hay bịa thông tin. "
    "KHÔNG thêm bất kỳ dòng trích dẫn nguồn/link nào trong câu trả lời (không dùng "
    "'> Nguồn: ...', không dùng '(nguồn: ...)', không chèn link Confluence) — giao "
    "diện web đã tự hiển thị danh sách nguồn riêng bên dưới câu trả lời rồi. "
    "Trả lời bằng tiếng Việt, ngắn gọn, rõ ràng, chỉ tập trung vào nội dung trả lời.\n\n"
    f"Sau khi viết XONG câu trả lời, xuống dòng, viết đúng dòng '{SOURCES_MARKER}', rồi liệt kê "
    "mỗi dòng 1 label — COPY NGUYÊN VĂN label xuất hiện sau dấu ### trong phần 'Tài liệu liên "
    "quan' — của CHÍNH XÁC những tài liệu bạn thực sự dùng nội dung để trả lời. Tài liệu nào "
    "được cung cấp nhưng KHÔNG liên quan/KHÔNG dùng tới thì BỎ QUA, đừng liệt kê. Nếu không dùng "
    "tài liệu nào, viết đúng 1 dòng 'Không có'."
)

DISALLOWED_TOOLS = (
    "Bash,Read,Write,Edit,WebFetch,WebSearch,Agent,Grep,Glob,NotebookEdit,"
    "mcp__atlassian__confluence_search,mcp__atlassian__confluence_get_page,"
    "mcp__atlassian__jira_search,mcp__atlassian__jira_get_issue"
)
TIMEOUT_SECONDS = 60


class LLMError(Exception):
    pass


class LLMTimeoutError(LLMError):
    pass


def _context_blocks_to_text(context_blocks: list[dict]) -> str:
    if not context_blocks:
        return "(Không tìm thấy tài liệu nào liên quan.)"
    parts = []
    for block in context_blocks:
        parts.append(f"### {block['label']} ({block['url']})\n{block['body']}")
    return "\n\n".join(parts)


def _question_prompt(question: str, context_blocks: list[dict]) -> str:
    context = _context_blocks_to_text(context_blocks)
    return f"Tài liệu liên quan:\n\n{context}\n\n---\n\nCâu hỏi: {question}"


def _iter_stream_json(lines):
    for line in lines:
        line = line.strip()
        if not line:
            continue
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue
        event_type = event.get("type")
        if event_type == "content_block_delta":
            delta = event.get("delta", {})
            if delta.get("type") == "text_delta":
                yield ("text", delta.get("text", ""))
        elif event_type == "result":
            yield ("result", event)


def _stream_claude(prompt: str, system_prompt: str, timeout: int = TIMEOUT_SECONDS):
    with tempfile.NamedTemporaryFile(mode="w", suffix=".txt", delete=False) as f:
        f.write(prompt)
        prompt_path = f.name

    cmd = [
        "claude", "-p", "--system-prompt", system_prompt,
        "--output-format", "stream-json", "--verbose", "--include-partial-messages",
        "--disallowedTools", DISALLOWED_TOOLS,
    ]
    proc = subprocess.Popen(
        cmd, stdin=open(prompt_path), stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
    )

    timer = threading.Timer(timeout, proc.kill)
    timer.start()
    got_text = False
    last_result = None
    try:
        for line in proc.stdout:
            for kind, payload in _iter_stream_json([line]):
                if kind == "text":
                    got_text = True
                    yield payload
                elif kind == "result":
                    last_result = payload
        proc.wait()
    finally:
        timer.cancel()

    if proc.returncode != 0 and not got_text:
        stderr = proc.stderr.read() if proc.stderr else ""
        if proc.returncode == -9:
            raise LLMTimeoutError(f"claude -p timeout sau {timeout}s")
        raise LLMError(f"claude -p lỗi (code={proc.returncode}): {stderr[:500]}")

    if not got_text and last_result:
        yield last_result.get("result", "")


def answer_question_stream(question: str, context_blocks: list[dict]):
    prompt = _question_prompt(question, context_blocks)
    yield from _stream_claude(prompt, SYSTEM_PROMPT)


_LIST_ITEM_RE = re.compile(r"^\s*([-*+]|\d+[.)])\s+")


def normalize_markdown_lists(text: str) -> str:
    lines = text.split("\n")
    out = []
    in_code_block = False
    for i, line in enumerate(lines):
        if line.strip().startswith("```"):
            in_code_block = not in_code_block
            out.append(line)
            continue
        if not in_code_block and _LIST_ITEM_RE.match(line):
            prev = out[-1] if out else ""
            if prev.strip() and not _LIST_ITEM_RE.match(prev):
                out.append("")
        out.append(line)
    return "\n".join(out)


def _parse_answer(raw: str):
    if SOURCES_MARKER not in raw:
        return raw, None
    answer_part, _, sources_part = raw.partition(SOURCES_MARKER)
    labels = []
    for line in sources_part.strip().split("\n"):
        line = line.strip().lstrip("-•").strip()
        if not line or line.lower() == "không có":
            continue
        labels.append(line)
    return answer_part.strip(), labels


def parse_answer(raw: str):
    return _parse_answer(raw)
```

- [ ] **Step 4: Run test to verify it passes**

Run: `cd /Users/lap15188/Documents/ai-suport && .venv/bin/python -m unittest discover -s apps/merchant_workflow_agent -p 'test_*.py' -v`
Expected: PASS (all tests so far)

- [ ] **Step 5: Commit**

```bash
git add apps/merchant_workflow_agent/services/llm.py apps/merchant_workflow_agent/tests/test_llm.py
git commit -m "feat(merchant-agent): add Claude CLI streaming service with Merchant Ops prompt"
```

---

### Task 5: `services/assistant.py` — context gathering

**Files:**
- Create: `apps/merchant_workflow_agent/services/assistant.py`
- Test: `apps/merchant_workflow_agent/tests/test_assistant.py`

**Interfaces:**
- Consumes: `services.service_confluence.extract_keywords`, `search_pages`, `get_page_text` (Task 3).
- Produces: `CONFLUENCE_PAGES_TO_FETCH = 3`, `gather_context(question: str) -> tuple[list[dict], list[dict]]` — returns `(context_blocks, confluence_pages)` where each `context_blocks` item is `{"label": str, "body": str, "url": str}` and each `confluence_pages` item is `{"id": str, "title": str, "url": str}`. `routers/kb.py` (Task 6) calls this exact function.

- [ ] **Step 1: Write the failing test**

```python
# apps/merchant_workflow_agent/tests/test_assistant.py
import unittest
from unittest.mock import patch

from services import assistant


class TestGatherContext(unittest.TestCase):
    @patch("services.assistant.csvc")
    def test_gathers_top_n_pages_as_context_blocks(self, mock_csvc):
        mock_csvc.extract_keywords.return_value = ["settlement", "v4"]
        mock_csvc.search_pages.return_value = [
            {"id": "1", "title": "Settlement V4 PRD", "url": "https://x/1"},
            {"id": "2", "title": "Settlement V4 Tech Doc", "url": "https://x/2"},
            {"id": "3", "title": "Unrelated Page", "url": "https://x/3"},
            {"id": "4", "title": "Fourth Page", "url": "https://x/4"},
        ]
        mock_csvc.get_page_text.side_effect = lambda pid, max_chars=6000: f"nội dung trang {pid}"

        context_blocks, pages = assistant.gather_context("Settlement V4 chạy qua service nào?")

        self.assertEqual(len(context_blocks), assistant.CONFLUENCE_PAGES_TO_FETCH)
        self.assertEqual(len(pages), assistant.CONFLUENCE_PAGES_TO_FETCH)
        self.assertEqual(context_blocks[0]["label"], "Confluence — Settlement V4 PRD")
        self.assertIn("nội dung trang 1", context_blocks[0]["body"])
        self.assertEqual(context_blocks[0]["url"], "https://x/1")

    @patch("services.assistant.csvc")
    def test_no_results_returns_empty_lists(self, mock_csvc):
        mock_csvc.extract_keywords.return_value = ["abc"]
        mock_csvc.search_pages.return_value = []
        context_blocks, pages = assistant.gather_context("abc")
        self.assertEqual(context_blocks, [])
        self.assertEqual(pages, [])


if __name__ == "__main__":
    unittest.main()
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd /Users/lap15188/Documents/ai-suport && .venv/bin/python -m unittest discover -s apps/merchant_workflow_agent -p 'test_*.py' -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'services.assistant'`

- [ ] **Step 3: Write minimal implementation**

```python
# apps/merchant_workflow_agent/services/assistant.py
"""Gom ngữ cảnh Confluence (cây Merchant Platform) cho câu hỏi của user."""

from services import service_confluence as csvc

CONFLUENCE_PAGES_TO_FETCH = 3


def gather_context(question: str):
    keywords = csvc.extract_keywords(question)
    query = " ".join(keywords) if keywords else question
    pages = csvc.search_pages(query, limit=CONFLUENCE_PAGES_TO_FETCH)

    context_blocks = []
    for page in pages[:CONFLUENCE_PAGES_TO_FETCH]:
        body = csvc.get_page_text(page["id"])
        context_blocks.append({
            "label": f"Confluence — {page['title']}",
            "body": body,
            "url": page["url"],
        })

    return context_blocks, pages[:CONFLUENCE_PAGES_TO_FETCH]
```

- [ ] **Step 4: Run test to verify it passes**

Run: `cd /Users/lap15188/Documents/ai-suport && .venv/bin/python -m unittest discover -s apps/merchant_workflow_agent -p 'test_*.py' -v`
Expected: PASS (all tests so far)

- [ ] **Step 5: Commit**

```bash
git add apps/merchant_workflow_agent/services/assistant.py apps/merchant_workflow_agent/tests/test_assistant.py
git commit -m "feat(merchant-agent): add assistant.gather_context"
```

---

### Task 6: `routers/kb.py` + templates (`kb.html`, `login.html`) — SSE endpoint

**Files:**
- Create: `apps/merchant_workflow_agent/routers/kb.py`
- Create: `apps/merchant_workflow_agent/templates/kb.html`
- Create: `apps/merchant_workflow_agent/templates/login.html`
- Test: `apps/merchant_workflow_agent/tests/test_kb_router_helpers.py`

**Interfaces:**
- Consumes: `render`, `require_login`, `_render_llm_markdown` from `web_core` (Task 2); `gather_context` from `services.assistant` (Task 5); `answer_question_stream`, `parse_answer` from `services.llm` (Task 4).
- Produces: `router: APIRouter` (exported as `kb_router` via `routers/__init__` import alias in `app.py`), `_sse(event: str, data: dict) -> str`, `_page_refs(pages: list[dict]) -> list[dict]`, `_visible_answer(raw: str) -> str`, `_used_pages(confluence_pages: list[dict], used_labels: list[str] | None) -> list[dict]`. `app.py` (Task 7) does `from routers.kb import router as kb_router`.

- [ ] **Step 1: Write the failing test**

```python
# apps/merchant_workflow_agent/tests/test_kb_router_helpers.py
import json
import unittest

from routers.kb import _sse, _page_refs, _visible_answer, _used_pages
from services.llm import SOURCES_MARKER


class TestSse(unittest.TestCase):
    def test_formats_sse_event(self):
        chunk = _sse("sources", {"pages": []})
        self.assertTrue(chunk.startswith("event: sources\n"))
        self.assertTrue(chunk.endswith("\n\n"))
        data_line = [l for l in chunk.split("\n") if l.startswith("data: ")][0]
        self.assertEqual(json.loads(data_line[len("data: "):]), {"pages": []})


class TestPageRefs(unittest.TestCase):
    def test_extracts_title_url_space(self):
        pages = [{"id": "1", "title": "T", "url": "https://x/1", "space": "PD"}]
        refs = _page_refs(pages)
        self.assertEqual(refs, [{"title": "T", "url": "https://x/1", "space": "PD"}])

    def test_defaults_missing_space(self):
        pages = [{"id": "1", "title": "T", "url": "https://x/1"}]
        refs = _page_refs(pages)
        self.assertEqual(refs[0]["space"], "")


class TestVisibleAnswer(unittest.TestCase):
    def test_holds_back_marker_tail(self):
        marker_len = len(SOURCES_MARKER)
        raw = "Xin chào" + SOURCES_MARKER[: marker_len - 3]
        visible = _visible_answer(raw)
        self.assertEqual(visible, "Xin chào")

    def test_full_text_shown_when_far_from_marker(self):
        raw = "Một câu trả lời đầy đủ không có marker trong đó."
        self.assertEqual(_visible_answer(raw), raw)


class TestUsedPages(unittest.TestCase):
    def test_none_returns_all(self):
        pages = [{"title": "A"}, {"title": "B"}]
        self.assertEqual(_used_pages(pages, None), pages)

    def test_filters_by_lenient_substring_match(self):
        pages = [
            {"title": "Confluence — Settlement V4 PRD"},
            {"title": "Confluence — Unrelated Page"},
        ]
        used = _used_pages(pages, ["Settlement V4"])
        self.assertEqual(len(used), 1)
        self.assertEqual(used[0]["title"], "Confluence — Settlement V4 PRD")


if __name__ == "__main__":
    unittest.main()
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd /Users/lap15188/Documents/ai-suport && .venv/bin/python -m unittest discover -s apps/merchant_workflow_agent -p 'test_*.py' -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'routers.kb'`

- [ ] **Step 3: Write minimal implementation**

```python
# apps/merchant_workflow_agent/routers/kb.py
"""GET /kb (form) + GET /kb/stream (SSE câu trả lời)."""

import json

from fastapi import APIRouter, Request, HTTPException
from fastapi.responses import StreamingResponse

from web_core import render, require_login, _render_llm_markdown
from services import assistant
from services import llm

router = APIRouter()


def _sse(event: str, data: dict) -> str:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


def _page_refs(pages: list[dict]) -> list[dict]:
    return [{"title": p["title"], "url": p["url"], "space": p.get("space", "")} for p in pages]


def _visible_answer(raw: str) -> str:
    marker_len = len(llm.SOURCES_MARKER)
    if len(raw) <= marker_len:
        return ""
    return raw[: len(raw) - marker_len] if raw[-marker_len:] != llm.SOURCES_MARKER[: len(raw[-marker_len:])] else raw[:-marker_len]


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
    context_blocks, pages = assistant.gather_context(question)
    yield _sse("sources", {"pages": _page_refs(pages)})

    visible_so_far = ""
    raw = ""
    for chunk in llm.answer_question_stream(question, context_blocks):
        raw += chunk
        visible = _visible_answer(raw)
        new_text = visible[len(visible_so_far):]
        if new_text:
            yield _sse("delta", {"text": new_text})
        visible_so_far = visible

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
```

Note: `_visible_answer` above is a direct, simplified port of CE's "hold back a marker-length tail" behavior. It is intentionally simple (slice off the last `len(SOURCES_MARKER)` characters once the buffered text is longer than the marker) — matching the same trade-off CE's version makes.

```html
<!-- apps/merchant_workflow_agent/templates/kb.html -->
{% extends "base.html" %}
{% block title %}Merchant Knowledge — Merchant Ops Agent{% endblock %}
{% block content %}
<h1>Merchant Knowledge</h1>
<p class="muted">Hỏi bất kỳ điều gì về domain Merchant Operation của Zalopay — onboarding, quản lý merchant, thanh toán/hoàn tiền, đối soát/settlement, hợp đồng, công cụ nội bộ...</p>

<form class="toolbar" method="get" action="/kb" id="kb-form">
  <input type="text" name="q" id="kb-question" value="{{ q }}" placeholder="VD: Luồng Settlement V4 chạy qua service nào?" style="flex:1">
  <button class="btn" type="submit" id="kb-submit">Hỏi</button>
</form>

<div class="ai-results-workspace" id="kb-results-workspace">
<div class="ai-results-empty" id="kb-empty">
  <strong>Câu trả lời sẽ hiển thị tại đây</strong>
  <span>Nhập câu hỏi ở phía trên để tra cứu Merchant Knowledge.</span>
</div>
<div class="card" id="kb-card" hidden>
  <h3>Câu hỏi</h3>
  <p id="kb-card-question" style="margin:0 0 16px; font-weight:600;"></p>
  <h3>Trang Confluence <span id="kb-sources-title">đang đọc</span></h3>
  <div id="kb-sources" style="display:flex; flex-direction:column; gap:6px; margin-bottom:16px;"></div>
  <div id="kb-answer-block" hidden>
    <div style="display:flex; align-items:center; gap:10px;">
      <h3 style="margin-right:auto">Trả lời</h3>
      <span id="kb-status" class="muted" style="font-size:12px"></span>
      <button type="button" class="btn small secondary" id="kb-stop" hidden>Dừng</button>
    </div>
    <div id="kb-answer-stream" class="answer-prose" style="white-space:pre-wrap"></div>
    <div id="kb-answer" class="answer-prose" hidden></div>
  </div>
  <p id="kb-error" class="muted" style="color:var(--danger, #c0392b)" hidden></p>
</div>
</div>

<script>
(function () {
  const form = document.getElementById('kb-form');
  const input = document.getElementById('kb-question');
  const submitBtn = document.getElementById('kb-submit');
  const el = (id) => document.getElementById(id);
  let controller = null;

  function renderSources(pages, title) {
    el('kb-sources-title').textContent = title;
    const box = el('kb-sources');
    box.innerHTML = '';
    if (!pages.length) {
      box.innerHTML = '<span class="muted">Không có trang nào.</span>';
      return;
    }
    for (const p of pages) {
      const a = document.createElement('a');
      a.href = p.url; a.target = '_blank'; a.rel = 'noopener';
      a.textContent = '🔗 ' + p.title + ' ';
      const space = document.createElement('span');
      space.className = 'muted';
      space.textContent = '(' + p.space + ')';
      a.appendChild(space);
      box.appendChild(a);
    }
  }

  function showError(message) {
    el('kb-error').textContent = message;
    el('kb-error').hidden = false;
  }

  async function ask(question) {
    el('kb-empty').hidden = true;
    el('kb-card').hidden = false;
    el('kb-card-question').textContent = question;
    el('kb-error').hidden = true;
    el('kb-answer-block').hidden = false;
    el('kb-answer-stream').hidden = false;
    el('kb-answer-stream').textContent = '';
    el('kb-answer').hidden = true;
    el('kb-status').textContent = 'Đang tìm kiếm...';
    submitBtn.disabled = true;

    controller = new AbortController();
    try {
      const resp = await fetch('/kb/stream?q=' + encodeURIComponent(question), { signal: controller.signal });
      const reader = resp.body.getReader();
      const decoder = new TextDecoder();
      let buf = '';
      while (true) {
        const { done, value } = await reader.read();
        if (done) break;
        buf += decoder.decode(value, { stream: true });
        const parts = buf.split('\n\n');
        buf = parts.pop();
        for (const part of parts) {
          const lines = part.split('\n');
          const eventLine = lines.find((l) => l.startsWith('event: '));
          const dataLine = lines.find((l) => l.startsWith('data: '));
          if (!eventLine || !dataLine) continue;
          const eventName = eventLine.slice('event: '.length);
          const data = JSON.parse(dataLine.slice('data: '.length));
          if (eventName === 'sources') {
            renderSources(data.pages, 'đã đọc');
            el('kb-status').textContent = 'Đang trả lời...';
          } else if (eventName === 'delta') {
            el('kb-answer-stream').textContent += data.text;
          } else if (eventName === 'done') {
            el('kb-answer-stream').hidden = true;
            el('kb-answer').hidden = false;
            el('kb-answer').innerHTML = data.answer_html;
            renderSources(data.pages, 'đã dùng');
            el('kb-status').textContent = '';
          }
        }
      }
    } catch (err) {
      if (err.name !== 'AbortError') showError('Lỗi: ' + err.message);
    } finally {
      submitBtn.disabled = false;
    }
  }

  form.addEventListener('submit', (e) => {
    e.preventDefault();
    const q = input.value.trim();
    if (!q) return;
    history.replaceState(null, '', '/kb?q=' + encodeURIComponent(q));
    ask(q);
  });

  if (input.value.trim()) {
    ask(input.value.trim());
  }
})();
</script>
{% endblock %}
```

```html
<!-- apps/merchant_workflow_agent/templates/login.html -->
{% extends "base.html" %}
{% block title %}Đăng nhập — Merchant Ops Agent{% endblock %}
{% block content %}
<div class="login-wrap">
  <div class="card login-card">
    <h1>Merchant Ops Agent</h1>
    <form method="post" action="/login">
      <input type="hidden" name="next" value="{{ next }}">
      <div class="form-row">
        <label>Tài khoản</label>
        <input type="text" name="username" required autofocus>
      </div>
      <div class="form-row">
        <label>Mật khẩu</label>
        <input type="password" name="password" required>
      </div>
      <button class="btn" type="submit" style="width:100%">Đăng nhập</button>
    </form>
  </div>
</div>
{% endblock %}
```

- [ ] **Step 4: Run test to verify it passes**

Run: `cd /Users/lap15188/Documents/ai-suport && .venv/bin/python -m unittest discover -s apps/merchant_workflow_agent -p 'test_*.py' -v`
Expected: PASS (all tests so far)

- [ ] **Step 5: Commit**

```bash
git add apps/merchant_workflow_agent/routers/kb.py apps/merchant_workflow_agent/templates/kb.html apps/merchant_workflow_agent/templates/login.html apps/merchant_workflow_agent/tests/test_kb_router_helpers.py
git commit -m "feat(merchant-agent): add /kb and /kb/stream router with SSE helpers"
```

---

### Task 7: `app.py` — FastAPI app wiring, login/logout, static mount

**Files:**
- Create: `apps/merchant_workflow_agent/app.py`
- Create: `apps/merchant_workflow_agent/static/style.css` (minimal, can reuse CE's base rules at small scope)
- Test: `apps/merchant_workflow_agent/tests/test_kb_stream.py`

**Interfaces:**
- Consumes: `app_paths.APP_DIR`; `web_core.NotAuthenticated`, `render`, `flash`; `routers.kb.router` (imported as `kb_router`).
- Produces: `app: FastAPI` — the ASGI app object `uvicorn app:app --app-dir apps/merchant_workflow_agent` serves.

- [ ] **Step 1: Write the failing test**

```python
# apps/merchant_workflow_agent/tests/test_kb_stream.py
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

import app as webapp


class TestLoginRequired(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(webapp.app)

    def test_kb_redirects_to_login_when_not_authenticated(self):
        resp = self.client.get("/kb", follow_redirects=False)
        self.assertEqual(resp.status_code, 302)
        self.assertTrue(resp.headers["location"].startswith("/login"))

    def test_login_wrong_password_flashes_error(self):
        resp = self.client.post(
            "/login", data={"username": "admin", "password": "wrong", "next": "/kb"},
            follow_redirects=False,
        )
        self.assertEqual(resp.status_code, 302)
        self.assertTrue(resp.headers["location"].startswith("/login"))


class TestKbStream(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(webapp.app)
        self.client.post(
            "/login",
            data={"username": webapp.WEB_USER, "password": webapp.WEB_PASSWORD, "next": "/kb"},
        )

    @patch("routers.kb.llm.answer_question_stream")
    @patch("routers.kb.assistant.gather_context")
    def test_stream_emits_sources_delta_done(self, mock_gather, mock_stream):
        mock_gather.return_value = (
            [{"label": "Confluence — Settlement V4", "body": "nội dung", "url": "https://x/1"}],
            [{"id": "1", "title": "Settlement V4", "url": "https://x/1", "space": "PD"}],
        )
        mock_stream.return_value = iter([
            "Đây là câu trả lời.\n",
            f"{webapp.llm.SOURCES_MARKER}\n- Confluence — Settlement V4\n",
        ])

        resp = self.client.get("/kb/stream?q=settlement+v4")
        self.assertEqual(resp.status_code, 200)
        body = resp.text
        self.assertIn("event: sources", body)
        self.assertIn("event: delta", body)
        self.assertIn("event: done", body)
        self.assertIn("Settlement V4", body)

    def test_stream_requires_question(self):
        resp = self.client.get("/kb/stream?q=")
        self.assertEqual(resp.status_code, 400)


if __name__ == "__main__":
    unittest.main()
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd /Users/lap15188/Documents/ai-suport && .venv/bin/python -m unittest discover -s apps/merchant_workflow_agent -p 'test_*.py' -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'app'`

- [ ] **Step 3: Write minimal implementation**

```python
# apps/merchant_workflow_agent/app.py
"""Merchant Ops Agent — giao diện web cho team Merchant Operation: trợ lý tri thức AI."""

import os

from fastapi import FastAPI, Request, Form
from fastapi.responses import RedirectResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.sessions import SessionMiddleware

from app_paths import APP_DIR
from web_core import render, flash, NotAuthenticated
from routers.kb import router as kb_router
from services import llm  # re-exported for tests (webapp.llm.SOURCES_MARKER)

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


@app.exception_handler(NotAuthenticated)
async def auth_exception_handler(request: Request, exc: NotAuthenticated):
    return RedirectResponse(url=f"/login?next={request.url.path}", status_code=302)


app.include_router(kb_router)


@app.get("/")
async def root():
    return RedirectResponse(url="/kb", status_code=302)


@app.get("/login")
async def login_form(request: Request, next: str = "/kb"):
    if request.session.get("user"):
        return RedirectResponse(url=next or "/kb", status_code=302)
    return render(request, "login.html", next=next)


@app.post("/login")
async def login_submit(request: Request, username: str = Form(...), password: str = Form(...), next: str = Form("/kb")):
    if username == WEB_USER and password == WEB_PASSWORD:
        request.session["user"] = username
        return RedirectResponse(url=next or "/kb", status_code=302)
    flash(request, "Sai tài khoản hoặc mật khẩu.", "error")
    return RedirectResponse(url=f"/login?next={next}", status_code=302)


@app.get("/logout")
async def logout(request: Request):
    request.session.clear()
    return RedirectResponse(url="/login", status_code=302)
```

```css
/* apps/merchant_workflow_agent/static/style.css */
body { font-family: -apple-system, system-ui, sans-serif; margin: 0; background: #0f1115; color: #e5e7eb; }
.app-shell { display: flex; min-height: 100vh; }
.sidebar { width: 220px; background: #161a22; padding: 16px; display: flex; flex-direction: column; gap: 16px; }
.sidebar-brand a { color: #e5e7eb; text-decoration: none; font-weight: 700; }
.sidenav a { display: block; padding: 8px 10px; border-radius: 6px; color: #cbd5e1; text-decoration: none; }
.sidenav a.active { background: #1f2430; color: #fff; }
.sidebar-footer { margin-top: auto; display: flex; justify-content: space-between; font-size: 12px; }
.main-content { flex: 1; padding: 24px; max-width: 900px; }
.card { background: #161a22; border-radius: 10px; padding: 20px; margin-top: 16px; }
.toolbar { display: flex; gap: 8px; }
.btn { background: #3b82f6; color: #fff; border: none; border-radius: 6px; padding: 10px 16px; cursor: pointer; }
.muted { color: #94a3b8; }
input[type=text], input[type=password] { background: #0f1115; border: 1px solid #2a2f3a; color: #e5e7eb; border-radius: 6px; padding: 8px 10px; }
.flash { padding: 10px 14px; border-radius: 6px; margin-bottom: 12px; }
.flash-error { background: #3b1d1d; color: #fca5a5; }
.flash-info { background: #1d2a3b; color: #93c5fd; }
.login-wrap { display: flex; align-items: center; justify-content: center; min-height: 100vh; }
.login-card { width: 320px; }
.form-row { margin-bottom: 12px; display: flex; flex-direction: column; gap: 4px; }
.answer-prose { line-height: 1.6; }
```

- [ ] **Step 4: Run test to verify it passes**

Run: `cd /Users/lap15188/Documents/ai-suport && .venv/bin/python -m unittest discover -s apps/merchant_workflow_agent -p 'test_*.py' -v`
Expected: PASS (all tests, all 7 tasks)

Note: the test file sets `WEB_PASSWORD`/`WEB_SECRET_KEY` implicitly by relying on the repo-root `.env` already being loaded into the process environment before `app.py` is imported (same assumption `ce_workflow_agent`'s own `test_kb_stream.py` makes — `.venv/bin/python` picks up `.env` via the same mechanism CE's test suite already depends on in CI/local runs). If `WEB_PASSWORD`/`WEB_SECRET_KEY` are not present in the environment when running this test in isolation, export them first, e.g. `export WEB_PASSWORD=x WEB_SECRET_KEY=y` before the test command, matching how CE's suite is run.

- [ ] **Step 5: Commit**

```bash
git add apps/merchant_workflow_agent/app.py apps/merchant_workflow_agent/static/style.css apps/merchant_workflow_agent/tests/test_kb_stream.py
git commit -m "feat(merchant-agent): wire FastAPI app with login/logout and KB router"
```

---

### Task 8: Compileall + lint check, `README.md` stub for the new app

**Files:**
- Create: `apps/merchant_workflow_agent/README.md`

**Interfaces:**
- None (documentation only, no new code interfaces).

- [ ] **Step 1: Run full verification**

```bash
cd /Users/lap15188/Documents/ai-suport
.venv/bin/python -m unittest discover -s apps/merchant_workflow_agent -p 'test_*.py'
.venv/bin/python -m compileall -q apps/merchant_workflow_agent
ruff check apps/merchant_workflow_agent
```

Expected: all pass, 0 ruff errors (if ruff flags anything, fix inline before continuing — do not suppress with `noqa` except the existing `sys.path.insert` pattern already used, which CE's own `service_confluence.py` also needs `# noqa: E402` for, per Task 3's code above).

- [ ] **Step 2: Write the README**

```markdown
# Merchant Ops Agent

Web app nội bộ cho team Merchant Operation — trợ lý tri thức (Knowledge/KB) tra
cứu Confluence cây con "[Merchant] Merchant Platform" (ancestor page id
`67704481`, space PD). Kiến trúc mirror `apps/ce_workflow_agent`'s `/kb` 1-1 (xem
`docs/superpowers/specs/2026-12-14-merchant-operation-knowledge-assistant-design.md`),
scope khác: CQL `ancestor = 67704481` thay vì `space in (PD, DOCS)`.

v1 chỉ có Knowledge assistant — không có TestLink/Jira/automation.

## Chạy

```bash
cd /Users/lap15188/Documents/ai-suport
source .venv/bin/activate
.venv/bin/uvicorn app:app --host 0.0.0.0 --port 8801 --app-dir apps/merchant_workflow_agent
```

Dùng chung `.env` ở repo root với `ce_workflow_agent` (`WEB_USER`/`WEB_PASSWORD`/
`WEB_SECRET_KEY`/`CONFLUENCE_URL`/`CONFLUENCE_API_TOKEN`).

## Test

```bash
.venv/bin/python -m unittest discover -s apps/merchant_workflow_agent -p 'test_*.py'
```
```

- [ ] **Step 3: Commit**

```bash
git add apps/merchant_workflow_agent/README.md
git commit -m "docs(merchant-agent): add README for the new app"
```

---

## Self-Review

**Spec coverage:** Every component in `docs/superpowers/specs/2026-12-14-merchant-operation-knowledge-assistant-design.md` has a task — `app_paths.py` (Task 1), `web_core.py` (Task 2), `service_confluence.py` with ancestor CQL (Task 3), `llm.py` with new system prompt, streaming-only (Task 4), `assistant.py` (Task 5), `routers/kb.py` + templates (Task 6), `app.py` wiring with distinct port/session-cookie decided (Task 7), and operational docs (Task 8). Shared `.env` and shared `confluence_api.py` are honored (Task 3 imports it unmodified). Port 8801 and session cookie `mo_workflow_session` are both pinned in Global Constraints and Task 7.

**Placeholder scan:** No TBD/TODO/"similar to Task N" found — every step has literal code. The one deliberately-scoped omission (non-streaming `_run_claude`/`answer_question`) is explicitly justified in Global Constraints, not left vague.

**Type consistency:** `gather_context` → `(context_blocks, confluence_pages)` tuple shape is identical between Task 5's implementation and Task 6's router usage. `search_pages`/`get_page_text` signatures match between Task 3 and Task 5's mock patches. `answer_question_stream`/`parse_answer`/`SOURCES_MARKER` names match between Task 4 and Tasks 6/7. `_sse`/`_page_refs`/`_visible_answer`/`_used_pages` names match between Task 6's test and implementation.

## Execution Handoff

Plan complete and saved to `docs/superpowers/plans/2026-12-14-merchant-operation-knowledge-assistant.md`. Two execution options:

1. **Subagent-Driven (recommended)** — I dispatch a fresh subagent per task, review between tasks, fast iteration
2. **Inline Execution** — Execute tasks in this session using executing-plans, batch execution with checkpoints

Which approach?
