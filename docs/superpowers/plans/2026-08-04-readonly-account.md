# Read-only Account Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add a second, shared, read-only login to the CE Agent web app (`apps/ce_workflow_agent`) so more people can view pages and use search/CE Knowledge Q&A, while every mutating action (Jira comment, TestLink report, browser automation, QTM sync) stays blocked for that account.

**Architecture:** A `role` field (`"full"` / `"readonly"`) is added to the session at login. A new `require_write` FastAPI dependency (layered on top of the existing `require_login`) blocks the readonly role and is swapped into every one of the 26 existing mutating (`POST`) routes in place of `require_login`. `render()` (the shared template-context helper) exposes a `readonly` boolean to every template so mutating buttons/forms can hide themselves.

**Tech Stack:** FastAPI, Starlette `SessionMiddleware`, Jinja2 (`fastapi.templating`), Python stdlib `unittest`.

## Global Constraints

- Spec: `docs/superpowers/specs/2026-08-04-readonly-account-design.md` — read it before starting; every task below implements one section of it.
- One more shared credential pair (`WEB_READONLY_USER`/`WEB_READONLY_PASSWORD`), same pattern as the existing `WEB_USER`/`WEB_PASSWORD` — no user database, no per-person accounts.
- Read-only role = every current `GET` route stays open; every current `POST` route gets blocked. No route is special-cased either direction.
- Server-side enforcement (`require_write`) is the actual security boundary; template hiding is UX only, never a substitute for it.
- Follow the existing test convention: `.venv/bin/python -m unittest discover -s apps/ce_workflow_agent -p 'test_*.py'`, `.venv/bin/python -m compileall -q apps/ce_workflow_agent packages/ce_clients`, `git diff --check` — run these after every task.
- This codebase's tests never use `fastapi.testclient.TestClient` — they import `app.py` directly and call route coroutines/functions with a stub `Request` object, passing dependency results (e.g. `user=`) as plain kwargs. Follow that existing pattern (see `test_test_data_factory_route.py`) rather than introducing `TestClient`.

---

## File Structure

- Modify: `apps/ce_workflow_agent/app.py` — env vars, `ReadOnlyForbidden` exception, `require_write` dependency, `/login` role wiring, `render()` readonly flag, 26 route signatures.
- Modify: `.env`, `.env.example` — new `WEB_READONLY_USER`/`WEB_READONLY_PASSWORD` vars.
- Modify: `CLAUDE.md` — document the two new env vars.
- Create: `apps/ce_workflow_agent/test_readonly_access.py` — auth core + route-wiring + render-flag tests (Tasks 1–3).
- Modify: `apps/ce_workflow_agent/templates/jira_detail.html`, `plan_new.html`, `templates/tabs/builds.html`, `templates/tabs/cases.html`, `templates/tabs/result.html` — hide plain `<form>`-based mutating actions (Task 4).
- Modify: `apps/ce_workflow_agent/templates/test_design.html`, `quality_time_machine.html`, `feature_detail.html` — hide mutating buttons/forms, including JS-`fetch`-driven ones (Task 5).
- Create: `apps/ce_workflow_agent/test_readonly_templates.py` — template-string assertions for Tasks 4–5 (same style as `test_loading_ui.py`).

---

### Task 1: Core auth — env vars, session role, `require_write` dependency

**Files:**
- Modify: `apps/ce_workflow_agent/app.py:39-48` (env vars), `apps/ce_workflow_agent/app.py:60-73` (exceptions + dependencies), `apps/ce_workflow_agent/app.py:104-110` (`/login` POST)
- Modify: `.env`, `.env.example`, `CLAUDE.md`
- Test: `apps/ce_workflow_agent/test_readonly_access.py` (new file)

**Interfaces:**
- Produces: `webapp.WEB_READONLY_USER: str`, `webapp.WEB_READONLY_PASSWORD: str`, `webapp.ReadOnlyForbidden` (exception class), `webapp.require_write(request: Request, user: str = Depends(require_login)) -> str`, `webapp.readonly_exception_handler(request, exc) -> RedirectResponse`. `request.session["role"]` is set to `"full"` or `"readonly"` by `login_submit`.
- Consumes: existing `webapp.require_login`, `webapp.flash`, `webapp.WEB_USER`, `webapp.WEB_PASSWORD`.

- [ ] **Step 1: Write the failing tests**

Create `apps/ce_workflow_agent/test_readonly_access.py`:

```python
import os
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

APP_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(APP_DIR))
os.environ.setdefault("WEB_PASSWORD", "test-password")
os.environ.setdefault("WEB_SECRET_KEY", "test-secret-key")

import app as webapp  # noqa: E402


class _RequestStub:
    def __init__(self, session=None, form_data=None, headers=None):
        self.session = session if session is not None else {}
        self._form_data = form_data or {}
        self.headers = headers or {}

    async def form(self):
        return self._form_data


class LoginSetsRoleTest(unittest.IsolatedAsyncioTestCase):
    async def test_full_account_login_sets_role_full(self):
        request = _RequestStub()
        await webapp.login_submit(request, username=webapp.WEB_USER, password=webapp.WEB_PASSWORD, next="/kb")
        self.assertEqual(request.session.get("role"), "full")

    async def test_readonly_account_login_sets_role_readonly(self):
        with patch.object(webapp, "WEB_READONLY_USER", "qc"), \
             patch.object(webapp, "WEB_READONLY_PASSWORD", "1234"):
            request = _RequestStub()
            await webapp.login_submit(request, username="qc", password="1234", next="/kb")
        self.assertEqual(request.session.get("role"), "readonly")

    async def test_readonly_login_disabled_when_env_unset(self):
        with patch.object(webapp, "WEB_READONLY_USER", ""), \
             patch.object(webapp, "WEB_READONLY_PASSWORD", ""):
            request = _RequestStub()
            await webapp.login_submit(request, username="qc", password="1234", next="/kb")
        self.assertNotIn("role", request.session)

    async def test_wrong_password_does_not_set_session(self):
        request = _RequestStub()
        await webapp.login_submit(request, username=webapp.WEB_USER, password="wrong", next="/kb")
        self.assertNotIn("user", request.session)


class RequireWriteTest(unittest.TestCase):
    def test_readonly_role_is_blocked(self):
        request = _RequestStub(session={"user": "qc", "role": "readonly"})
        with self.assertRaises(webapp.ReadOnlyForbidden):
            webapp.require_write(request, user="qc")

    def test_full_role_is_allowed(self):
        request = _RequestStub(session={"user": "admin", "role": "full"})
        result = webapp.require_write(request, user="admin")
        self.assertEqual(result, "admin")


class ReadonlyExceptionHandlerTest(unittest.IsolatedAsyncioTestCase):
    async def test_redirects_back_and_flashes_error(self):
        request = _RequestStub(session={}, headers={"referer": "/jira/PCPOP-1"})
        response = await webapp.readonly_exception_handler(request, webapp.ReadOnlyForbidden())
        self.assertEqual(response.status_code, 303)
        self.assertEqual(response.headers["location"], "/jira/PCPOP-1")
        self.assertEqual(request.session["_flashes"][0]["category"], "error")


if __name__ == "__main__":
    unittest.main()
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `.venv/bin/python -m unittest apps.ce_workflow_agent.test_readonly_access -v` (run from repo root; or `cd apps/ce_workflow_agent && ../../.venv/bin/python -m unittest test_readonly_access -v`)
Expected: FAIL — `AttributeError: module 'app' has no attribute 'require_write'` (and related failures for `WEB_READONLY_USER`, `ReadOnlyForbidden`, `readonly_exception_handler`, and `role` never being set).

- [ ] **Step 3: Implement — env vars**

In `apps/ce_workflow_agent/app.py`, replace lines 39-48:

```python
WEB_USER = os.getenv("WEB_USER", "admin")
WEB_PASSWORD = os.getenv("WEB_PASSWORD", "")
WEB_SECRET_KEY = os.getenv("WEB_SECRET_KEY", "")

if not WEB_PASSWORD:
    raise RuntimeError(
        "WEB_PASSWORD chưa được set. Thêm WEB_USER / WEB_PASSWORD / WEB_SECRET_KEY vào file .env ở project root."
    )
if not WEB_SECRET_KEY:
    raise RuntimeError("WEB_SECRET_KEY chưa được set. Thêm 1 chuỗi ngẫu nhiên bất kỳ vào .env.")
```

with:

```python
WEB_USER = os.getenv("WEB_USER", "admin")
WEB_PASSWORD = os.getenv("WEB_PASSWORD", "")
WEB_SECRET_KEY = os.getenv("WEB_SECRET_KEY", "")
WEB_READONLY_USER = os.getenv("WEB_READONLY_USER", "")
WEB_READONLY_PASSWORD = os.getenv("WEB_READONLY_PASSWORD", "")

if not WEB_PASSWORD:
    raise RuntimeError(
        "WEB_PASSWORD chưa được set. Thêm WEB_USER / WEB_PASSWORD / WEB_SECRET_KEY vào file .env ở project root."
    )
if not WEB_SECRET_KEY:
    raise RuntimeError("WEB_SECRET_KEY chưa được set. Thêm 1 chuỗi ngẫu nhiên bất kỳ vào .env.")
```

- [ ] **Step 4: Implement — `ReadOnlyForbidden` + handler + `require_write`**

Replace lines 60-73:

```python
class NotAuthenticated(Exception):
    pass


@app.exception_handler(NotAuthenticated)
async def auth_exception_handler(request: Request, exc: NotAuthenticated):
    return RedirectResponse(url=f"/login?next={request.url.path}", status_code=302)


def require_login(request: Request) -> str:
    user = request.session.get("user")
    if not user:
        raise NotAuthenticated()
    return user
```

with:

```python
class NotAuthenticated(Exception):
    pass


@app.exception_handler(NotAuthenticated)
async def auth_exception_handler(request: Request, exc: NotAuthenticated):
    return RedirectResponse(url=f"/login?next={request.url.path}", status_code=302)


class ReadOnlyForbidden(Exception):
    pass


@app.exception_handler(ReadOnlyForbidden)
async def readonly_exception_handler(request: Request, exc: ReadOnlyForbidden):
    flash(request, "Tài khoản chỉ xem, không có quyền thực hiện thao tác này.", "error")
    referer = request.headers.get("referer") or "/"
    return RedirectResponse(url=referer, status_code=303)


def require_login(request: Request) -> str:
    user = request.session.get("user")
    if not user:
        raise NotAuthenticated()
    return user


def require_write(request: Request, user: str = Depends(require_login)) -> str:
    if request.session.get("role") == "readonly":
        raise ReadOnlyForbidden()
    return user
```

(`flash` is defined further down the file at module load time already, so referencing it inside `readonly_exception_handler` — which only runs per-request, after the whole module has loaded — is safe.)

- [ ] **Step 5: Implement — `/login` sets `role`**

Replace lines 104-110:

```python
@app.post("/login")
async def login_submit(request: Request, username: str = Form(...), password: str = Form(...), next: str = Form("/kb")):
    if username == WEB_USER and password == WEB_PASSWORD:
        request.session["user"] = username
        return RedirectResponse(url=next or "/kb", status_code=302)
    flash(request, "Sai tài khoản hoặc mật khẩu.", "error")
    return RedirectResponse(url=f"/login?next={next}", status_code=302)
```

with:

```python
@app.post("/login")
async def login_submit(request: Request, username: str = Form(...), password: str = Form(...), next: str = Form("/kb")):
    if username == WEB_USER and password == WEB_PASSWORD:
        request.session["user"] = username
        request.session["role"] = "full"
        return RedirectResponse(url=next or "/kb", status_code=302)
    if WEB_READONLY_USER and WEB_READONLY_PASSWORD and username == WEB_READONLY_USER and password == WEB_READONLY_PASSWORD:
        request.session["user"] = username
        request.session["role"] = "readonly"
        return RedirectResponse(url=next or "/kb", status_code=302)
    flash(request, "Sai tài khoản hoặc mật khẩu.", "error")
    return RedirectResponse(url=f"/login?next={next}", status_code=302)
```

- [ ] **Step 6: Run tests to verify they pass**

Run: `cd apps/ce_workflow_agent && ../../.venv/bin/python -m unittest test_readonly_access -v`
Expected: all tests in `test_readonly_access.py` PASS.

- [ ] **Step 7: Add the real credentials + document the vars**

In `.env` (repo root, gitignored), add after the `WEB_SECRET_KEY=...` line in the "CE Workflow Agent" section:

```
WEB_READONLY_USER=qc
WEB_READONLY_PASSWORD=1234
```

In `.env.example`, add after line 19 (`WEB_SECRET_KEY=replace-with-a-long-random-value`):

```
WEB_READONLY_USER=replace-me
WEB_READONLY_PASSWORD=replace-me
```

In `CLAUDE.md`, in the `.env` code block under "Environment", add after the `WEB_SECRET_KEY=...` line:

```
WEB_READONLY_USER=...          # optional 2nd shared login, view/search-only — no mutating actions
WEB_READONLY_PASSWORD=...      # leave both unset to disable the read-only login entirely
```

- [ ] **Step 8: Run full verification**

Run:
```bash
.venv/bin/python -m compileall -q apps/ce_workflow_agent packages/ce_clients
.venv/bin/python -m unittest discover -s apps/ce_workflow_agent -p 'test_*.py'
git diff --check
```
Expected: no compile errors, all existing + new tests pass, no whitespace errors.

- [ ] **Step 9: Commit**

```bash
git add apps/ce_workflow_agent/app.py apps/ce_workflow_agent/test_readonly_access.py .env.example CLAUDE.md
git commit -m "feat: add read-only account auth core (require_write, session role)"
```

(`.env` is gitignored — it will not be staged by this command; that's expected.)

---

### Task 2: Wire `require_write` into all 26 mutating routes

**Files:**
- Modify: `apps/ce_workflow_agent/app.py` (26 route signatures — exact locations below, found by unique surrounding code, not line number, since Task 1 shifted every line number after line ~48)
- Test: `apps/ce_workflow_agent/test_readonly_access.py` (extend)

**Interfaces:**
- Consumes: `webapp.require_write` from Task 1.
- Produces: nothing new — every mutating route now depends on `require_write` instead of `require_login`.

- [ ] **Step 1: Write the failing test**

Append to `apps/ce_workflow_agent/test_readonly_access.py`:

```python
import inspect


MUTATING_ROUTE_FUNCS = [
    "plan_new_submit",
    "create_build",
    "create_build_triplet",
    "add_cases",
    "create_case",
    "report_result",
    "report_bulk",
    "jira_add_comment",
    "test_design_preview",
    "test_design_comment",
    "quality_time_machine_sync_teams",
    "quality_time_machine_analyze",
    "quality_time_machine_context",
    "quality_time_machine_gitlab_context",
    "quality_time_machine_feedback",
    "quality_time_machine_sync_jira",
    "quality_time_machine_sync_testlink",
    "feature_create_test_data_pack",
    "feature_verify_test_data_pack",
    "outapp_regression_create",
    "outapp_regression_submit_documents",
    "outapp_regression_check_and_approve",
    "freeze_balance_regression_run",
    "money_recovery_regression_run",
    "user_query_regression_run",
    "tpe_transaction_regression_run",
]


class MutatingRoutesRequireWriteTest(unittest.TestCase):
    def test_every_mutating_route_depends_on_require_write(self):
        for name in MUTATING_ROUTE_FUNCS:
            with self.subTest(route=name):
                func = getattr(webapp, name)
                sig = inspect.signature(func)
                user_param = sig.parameters.get("user")
                self.assertIsNotNone(user_param, f"{name} has no 'user' parameter")
                self.assertIs(
                    user_param.default.dependency, webapp.require_write,
                    f"{name} still depends on {user_param.default.dependency.__name__}, expected require_write",
                )
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd apps/ce_workflow_agent && ../../.venv/bin/python -m unittest test_readonly_access.MutatingRoutesRequireWriteTest -v`
Expected: FAIL — 26 subtest failures, each `AssertionError: ... still depends on require_login, expected require_write`.

- [ ] **Step 3: Implement — swap `Depends(require_login)` → `Depends(require_write)` in each of the 26 routes**

Each edit below replaces the exact existing signature (unique by its `Form(...)` fields — locate by content, not line number) with the same signature except the `user` parameter's dependency:

```python
# /plans/new
async def plan_new_submit(request: Request, project_name: str = Form(...), name: str = Form(...),
                           notes: str = Form(""), user: str = Depends(require_login)):
# becomes
async def plan_new_submit(request: Request, project_name: str = Form(...), name: str = Form(...),
                           notes: str = Form(""), user: str = Depends(require_write)):
```
```python
# /plans/{plan_id}/builds
async def create_build(request: Request, plan_id: str, project_id: str = Form(""),
                        name: str = Form(...), notes: str = Form(""),
                        user: str = Depends(require_login)):
# becomes
async def create_build(request: Request, plan_id: str, project_id: str = Form(""),
                        name: str = Form(...), notes: str = Form(""),
                        user: str = Depends(require_write)):
```
```python
# /plans/{plan_id}/builds/triplet
async def create_build_triplet(request: Request, plan_id: str, project_id: str = Form(""),
                                task_id: str = Form(...), notes: str = Form(""),
                                user: str = Depends(require_login)):
# becomes
async def create_build_triplet(request: Request, plan_id: str, project_id: str = Form(""),
                                task_id: str = Form(...), notes: str = Form(""),
                                user: str = Depends(require_write)):
```
```python
# /plans/{plan_id}/cases/add
async def add_cases(request: Request, plan_id: str, project_id: str = Form(...),
                     suite_id: str = Form(...), version: str = Form(""),
                     user: str = Depends(require_login)):
# becomes
async def add_cases(request: Request, plan_id: str, project_id: str = Form(...),
                     suite_id: str = Form(...), version: str = Form(""),
                     user: str = Depends(require_write)):
```
```python
# /plans/{plan_id}/cases/create
async def create_case(request: Request, plan_id: str, project_id: str = Form(...),
                       suite_id: str = Form(...), name: str = Form(...),
                       summary: str = Form(""), preconditions: str = Form(""),
                       importance: str = Form("2"), execution_type: str = Form("1"),
                       steps_json: str = Form(""), user: str = Depends(require_login)):
# becomes
async def create_case(request: Request, plan_id: str, project_id: str = Form(...),
                       suite_id: str = Form(...), name: str = Form(...),
                       summary: str = Form(""), preconditions: str = Form(""),
                       importance: str = Form("2"), execution_type: str = Form("1"),
                       steps_json: str = Form(""), user: str = Depends(require_write)):
```
```python
# /plans/{plan_id}/report-result
async def report_result(request: Request, plan_id: str, project_id: str = Form(""),
                         build_id: str = Form(...), external_id: str = Form(""),
                         status: str = Form(...), notes: str = Form(""),
                         user: str = Depends(require_login)):
# becomes
async def report_result(request: Request, plan_id: str, project_id: str = Form(""),
                         build_id: str = Form(...), external_id: str = Form(""),
                         status: str = Form(...), notes: str = Form(""),
                         user: str = Depends(require_write)):
```
```python
# /plans/{plan_id}/report-bulk
async def report_bulk(request: Request, plan_id: str, project_id: str = Form(""),
                       items_json: str = Form(...), user: str = Depends(require_login)):
# becomes
async def report_bulk(request: Request, plan_id: str, project_id: str = Form(""),
                       items_json: str = Form(...), user: str = Depends(require_write)):
```
```python
# /jira/{key}/comment
async def jira_add_comment(request: Request, key: str, body: str = Form(...),
                            user: str = Depends(require_login)):
# becomes
async def jira_add_comment(request: Request, key: str, body: str = Form(...),
                            user: str = Depends(require_write)):
```
```python
# /test-design/preview
async def test_design_preview(body: str = Form(...), user: str = Depends(require_login)):
# becomes
async def test_design_preview(body: str = Form(...), user: str = Depends(require_write)):
```
```python
# /test-design/comment
async def test_design_comment(key: str = Form(...), body: str = Form(...), user: str = Depends(require_login)):
# becomes
async def test_design_comment(key: str = Form(...), body: str = Form(...), user: str = Depends(require_write)):
```
```python
# /quality-time-machine/sync-teams
async def quality_time_machine_sync_teams(
    request: Request,
    issue_key: str = Form(""),
    context_id: str = Form(""),
    user: str = Depends(require_login),
):
# becomes
async def quality_time_machine_sync_teams(
    request: Request,
    issue_key: str = Form(""),
    context_id: str = Form(""),
    user: str = Depends(require_write),
):
```
```python
# /quality-time-machine/analyze
async def quality_time_machine_analyze(
    request: Request,
    issue_key: str = Form(...),
    mr_reference: str = Form(""),
    change_context: str = Form(""),
    existing_context_id: str = Form(""),
    refresh: str = Form(""),
    user: str = Depends(require_login),
):
# becomes
async def quality_time_machine_analyze(
    request: Request,
    issue_key: str = Form(...),
    mr_reference: str = Form(""),
    change_context: str = Form(""),
    existing_context_id: str = Form(""),
    refresh: str = Form(""),
    user: str = Depends(require_write),
):
```
```python
# /quality-time-machine/context
async def quality_time_machine_context(
    request: Request,
    issue_key: str = Form(...),
    change_context: str = Form(...),
    user: str = Depends(require_login),
):
# becomes
async def quality_time_machine_context(
    request: Request,
    issue_key: str = Form(...),
    change_context: str = Form(...),
    user: str = Depends(require_write),
):
```
```python
# /quality-time-machine/gitlab-context
async def quality_time_machine_gitlab_context(
    request: Request,
    issue_key: str = Form(...),
    mr_reference: str = Form(...),
    user: str = Depends(require_login),
):
# becomes
async def quality_time_machine_gitlab_context(
    request: Request,
    issue_key: str = Form(...),
    mr_reference: str = Form(...),
    user: str = Depends(require_write),
):
```
```python
# /quality-time-machine/feedback
async def quality_time_machine_feedback(
    request: Request,
    issue_key: str = Form(...),
    fingerprint: str = Form(...),
    version: int = Form(...),
    outcome: str = Form(...),
    confirmed_risk_ids: list[str] = Form(default=[]),
    actual_issue_url: str = Form(""),
    notes: str = Form(""),
    context_id: str = Form(""),
    user: str = Depends(require_login),
):
# becomes
async def quality_time_machine_feedback(
    request: Request,
    issue_key: str = Form(...),
    fingerprint: str = Form(...),
    version: int = Form(...),
    outcome: str = Form(...),
    confirmed_risk_ids: list[str] = Form(default=[]),
    actual_issue_url: str = Form(""),
    notes: str = Form(""),
    context_id: str = Form(""),
    user: str = Depends(require_write),
):
```
```python
# /quality-time-machine/sync-jira
async def quality_time_machine_sync_jira(
    request: Request,
    issue_key: str = Form(...),
    fingerprint: str = Form(...),
    version: int = Form(...),
    context_id: str = Form(""),
    user: str = Depends(require_login),
):
# becomes
async def quality_time_machine_sync_jira(
    request: Request,
    issue_key: str = Form(...),
    fingerprint: str = Form(...),
    version: int = Form(...),
    context_id: str = Form(""),
    user: str = Depends(require_write),
):
```
```python
# /quality-time-machine/sync-testlink
async def quality_time_machine_sync_testlink(
    request: Request,
    issue_key: str = Form(...),
    fingerprint: str = Form(...),
    version: int = Form(...),
    project_id: str = Form(...),
    suite_id: str = Form(...),
    context_id: str = Form(""),
    user: str = Depends(require_login),
):
# becomes
async def quality_time_machine_sync_testlink(
    request: Request,
    issue_key: str = Form(...),
    fingerprint: str = Form(...),
    version: int = Form(...),
    project_id: str = Form(...),
    suite_id: str = Form(...),
    context_id: str = Form(""),
    user: str = Depends(require_write),
):
```
```python
# /features/{slug}/test-data
async def feature_create_test_data_pack(
    request: Request,
    slug: str,
    user: str = Depends(require_login),
):
# becomes
async def feature_create_test_data_pack(
    request: Request,
    slug: str,
    user: str = Depends(require_write),
):
```
```python
# /features/{slug}/test-data/{pack_id}/verify
async def feature_verify_test_data_pack(
    request: Request,
    slug: str,
    pack_id: str,
    user: str = Depends(require_login),
):
# becomes
async def feature_verify_test_data_pack(
    request: Request,
    slug: str,
    pack_id: str,
    user: str = Depends(require_write),
):
```
```python
# /features/outapp-ticket/regression/{tc_id}/create
async def outapp_regression_create(tc_id: str, mode: str = Form("browser"), user: str = Depends(require_login)):
# becomes
async def outapp_regression_create(tc_id: str, mode: str = Form("browser"), user: str = Depends(require_write)):
```
```python
# /features/outapp-ticket/regression/{tc_id}/submit-documents
async def outapp_regression_submit_documents(tc_id: str, ticket_id: str = Form(...), mode: str = Form("browser"),
                                              user: str = Depends(require_login)):
# becomes
async def outapp_regression_submit_documents(tc_id: str, ticket_id: str = Form(...), mode: str = Form("browser"),
                                              user: str = Depends(require_write)):
```
```python
# /features/outapp-ticket/regression/{tc_id}/check-and-approve
async def outapp_regression_check_and_approve(tc_id: str, ticket_id: str = Form(...), mode: str = Form("browser"),
                                               user: str = Depends(require_login)):
# becomes
async def outapp_regression_check_and_approve(tc_id: str, ticket_id: str = Form(...), mode: str = Form("browser"),
                                               user: str = Depends(require_write)):
```
```python
# /features/freeze-balance/regression/{tc_id}/run
async def freeze_balance_regression_run(tc_id: str, user: str = Depends(require_login)):
# becomes
async def freeze_balance_regression_run(tc_id: str, user: str = Depends(require_write)):
```
```python
# /features/money-recovery/regression/{tc_id}/run
async def money_recovery_regression_run(tc_id: str, user: str = Depends(require_login)):
# becomes
async def money_recovery_regression_run(tc_id: str, user: str = Depends(require_write)):
```
```python
# /features/user-query/regression/{tc_id}/run
async def user_query_regression_run(tc_id: str, user: str = Depends(require_login)):
# becomes
async def user_query_regression_run(tc_id: str, user: str = Depends(require_write)):
```
```python
# /features/tpe-transaction/regression/{tc_id}/run
async def tpe_transaction_regression_run(tc_id: str, user: str = Depends(require_login)):
# becomes
async def tpe_transaction_regression_run(tc_id: str, user: str = Depends(require_write)):
```

After this step, confirm no mutating route was missed and no `GET` route was accidentally touched:

```bash
grep -c "Depends(require_login)" apps/ce_workflow_agent/app.py   # should be lower than before, but > 0 (GET routes remain)
grep -c "Depends(require_write)" apps/ce_workflow_agent/app.py   # should be 26
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `cd apps/ce_workflow_agent && ../../.venv/bin/python -m unittest test_readonly_access -v`
Expected: all tests PASS, including all 26 subtests in `MutatingRoutesRequireWriteTest`.

- [ ] **Step 5: Run full verification**

```bash
.venv/bin/python -m compileall -q apps/ce_workflow_agent packages/ce_clients
.venv/bin/python -m unittest discover -s apps/ce_workflow_agent -p 'test_*.py'
git diff --check
```

- [ ] **Step 6: Commit**

```bash
git add apps/ce_workflow_agent/app.py apps/ce_workflow_agent/test_readonly_access.py
git commit -m "feat: gate all mutating routes behind require_write"
```

---

### Task 3: Inject `readonly` flag into `render()`

**Files:**
- Modify: `apps/ce_workflow_agent/app.py` (`render()` helper)
- Test: `apps/ce_workflow_agent/test_readonly_access.py` (extend)

**Interfaces:**
- Produces: every `render(request, name, **ctx)` call now includes `ctx["readonly"]` (bool) unless the caller explicitly overrides it via `ctx.setdefault` semantics (none currently do).
- Consumes: `request.session.get("role")`.

- [ ] **Step 1: Write the failing test**

Append to `apps/ce_workflow_agent/test_readonly_access.py`:

```python
class RenderInjectsReadonlyFlagTest(unittest.TestCase):
    def _render_and_capture_ctx(self, session):
        captured = {}

        def fake_template_response(request, name, ctx):
            captured.update(ctx)
            return "stub-response"

        request = _RequestStub(session=session)
        with patch.object(webapp.templates, "TemplateResponse", fake_template_response):
            webapp.render(request, "kb.html")
        return captured

    def test_readonly_flag_true_for_readonly_session(self):
        ctx = self._render_and_capture_ctx({"user": "qc", "role": "readonly"})
        self.assertTrue(ctx["readonly"])

    def test_readonly_flag_false_for_full_session(self):
        ctx = self._render_and_capture_ctx({"user": "admin", "role": "full"})
        self.assertFalse(ctx["readonly"])

    def test_readonly_flag_false_when_logged_out(self):
        ctx = self._render_and_capture_ctx({})
        self.assertFalse(ctx["readonly"])
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd apps/ce_workflow_agent && ../../.venv/bin/python -m unittest test_readonly_access.RenderInjectsReadonlyFlagTest -v`
Expected: FAIL — `KeyError: 'readonly'`.

- [ ] **Step 3: Implement**

Replace (now-shifted, locate by content) `render()`:

```python
def render(request: Request, name: str, **ctx):
    ctx.setdefault("flashes", pop_flashes(request))
    ctx.setdefault("user", request.session.get("user"))
    ctx.setdefault("section", "testlink")
    return templates.TemplateResponse(request, name, ctx)
```

with:

```python
def render(request: Request, name: str, **ctx):
    ctx.setdefault("flashes", pop_flashes(request))
    ctx.setdefault("user", request.session.get("user"))
    ctx.setdefault("readonly", request.session.get("role") == "readonly")
    ctx.setdefault("section", "testlink")
    return templates.TemplateResponse(request, name, ctx)
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `cd apps/ce_workflow_agent && ../../.venv/bin/python -m unittest test_readonly_access -v`
Expected: all tests PASS.

- [ ] **Step 5: Run full verification**

```bash
.venv/bin/python -m compileall -q apps/ce_workflow_agent packages/ce_clients
.venv/bin/python -m unittest discover -s apps/ce_workflow_agent -p 'test_*.py'
git diff --check
```

- [ ] **Step 6: Commit**

```bash
git add apps/ce_workflow_agent/app.py apps/ce_workflow_agent/test_readonly_access.py
git commit -m "feat: expose readonly flag to every template via render()"
```

---

### Task 4: Hide plain `<form>`-based mutating actions

Covers: `jira_detail.html`, `plan_new.html`, `templates/tabs/builds.html`, `templates/tabs/cases.html`, `templates/tabs/result.html`. All of these use native HTML `<form method="post">` — no JS/`fetch` involved — so wrapping in `{% if not readonly %}...{% endif %}` fully hides them.

**Files:**
- Modify: `apps/ce_workflow_agent/templates/jira_detail.html`
- Modify: `apps/ce_workflow_agent/templates/plan_new.html`
- Modify: `apps/ce_workflow_agent/templates/tabs/builds.html`
- Modify: `apps/ce_workflow_agent/templates/tabs/cases.html`
- Modify: `apps/ce_workflow_agent/templates/tabs/result.html`
- Test: `apps/ce_workflow_agent/test_readonly_templates.py` (new file)

**Interfaces:**
- Consumes: the `readonly` template variable produced by Task 3.

- [ ] **Step 1: Write the failing tests**

Create `apps/ce_workflow_agent/test_readonly_templates.py`:

```python
import unittest
from pathlib import Path


APP_DIR = Path(__file__).resolve().parent
TEMPLATES = APP_DIR / "templates"


class ReadonlyHidesFormTemplatesTest(unittest.TestCase):
    def read_template(self, relative_name: str) -> str:
        return (TEMPLATES / relative_name).read_text(encoding="utf-8")

    def test_jira_comment_form_is_gated(self):
        html = self.read_template("jira_detail.html")
        self.assertIn(
            '  {% if not readonly %}\n'
            '  <h3>Thêm comment</h3>\n'
            '  <form method="post" action="/jira/{{ issue.key }}/comment">',
            html,
        )
        self.assertIn(
            '    <button class="btn" type="submit">Comment</button>\n'
            '  </form>\n'
            '  {% endif %}',
            html,
        )

    def test_plan_new_form_is_gated(self):
        html = self.read_template("plan_new.html")
        self.assertIn(
            '  {% if not readonly %}\n'
            '  <form method="post" action="/plans/new">',
            html,
        )
        self.assertIn(
            '    <a class="btn secondary" href="/plans?project_id=&project_name={{ project_name }}">Hủy</a>\n'
            '  </form>\n'
            '  {% else %}\n'
            '  <p class="muted">Tài khoản chỉ xem không có quyền tạo Test Plan.</p>\n'
            '  {% endif %}',
            html,
        )

    def test_builds_forms_are_gated(self):
        html = self.read_template("tabs/builds.html")
        self.assertEqual(html.count("{% if not readonly %}"), 2)
        self.assertEqual(html.count("{% endif %}"), 2)
        self.assertIn(
            '    {% if not readonly %}\n'
            '    <form method="post" action="/plans/{{ plan_id }}/builds/triplet">',
            html,
        )
        self.assertIn(
            '    {% if not readonly %}\n'
            '    <form method="post" action="/plans/{{ plan_id }}/builds">',
            html,
        )

    def test_cases_forms_are_gated(self):
        html = self.read_template("tabs/cases.html")
        self.assertEqual(html.count("{% if not readonly %}"), 2)
        self.assertIn(
            '  {% if not readonly %}\n'
            '  <form method="post" action="/plans/{{ plan_id }}/cases/add"',
            html,
        )
        self.assertIn(
            '  {% if not readonly %}\n'
            '  <form method="post" action="/plans/{{ plan_id }}/cases/create">',
            html,
        )

    def test_result_forms_are_gated(self):
        html = self.read_template("tabs/result.html")
        self.assertEqual(html.count("{% if not readonly %}"), 2)
        self.assertIn(
            '    {% if not readonly %}\n'
            '    <form method="post" action="/plans/{{ plan_id }}/report-result">',
            html,
        )
        self.assertIn(
            '    {% if not readonly %}\n'
            '    <form method="post" action="/plans/{{ plan_id }}/report-bulk">',
            html,
        )


if __name__ == "__main__":
    unittest.main()
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `cd apps/ce_workflow_agent && ../../.venv/bin/python -m unittest test_readonly_templates -v`
Expected: FAIL — none of the templates contain `{% if not readonly %}` yet.

- [ ] **Step 3: Implement — `jira_detail.html`**

Replace:
```html
  <h3>Thêm comment</h3>
  <form method="post" action="/jira/{{ issue.key }}/comment">
    <div class="form-row">
      <textarea name="body" required placeholder="Nội dung comment..." style="min-height:120px"></textarea>
    </div>
    <button class="btn" type="submit">Comment</button>
  </form>
```
with:
```html
  {% if not readonly %}
  <h3>Thêm comment</h3>
  <form method="post" action="/jira/{{ issue.key }}/comment">
    <div class="form-row">
      <textarea name="body" required placeholder="Nội dung comment..." style="min-height:120px"></textarea>
    </div>
    <button class="btn" type="submit">Comment</button>
  </form>
  {% endif %}
```

- [ ] **Step 4: Implement — `plan_new.html`**

Replace:
```html
<div class="card" style="max-width:480px">
  <form method="post" action="/plans/new">
    <div class="form-row">
      <label>Tên Project</label>
      <input type="text" name="project_name" value="{{ project_name }}" required>
    </div>
    <div class="form-row">
      <label>Tên Test Plan</label>
      <input type="text" name="name" required placeholder="[OPF][UO] - Regression - Sprint 2026.07.B">
    </div>
    <div class="form-row">
      <label>Ghi chú</label>
      <textarea name="notes"></textarea>
    </div>
    <button class="btn" type="submit">Tạo Plan</button>
    <a class="btn secondary" href="/plans?project_id=&project_name={{ project_name }}">Hủy</a>
  </form>
</div>
```
with:
```html
<div class="card" style="max-width:480px">
  {% if not readonly %}
  <form method="post" action="/plans/new">
    <div class="form-row">
      <label>Tên Project</label>
      <input type="text" name="project_name" value="{{ project_name }}" required>
    </div>
    <div class="form-row">
      <label>Tên Test Plan</label>
      <input type="text" name="name" required placeholder="[OPF][UO] - Regression - Sprint 2026.07.B">
    </div>
    <div class="form-row">
      <label>Ghi chú</label>
      <textarea name="notes"></textarea>
    </div>
    <button class="btn" type="submit">Tạo Plan</button>
    <a class="btn secondary" href="/plans?project_id=&project_name={{ project_name }}">Hủy</a>
  </form>
  {% else %}
  <p class="muted">Tài khoản chỉ xem không có quyền tạo Test Plan.</p>
  {% endif %}
</div>
```

- [ ] **Step 5: Implement — `templates/tabs/builds.html`**

Replace the whole file content with the same content wrapped: the "Tạo 3 Build" card's `<form>` (currently lines 4-15) and the "Tạo 1 Build đơn" card's `<form>` (currently lines 20-31) each individually wrapped in `{% if not readonly %}...{% endif %}`, leaving the surrounding `<div class="card">`/`<h2>` and the read-only build list table untouched:

```html
<div class="grid-2">
  <div class="card">
    <h2>Tạo 3 Build cho 1 Task (QC / STG / PRD)</h2>
    {% if not readonly %}
    <form method="post" action="/plans/{{ plan_id }}/builds/triplet">
      <input type="hidden" name="project_id" value="{{ project_id }}">
      <div class="form-row">
        <label>Task ID (Jira key)</label>
        <input type="text" name="task_id" required placeholder="PCPOP-131375">
      </div>
      <div class="form-row">
        <label>Ghi chú (notes chung cho cả 3 build)</label>
        <textarea name="notes" placeholder="[TASK-ID] Summary từ Jira"></textarea>
      </div>
      <button class="btn" type="submit">Tạo 3 Build (QC F / STG R / PRD F)</button>
    </form>
    {% endif %}
  </div>

  <div class="card">
    <h2>Tạo 1 Build đơn</h2>
    {% if not readonly %}
    <form method="post" action="/plans/{{ plan_id }}/builds">
      <input type="hidden" name="project_id" value="{{ project_id }}">
      <div class="form-row">
        <label>Tên Build</label>
        <input type="text" name="name" required>
      </div>
      <div class="form-row">
        <label>Ghi chú</label>
        <textarea name="notes"></textarea>
      </div>
      <button class="btn secondary" type="submit">Tạo Build</button>
    </form>
    {% endif %}
  </div>
</div>

<div class="card">
  <h2>Danh sách Build</h2>
  <table>
    <thead><tr><th>ID</th><th>Tên</th><th>Ghi chú</th><th>Active</th></tr></thead>
    <tbody>
      {% for b in builds %}
      <tr>
        <td>{{ b.id }}</td>
        <td>{{ b.name }}</td>
        <td class="muted">{{ b.notes }}</td>
        <td>{{ "✅" if b.active == "1" else "—" }}</td>
      </tr>
      {% else %}
      <tr><td colspan="4" class="muted">Chưa có build nào.</td></tr>
      {% endfor %}
    </tbody>
  </table>
</div>
```

- [ ] **Step 6: Implement — `templates/tabs/cases.html`**

Wrap the "Thêm Test Case vào Plan" form and the "Tạo Test Case mới" form (leave the filter form at the top and the case list table untouched):

Replace:
```html
<div class="card">
  <h2>Thêm Test Case vào Plan (theo Suite)</h2>
  <form method="post" action="/plans/{{ plan_id }}/cases/add"
        onsubmit="return confirm('Thêm toàn bộ test case trong suite này (kể cả suite con) vào plan?');">
```
with:
```html
<div class="card">
  <h2>Thêm Test Case vào Plan (theo Suite)</h2>
  {% if not readonly %}
  <form method="post" action="/plans/{{ plan_id }}/cases/add"
        onsubmit="return confirm('Thêm toàn bộ test case trong suite này (kể cả suite con) vào plan?');">
```
and, later in the same card, replace:
```html
    <button class="btn" type="submit">Thêm tất cả case trong Suite</button>
  </form>
</div>
```
with:
```html
    <button class="btn" type="submit">Thêm tất cả case trong Suite</button>
  </form>
  {% endif %}
</div>
```
Then replace:
```html
<div class="card">
  <h2>Tạo Test Case mới</h2>
  <form method="post" action="/plans/{{ plan_id }}/cases/create">
```
with:
```html
<div class="card">
  <h2>Tạo Test Case mới</h2>
  {% if not readonly %}
  <form method="post" action="/plans/{{ plan_id }}/cases/create">
```
and replace:
```html
    <button class="btn" type="submit">Tạo Test Case</button>
  </form>
</div>
```
with:
```html
    <button class="btn" type="submit">Tạo Test Case</button>
  </form>
  {% endif %}
</div>
```

- [ ] **Step 7: Implement — `templates/tabs/result.html`**

Replace:
```html
  <div class="card">
    <h2>Report kết quả 1 Test Case</h2>
    <form method="post" action="/plans/{{ plan_id }}/report-result">
```
with:
```html
  <div class="card">
    <h2>Report kết quả 1 Test Case</h2>
    {% if not readonly %}
    <form method="post" action="/plans/{{ plan_id }}/report-result">
```
and replace:
```html
      <button class="btn" type="submit">Report kết quả</button>
    </form>
  </div>
```
with:
```html
      <button class="btn" type="submit">Report kết quả</button>
    </form>
    {% endif %}
  </div>
```
Then replace:
```html
  <div class="card">
    <h2>Report Bulk (≥3 test case)</h2>
    <form method="post" action="/plans/{{ plan_id }}/report-bulk">
```
with:
```html
  <div class="card">
    <h2>Report Bulk (≥3 test case)</h2>
    {% if not readonly %}
    <form method="post" action="/plans/{{ plan_id }}/report-bulk">
```
and replace:
```html
      <button class="btn secondary" type="submit">Report Bulk</button>
    </form>
  </div>
</div>
```
with:
```html
      <button class="btn secondary" type="submit">Report Bulk</button>
    </form>
    {% endif %}
  </div>
</div>
```

- [ ] **Step 8: Run tests to verify they pass**

Run: `cd apps/ce_workflow_agent && ../../.venv/bin/python -m unittest test_readonly_templates -v`
Expected: all tests PASS.

- [ ] **Step 9: Run full verification**

```bash
.venv/bin/python -m unittest discover -s apps/ce_workflow_agent -p 'test_*.py'
git diff --check
```

- [ ] **Step 10: Commit**

```bash
git add apps/ce_workflow_agent/templates/jira_detail.html apps/ce_workflow_agent/templates/plan_new.html \
        apps/ce_workflow_agent/templates/tabs/builds.html apps/ce_workflow_agent/templates/tabs/cases.html \
        apps/ce_workflow_agent/templates/tabs/result.html apps/ce_workflow_agent/test_readonly_templates.py
git commit -m "feat: hide plain-form mutating actions for readonly role"
```

---

### Task 5: Hide JS/`fetch`-driven mutating buttons

Covers: `test_design.html` (Đăng comment lên Jira), `quality_time_machine.html` (sync-teams, analyze, feedback, sync-jira, sync-testlink), `feature_detail.html` (Test Data Factory forms + the outapp-ticket ①②③ buttons + the `"single"` module ▶ Run button + the bulk "▶ Run tất cả" button). These buttons call `fetch()` to real `POST` routes — hiding them is UX only (Task 2's `require_write` is the actual boundary), but it avoids readonly users clicking into a dead-end error.

Do **not** touch the plain "▶ Run" button in the final `{% else %}` branch of the regression-case block (`feature_detail.html`) — confirmed it calls `runTestCase()`, which is pure client-side `Math.random()` simulation with no `fetch()`/server call at all (see `CLAUDE.md`'s "Main Feature 'Run' button... mostly a UI demo" section). Hiding it would remove a harmless demo feature outside this spec's scope.

**Files:**
- Modify: `apps/ce_workflow_agent/templates/test_design.html`
- Modify: `apps/ce_workflow_agent/templates/quality_time_machine.html`
- Modify: `apps/ce_workflow_agent/templates/feature_detail.html`
- Test: `apps/ce_workflow_agent/test_readonly_templates.py` (extend)

**Interfaces:**
- Consumes: the `readonly` template variable produced by Task 3.

- [ ] **Step 1: Write the failing tests**

Append to `apps/ce_workflow_agent/test_readonly_templates.py`:

```python
class ReadonlyHidesJsButtonTemplatesTest(unittest.TestCase):
    def read_template(self, relative_name: str) -> str:
        return (TEMPLATES / relative_name).read_text(encoding="utf-8")

    def test_post_to_jira_button_is_gated(self):
        html = self.read_template("test_design.html")
        self.assertIn(
            '      <button type="button" class="btn secondary small" id="copy-checklist-btn" onclick="copyChecklist()">📋 Copy</button>\n'
            '      {% if not readonly %}\n'
            '      <button type="button" class="btn secondary small" id="edit-checklist-btn" onclick="editChecklist()">✏️ Chỉnh sửa</button>',
            html,
        )
        self.assertIn(
            '      <button type="button" class="btn small" id="post-jira-btn" onclick="postToJira()">📮 Đăng comment lên Jira</button>\n'
            '      {% endif %}\n'
            '    </div>',
            html,
        )

    def test_qtm_analyze_form_is_gated(self):
        html = self.read_template("quality_time_machine.html")
        self.assertIn(
            '{% if not readonly %}\n'
            '<form class="card qtm-input-card" method="post" action="/quality-time-machine/analyze"',
            html,
        )
        self.assertIn(
            '  </details>\n'
            '</form>\n'
            '{% else %}\n'
            '<div class="card">\n'
            '  <p class="muted">Tài khoản chỉ xem không có quyền chạy phân tích rủi ro mới.</p>\n'
            '</div>\n'
            '{% endif %}',
            html,
        )

    def test_qtm_sync_teams_form_is_gated(self):
        html = self.read_template("quality_time_machine.html")
        self.assertIn(
            '  {% if not readonly %}\n'
            '  <form method="post" action="/quality-time-machine/sync-teams"',
            html,
        )

    def test_qtm_feedback_form_is_gated(self):
        html = self.read_template("quality_time_machine.html")
        self.assertIn(
            '    {% if not readonly %}\n'
            '    <form method="post" action="/quality-time-machine/feedback" class="qtm-feedback-form">',
            html,
        )

    def test_qtm_sync_jira_and_testlink_forms_are_gated(self):
        html = self.read_template("quality_time_machine.html")
        self.assertIn(
            '    <div class="qtm-sync-actions">\n'
            '      {% if not readonly %}\n'
            '      <form method="post" action="/quality-time-machine/sync-jira"',
            html,
        )
        self.assertIn('action="/quality-time-machine/sync-testlink"', html)
        # both sync forms share one {% if not readonly %}...{% endif %} wrapper
        self.assertIn(
            '      {% endif %}\n'
            '      {% endif %}\n'
            '    </div>',
            html,
        )

    def test_feature_detail_test_data_forms_are_gated(self):
        html = self.read_template("feature_detail.html")
        self.assertIn(
            '    {% if not readonly %}\n'
            '    <form method="post" action="/features/{{ slug }}/test-data" class="test-data-form"',
            html,
        )
        self.assertIn(
            '      {% if not readonly %}\n'
            '      <form method="post" action="/features/{{ slug }}/test-data/{{ pack.pack_id }}/verify"',
            html,
        )

    def test_feature_detail_regression_buttons_are_gated(self):
        html = self.read_template("feature_detail.html")
        self.assertIn(
            '    {% if not readonly %}\n'
            '    <button type="button" class="btn small" id="btn-run-all-tc" onclick="runAllTestCases()">▶ Run tất cả</button>\n'
            '    {% endif %}',
            html,
        )
        self.assertIn(
            '      {% if tc.automated == true %}\n'
            '      {% if not readonly %}',
            html,
        )
        self.assertIn(
            '      {% elif tc.automated == "single" %}\n'
            '      {% if not readonly %}',
            html,
        )

    def test_feature_detail_simulation_button_is_not_gated(self):
        html = self.read_template("feature_detail.html")
        # The final {% else %} branch (plain client-side simulation, no server call)
        # must NOT be wrapped in {% if not readonly %} — it stays visible to everyone.
        self.assertIn(
            '      {% else %}\n'
            '      <span style="display:flex; gap:6px; font-size:12px; align-items:center; flex-shrink:0; white-space:nowrap">\n'
            '        <label><input type="radio" name="mode-{{ tc.id }}" value="api" style="margin-right:2px">Mobile</label>\n'
            '        <label><input type="radio" name="mode-{{ tc.id }}" value="browser" checked style="margin-right:2px">Web</label>\n'
            '      </span>\n'
            '      <button type="button" class="btn small" id="tc-btn-{{ tc.id }}" onclick="runTestCase(\'{{ tc.id }}\')" style="flex-shrink:0; white-space:nowrap">▶ Run</button>\n'
            '      {% endif %}',
            html,
        )


if __name__ == "__main__":
    unittest.main()
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `cd apps/ce_workflow_agent && ../../.venv/bin/python -m unittest test_readonly_templates.ReadonlyHidesJsButtonTemplatesTest -v`
Expected: FAIL — none of these markers are gated yet.

- [ ] **Step 3: Implement — `test_design.html`**

Replace:
```html
  {% if checklist_raw %}
  <div style="display:flex; align-items:center; justify-content:space-between; gap:8px;">
    <h3 style="margin:0">Checklist</h3>
    <div style="display:flex; gap:8px;">
      <button type="button" class="btn secondary small" id="copy-checklist-btn" onclick="copyChecklist()">📋 Copy</button>
      <button type="button" class="btn secondary small" id="edit-checklist-btn" onclick="editChecklist()">✏️ Chỉnh sửa</button>
      <button type="button" class="btn secondary small" id="cancel-edit-btn" onclick="cancelEdit()" style="display:none">✖ Hủy</button>
      <button type="button" class="btn small" id="save-checklist-btn" onclick="saveChecklist()" style="display:none">💾 Lưu chỉnh sửa</button>
      <button type="button" class="btn small" id="post-jira-btn" onclick="postToJira()">📮 Đăng comment lên Jira</button>
    </div>
  </div>
```
with:
```html
  {% if checklist_raw %}
  <div style="display:flex; align-items:center; justify-content:space-between; gap:8px;">
    <h3 style="margin:0">Checklist</h3>
    <div style="display:flex; gap:8px;">
      <button type="button" class="btn secondary small" id="copy-checklist-btn" onclick="copyChecklist()">📋 Copy</button>
      {% if not readonly %}
      <button type="button" class="btn secondary small" id="edit-checklist-btn" onclick="editChecklist()">✏️ Chỉnh sửa</button>
      <button type="button" class="btn secondary small" id="cancel-edit-btn" onclick="cancelEdit()" style="display:none">✖ Hủy</button>
      <button type="button" class="btn small" id="save-checklist-btn" onclick="saveChecklist()" style="display:none">💾 Lưu chỉnh sửa</button>
      <button type="button" class="btn small" id="post-jira-btn" onclick="postToJira()">📮 Đăng comment lên Jira</button>
      {% endif %}
    </div>
  </div>
```
(Note: "✏️ Chỉnh sửa"/"💾 Lưu chỉnh sửa" only round-trip through `/test-design/preview`, which renders markdown with no persistence — but it's still one of the 26 routes gated by `require_write` per Task 2's blanket rule, so hiding it here keeps the UI consistent with the backend boundary.)

- [ ] **Step 4: Implement — `quality_time_machine.html`, analyze form**

Replace:
```html
<form class="card qtm-input-card" method="post" action="/quality-time-machine/analyze"
      id="qtm-form" data-loading-container-id="qtm-results-workspace"
      data-loading-message="Đang chuẩn bị dữ liệu và phân tích rủi ro…">
```
with:
```html
{% if not readonly %}
<form class="card qtm-input-card" method="post" action="/quality-time-machine/analyze"
      id="qtm-form" data-loading-container-id="qtm-results-workspace"
      data-loading-message="Đang chuẩn bị dữ liệu và phân tích rủi ro…">
```
and replace the form's closing tag:
```html
  </details>
</form>

<div class="card qtm-teams-source">
```
with:
```html
  </details>
</form>
{% else %}
<div class="card">
  <p class="muted">Tài khoản chỉ xem không có quyền chạy phân tích rủi ro mới.</p>
</div>
{% endif %}

<div class="card qtm-teams-source">
```

- [ ] **Step 5: Implement — `quality_time_machine.html`, sync-teams form**

Replace:
```html
  <form method="post" action="/quality-time-machine/sync-teams"
        data-loading-container-id="qtm-results-workspace"
        data-loading-message="Đang đọc bug CE từ Microsoft Teams…">
    <input type="hidden" name="issue_key" value="{{ key }}">
    <input type="hidden" name="context_id" value="{{ context_id }}">
    <button class="btn secondary" type="submit" {% if not teams.configured %}disabled{% endif %}>
      Đồng bộ Teams
    </button>
    {% if not teams.configured %}
    <span class="muted">Chưa kết nối — QTM hiện chưa thể đọc Teams</span>
    {% elif teams.evidence_count == 0 %}
    <span class="muted">Đã kết nối nhưng chưa có bug signal; hãy đồng bộ Teams.</span>
    {% endif %}
  </form>
```
with:
```html
  {% if not readonly %}
  <form method="post" action="/quality-time-machine/sync-teams"
        data-loading-container-id="qtm-results-workspace"
        data-loading-message="Đang đọc bug CE từ Microsoft Teams…">
    <input type="hidden" name="issue_key" value="{{ key }}">
    <input type="hidden" name="context_id" value="{{ context_id }}">
    <button class="btn secondary" type="submit" {% if not teams.configured %}disabled{% endif %}>
      Đồng bộ Teams
    </button>
    {% if not teams.configured %}
    <span class="muted">Chưa kết nối — QTM hiện chưa thể đọc Teams</span>
    {% elif teams.evidence_count == 0 %}
    <span class="muted">Đã kết nối nhưng chưa có bug signal; hãy đồng bộ Teams.</span>
    {% endif %}
  </form>
  {% endif %}
```

- [ ] **Step 6: Implement — `quality_time_machine.html`, feedback form**

Replace:
```html
    <form method="post" action="/quality-time-machine/feedback" class="qtm-feedback-form">
```
with:
```html
    {% if not readonly %}
    <form method="post" action="/quality-time-machine/feedback" class="qtm-feedback-form">
```
and replace:
```html
      <button class="btn" type="submit">{{ "Cập nhật kết quả" if feedback else "Lưu kết quả sau phát hành" }}</button>
    </form>
  </div>
```
with:
```html
      <button class="btn" type="submit">{{ "Cập nhật kết quả" if feedback else "Lưu kết quả sau phát hành" }}</button>
    </form>
    {% endif %}
  </div>
```

- [ ] **Step 7: Implement — `quality_time_machine.html`, sync-jira + sync-testlink forms**

Replace:
```html
    <div class="qtm-sync-actions">
      <form method="post" action="/quality-time-machine/sync-jira"
            data-confirm-submit="Đăng regression pack này thành comment trên Jira {{ issue.key }}?">
        <input type="hidden" name="issue_key" value="{{ issue.key }}">
        <input type="hidden" name="fingerprint" value="{{ analysis_meta.fingerprint_full }}">
        <input type="hidden" name="version" value="{{ analysis_meta.version }}">
        {% if context_id %}<input type="hidden" name="context_id" value="{{ context_id }}">{% endif %}
        <button class="btn secondary" type="submit">Đăng lên Jira</button>
      </form>

      {% if report.tests %}
      <details class="qtm-testlink-sync">
        <summary>Đưa {{ report.tests | length }} test case vào TestLink</summary>
        <form method="post" action="/quality-time-machine/sync-testlink"
              data-confirm-submit="Tạo {{ report.tests | length }} test case trong TestLink suite đã chọn?">
          <input type="hidden" name="issue_key" value="{{ issue.key }}">
          <input type="hidden" name="fingerprint" value="{{ analysis_meta.fingerprint_full }}">
          <input type="hidden" name="version" value="{{ analysis_meta.version }}">
          {% if context_id %}<input type="hidden" name="context_id" value="{{ context_id }}">{% endif %}
          <div class="qtm-sync-targets">
            <div class="form-row">
              <label for="qtm-testlink-project">Project ID</label>
              <input id="qtm-testlink-project" name="project_id" required inputmode="numeric">
            </div>
            <div class="form-row">
              <label for="qtm-testlink-suite">Suite ID</label>
              <input id="qtm-testlink-suite" name="suite_id" required inputmode="numeric">
            </div>
          </div>
          <p class="muted">Tra cứu Project/Suite trong menu TestLink trước khi đồng bộ. P0/P1 được tạo với importance High.</p>
          <button class="btn secondary" type="submit">Tạo test case trong TestLink</button>
        </form>
      </details>
      {% endif %}
    </div>
```
with:
```html
    <div class="qtm-sync-actions">
      {% if not readonly %}
      <form method="post" action="/quality-time-machine/sync-jira"
            data-confirm-submit="Đăng regression pack này thành comment trên Jira {{ issue.key }}?">
        <input type="hidden" name="issue_key" value="{{ issue.key }}">
        <input type="hidden" name="fingerprint" value="{{ analysis_meta.fingerprint_full }}">
        <input type="hidden" name="version" value="{{ analysis_meta.version }}">
        {% if context_id %}<input type="hidden" name="context_id" value="{{ context_id }}">{% endif %}
        <button class="btn secondary" type="submit">Đăng lên Jira</button>
      </form>

      {% if report.tests %}
      <details class="qtm-testlink-sync">
        <summary>Đưa {{ report.tests | length }} test case vào TestLink</summary>
        <form method="post" action="/quality-time-machine/sync-testlink"
              data-confirm-submit="Tạo {{ report.tests | length }} test case trong TestLink suite đã chọn?">
          <input type="hidden" name="issue_key" value="{{ issue.key }}">
          <input type="hidden" name="fingerprint" value="{{ analysis_meta.fingerprint_full }}">
          <input type="hidden" name="version" value="{{ analysis_meta.version }}">
          {% if context_id %}<input type="hidden" name="context_id" value="{{ context_id }}">{% endif %}
          <div class="qtm-sync-targets">
            <div class="form-row">
              <label for="qtm-testlink-project">Project ID</label>
              <input id="qtm-testlink-project" name="project_id" required inputmode="numeric">
            </div>
            <div class="form-row">
              <label for="qtm-testlink-suite">Suite ID</label>
              <input id="qtm-testlink-suite" name="suite_id" required inputmode="numeric">
            </div>
          </div>
          <p class="muted">Tra cứu Project/Suite trong menu TestLink trước khi đồng bộ. P0/P1 được tạo với importance High.</p>
          <button class="btn secondary" type="submit">Tạo test case trong TestLink</button>
        </form>
      </details>
      {% endif %}
      {% endif %}
    </div>
```

- [ ] **Step 8: Implement — `feature_detail.html`, Test Data Factory forms**

Replace:
```html
  <div class="test-data-factory-grid">
    <form method="post" action="/features/{{ slug }}/test-data" class="test-data-form"
          data-loading-container-id="datatest-section"
          data-loading-message="Đang tạo test data pack cho {{ feature.title }}…"
          data-cancel-label="Hủy tạo data pack">
```
with:
```html
  <div class="test-data-factory-grid">
    {% if not readonly %}
    <form method="post" action="/features/{{ slug }}/test-data" class="test-data-form"
          data-loading-container-id="datatest-section"
          data-loading-message="Đang tạo test data pack cho {{ feature.title }}…"
          data-cancel-label="Hủy tạo data pack">
```
and replace:
```html
      <button type="submit" class="btn">Tạo test data pack</button>
      <p class="test-data-safe-note">Không hỗ trợ production. Pack không chứa secret và chưa tạo account/giao dịch/ticket thật.</p>
    </form>

    <div class="test-data-output">
```
with:
```html
      <button type="submit" class="btn">Tạo test data pack</button>
      <p class="test-data-safe-note">Không hỗ trợ production. Pack không chứa secret và chưa tạo account/giao dịch/ticket thật.</p>
    </form>
    {% endif %}

    <div class="test-data-output">
```
Then, further down, replace:
```html
      {% if pack.status == 'SPEC_READY' %}
      <form method="post" action="/features/{{ slug }}/test-data/{{ pack.pack_id }}/verify"
            class="test-data-verify-form"
            data-confirm-submit="Xác nhận bạn đã kiểm tra data thật trên {{ pack.environment | upper }} và pack này đáp ứng scenario?">
        <button type="submit" class="btn small">✓ Đánh dấu đã xác minh</button>
      </form>
      {% elif pack.status == 'QE_VERIFIED' %}
```
with:
```html
      {% if pack.status == 'SPEC_READY' %}
      {% if not readonly %}
      <form method="post" action="/features/{{ slug }}/test-data/{{ pack.pack_id }}/verify"
            class="test-data-verify-form"
            data-confirm-submit="Xác nhận bạn đã kiểm tra data thật trên {{ pack.environment | upper }} và pack này đáp ứng scenario?">
        <button type="submit" class="btn small">✓ Đánh dấu đã xác minh</button>
      </form>
      {% endif %}
      {% elif pack.status == 'QE_VERIFIED' %}
```

- [ ] **Step 9: Implement — `feature_detail.html`, regression Run buttons**

Replace:
```html
  <div class="card" style="margin-bottom:16px; display:flex; align-items:center; justify-content:space-between; gap:12px; flex-wrap:wrap">
    <button type="button" class="btn small" id="btn-run-all-tc" onclick="runAllTestCases()">▶ Run tất cả</button>
    <div id="tc-summary" class="muted" style="font-size:13px"></div>
  </div>
```
with:
```html
  <div class="card" style="margin-bottom:16px; display:flex; align-items:center; justify-content:space-between; gap:12px; flex-wrap:wrap">
    {% if not readonly %}
    <button type="button" class="btn small" id="btn-run-all-tc" onclick="runAllTestCases()">▶ Run tất cả</button>
    {% endif %}
    <div id="tc-summary" class="muted" style="font-size:13px"></div>
  </div>
```
Then replace the `automated == true` / `automated == "single"` branches (leave the final plain `{% else %}` branch untouched — it's the pure client-side simulation):
```html
      {% if tc.automated == true %}
      <span style="display:flex; gap:6px; font-size:12px; align-items:center; flex-shrink:0; white-space:nowrap">
        <label><input type="radio" name="mode-{{ tc.id }}" value="api" style="margin-right:2px">API</label>
        <label><input type="radio" name="mode-{{ tc.id }}" value="browser" checked style="margin-right:2px">Web</label>
      </span>
      <button type="button" class="btn small" id="tc-btnall-{{ tc.id }}" onclick="outappRunAll('{{ tc.id }}')" style="flex-shrink:0; white-space:nowrap">▶ Run all</button>
      <button type="button" class="btn small" id="tc-btn1-{{ tc.id }}" onclick="outappCreateTicket('{{ tc.id }}')" style="flex-shrink:0; white-space:nowrap">① Tạo ticket</button>
      <button type="button" class="btn small" id="tc-btn3-{{ tc.id }}" onclick="outappSubmitDocuments('{{ tc.id }}')" disabled style="flex-shrink:0; white-space:nowrap">② Submit chứng từ</button>
      <button type="button" class="btn small" id="tc-btn2-{{ tc.id }}" onclick="outappCheckAndApprove('{{ tc.id }}')" disabled style="flex-shrink:0; white-space:nowrap">③ Kiểm tra &amp; Duyệt</button>
      {% elif tc.automated == "single" %}
      <span style="display:flex; gap:6px; font-size:12px; align-items:center; flex-shrink:0; white-space:nowrap">
        <label><input type="radio" name="mode-{{ tc.id }}" value="api" style="margin-right:2px">API</label>
        <label><input type="radio" name="mode-{{ tc.id }}" value="browser" checked style="margin-right:2px">Web</label>
      </span>
      <button type="button" class="btn small" id="tc-btn-{{ tc.id }}" onclick="runSingleAutomatedCase('{{ tc.id }}', '{{ slug }}')" style="flex-shrink:0; white-space:nowrap">▶ Run</button>
      {% else %}
```
with:
```html
      {% if tc.automated == true %}
      {% if not readonly %}
      <span style="display:flex; gap:6px; font-size:12px; align-items:center; flex-shrink:0; white-space:nowrap">
        <label><input type="radio" name="mode-{{ tc.id }}" value="api" style="margin-right:2px">API</label>
        <label><input type="radio" name="mode-{{ tc.id }}" value="browser" checked style="margin-right:2px">Web</label>
      </span>
      <button type="button" class="btn small" id="tc-btnall-{{ tc.id }}" onclick="outappRunAll('{{ tc.id }}')" style="flex-shrink:0; white-space:nowrap">▶ Run all</button>
      <button type="button" class="btn small" id="tc-btn1-{{ tc.id }}" onclick="outappCreateTicket('{{ tc.id }}')" style="flex-shrink:0; white-space:nowrap">① Tạo ticket</button>
      <button type="button" class="btn small" id="tc-btn3-{{ tc.id }}" onclick="outappSubmitDocuments('{{ tc.id }}')" disabled style="flex-shrink:0; white-space:nowrap">② Submit chứng từ</button>
      <button type="button" class="btn small" id="tc-btn2-{{ tc.id }}" onclick="outappCheckAndApprove('{{ tc.id }}')" disabled style="flex-shrink:0; white-space:nowrap">③ Kiểm tra &amp; Duyệt</button>
      {% endif %}
      {% elif tc.automated == "single" %}
      {% if not readonly %}
      <span style="display:flex; gap:6px; font-size:12px; align-items:center; flex-shrink:0; white-space:nowrap">
        <label><input type="radio" name="mode-{{ tc.id }}" value="api" style="margin-right:2px">API</label>
        <label><input type="radio" name="mode-{{ tc.id }}" value="browser" checked style="margin-right:2px">Web</label>
      </span>
      <button type="button" class="btn small" id="tc-btn-{{ tc.id }}" onclick="runSingleAutomatedCase('{{ tc.id }}', '{{ slug }}')" style="flex-shrink:0; white-space:nowrap">▶ Run</button>
      {% endif %}
      {% else %}
```

- [ ] **Step 10: Run tests to verify they pass**

Run: `cd apps/ce_workflow_agent && ../../.venv/bin/python -m unittest test_readonly_templates -v`
Expected: all tests PASS.

- [ ] **Step 11: Run full verification**

```bash
.venv/bin/python -m unittest discover -s apps/ce_workflow_agent -p 'test_*.py'
git diff --check
```

- [ ] **Step 12: Commit**

```bash
git add apps/ce_workflow_agent/templates/test_design.html apps/ce_workflow_agent/templates/quality_time_machine.html \
        apps/ce_workflow_agent/templates/feature_detail.html apps/ce_workflow_agent/test_readonly_templates.py
git commit -m "feat: hide JS-driven mutating buttons for readonly role"
```

---

### Task 6: End-to-end manual verification

**Files:** none (verification only)

**Interfaces:** none — this task exercises the running app.

- [ ] **Step 1: Restart the server**

```bash
cd /Users/lap15188/Documents/ai-suport
lsof -ti:8800 | xargs -r kill
sleep 1
nohup .venv/bin/uvicorn app:app --host 0.0.0.0 --port 8800 --app-dir apps/ce_workflow_agent > /tmp/ce_agent_uvicorn.log 2>&1 &
disown
sleep 2
tail -n 20 /tmp/ce_agent_uvicorn.log
```
Expected: log shows "Application startup complete", no traceback.

- [ ] **Step 2: Verify the readonly account can log in and reach `/kb`**

```bash
curl -s -c /tmp/ro_cookies.txt -X POST http://localhost:8800/login \
  -d "username=qc&password=1234&next=/kb" -o /dev/null -w "login: %{http_code}\n"
curl -s -b /tmp/ro_cookies.txt http://localhost:8800/kb -o /dev/null -w "kb: %{http_code}\n"
```
Expected: `login: 302`, `kb: 200`.

- [ ] **Step 3: Verify the readonly account is blocked from a mutating route**

```bash
curl -s -b /tmp/ro_cookies.txt -X POST http://localhost:8800/quality-time-machine/sync-teams \
  -d "issue_key=PCPOP-1&context_id=" -o /dev/null -w "sync-teams (readonly): %{http_code}\n"
```
Expected: `303` (redirected back by `readonly_exception_handler`), not `200`.

- [ ] **Step 4: Verify the full account is unaffected**

```bash
curl -s -c /tmp/full_cookies.txt -X POST http://localhost:8800/login \
  -d "username=$(grep '^WEB_USER=' .env | cut -d= -f2)&password=$(grep '^WEB_PASSWORD=' .env | cut -d= -f2)&next=/kb" \
  -o /dev/null -w "login: %{http_code}\n"
curl -s -b /tmp/full_cookies.txt http://localhost:8800/kb -o /dev/null -w "kb: %{http_code}\n"
```
Expected: `login: 302`, `kb: 200` (full account still works exactly as before).

- [ ] **Step 5: Visual check in browser**

Open `http://localhost:8800/login` in a browser, log in as `qc`/`1234`, and confirm:
- `/jira/{any key}` — no "Thêm comment" form visible.
- `/plans/new` — form hidden, shows the "chỉ xem" message instead.
- `/plans/{id}?tab=builds|cases|result` — mutating forms hidden, read-only tables/filters still visible.
- `/test-design` — after generating a checklist, only "📋 Copy" button visible, no edit/save/post-to-Jira buttons.
- `/quality-time-machine` — analyze form replaced by the "chỉ xem" message; no sync-teams/feedback/sync-jira/sync-testlink forms.
- `/features/outapp-ticket` — Test Data Factory form and ①②③ buttons hidden; the plain (non-automated) demo "▶ Run" buttons for other test cases in `/features/{other-slug}` still work (client-side only, unaffected — confirms Step 9's "leave the simulation branch alone" was correct).

Log back in as the full account (`WEB_USER`/`WEB_PASSWORD` from `.env`) and confirm every one of the above is visible and works exactly as before this change.

- [ ] **Step 6: Clean up temp files**

```bash
rm -f /tmp/ro_cookies.txt /tmp/full_cookies.txt
```

No commit for this task — it's verification only, no file changes.
