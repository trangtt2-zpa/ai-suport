# TC Request Queue Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add a shared backlog on the `ce_workflow_agent` web app where an operator describes a
desired new automated regression testcase, and a human later opens a Claude Code session to
actually build/verify it — no code generation, no background execution.

**Architecture:** A new SQLite-backed service module (`service_tc_requests.py`), following
`service_notes.py`'s exact structural pattern, plus 3 FastAPI routes in `app.py` and 2 Jinja
templates, plus a sidebar nav entry. Pure CRUD — no browser automation, no new external
integrations.

**Tech Stack:** Python stdlib `sqlite3` (matches `service_notes.py`), FastAPI + Jinja2 (matches
every other route in `app.py`), `unittest` (matches every test file in this app).

## Global Constraints

- Follow `service_notes.py`'s exact structural pattern: module-level `DB_PATH` with an env
  override, a module-specific `Error` class, a `_connection()` helper that runs
  `CREATE TABLE IF NOT EXISTS` + a supporting index every call, small `_clean_*()` validation
  helpers that raise the module's `Error` class, and a `_display()` formatter that adds
  UI-friendly derived fields to a raw row.
- Valid `feature` values: `outapp-ticket`, `freeze-balance`, `money-recovery`, `user-query`,
  `tpe-transaction`, `khac`.
- Valid `status` values: `new`, `in_progress`, `done`, `rejected`.
- Human-readable feature labels for the 5 real features MUST come from the existing
  `MAIN_FEATURES[slug]["title"]` dict in `app.py` (not duplicated as new literal strings) — this
  repo has a standing preference for collapsing duplicate content sources into one authoritative
  source. Only `"khac"` needs a new literal label since it has no `MAIN_FEATURES` entry.
- All new routes sit behind the existing `require_login` dependency, same as every other route.
- Every task must end green on: `.venv/bin/python -m compileall -q apps/ce_workflow_agent`,
  `.venv/bin/python -m unittest discover -s apps/ce_workflow_agent -p 'test_*.py'`, and
  `git diff --check` (repo testing convention, see `CLAUDE.md`).

---

## Task 1: `service_tc_requests.py` — the data layer

**Files:**
- Create: `apps/ce_workflow_agent/service_tc_requests.py`
- Test: `apps/ce_workflow_agent/test_service_tc_requests.py`

**Interfaces:**
- Produces (used by Task 2's routes):
  - `TCRequestError(Exception)`
  - `FEATURES: set[str]` — `{"outapp-ticket", "freeze-balance", "money-recovery", "user-query", "tpe-transaction", "khac"}`
  - `STATUSES: set[str]` — `{"new", "in_progress", "done", "rejected"}`
  - `create_request(feature: str, title: str, description: str) -> dict[str, Any]`
  - `get_request(request_id: int | str) -> dict[str, Any] | None`
  - `list_requests(feature: str | None = None, status: str | None = None) -> list[dict[str, Any]]`
  - `update_status(request_id: int | str, status: str, result_note: str = "") -> dict[str, Any]`
  - Every returned dict has at least: `id`, `feature`, `title`, `description`, `status`,
    `result_note` (`None` if unset), `created_at`, `updated_at`, `created_display` (formatted
    `"YYYY-MM-DD HH:MM"`), `updated_display` (same format).

- [ ] **Step 1: Write the failing tests**

Create `apps/ce_workflow_agent/test_service_tc_requests.py`:

```python
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import service_tc_requests as tcreqsvc


class TCRequestServiceTest(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_patch = patch.object(
            tcreqsvc, "DB_PATH", Path(self.temp_dir.name) / "tc_requests.sqlite3"
        )
        self.db_patch.start()

    def tearDown(self):
        self.db_patch.stop()
        self.temp_dir.cleanup()

    def test_create_and_read_request(self):
        created = tcreqsvc.create_request(
            "freeze-balance", "TC khoá thẻ Tap2pay", "Mô tả chi tiết luồng mong muốn"
        )
        loaded = tcreqsvc.get_request(created["id"])
        self.assertEqual(loaded["title"], "TC khoá thẻ Tap2pay")
        self.assertEqual(loaded["feature"], "freeze-balance")
        self.assertEqual(loaded["status"], "new")
        self.assertIsNone(loaded["result_note"])

    def test_rejects_invalid_feature(self):
        with self.assertRaises(tcreqsvc.TCRequestError):
            tcreqsvc.create_request("khong-ton-tai", "Tiêu đề", "Mô tả")

    def test_rejects_empty_title_or_description(self):
        with self.assertRaises(tcreqsvc.TCRequestError):
            tcreqsvc.create_request("freeze-balance", "", "Mô tả")
        with self.assertRaises(tcreqsvc.TCRequestError):
            tcreqsvc.create_request("freeze-balance", "Tiêu đề", "")

    def test_rejects_oversized_title_or_description(self):
        with self.assertRaises(tcreqsvc.TCRequestError):
            tcreqsvc.create_request("freeze-balance", "x" * (tcreqsvc.MAX_TITLE_CHARS + 1), "Mô tả")
        with self.assertRaises(tcreqsvc.TCRequestError):
            tcreqsvc.create_request(
                "freeze-balance", "Tiêu đề", "x" * (tcreqsvc.MAX_DESCRIPTION_CHARS + 1)
            )

    def test_update_status_sets_result_note(self):
        created = tcreqsvc.create_request("user-query", "TC mới", "Mô tả")
        updated = tcreqsvc.update_status(
            created["id"], "done", "Đã thêm TC-09, xem commit abc123"
        )
        self.assertEqual(updated["status"], "done")
        self.assertEqual(updated["result_note"], "Đã thêm TC-09, xem commit abc123")

    def test_rejects_invalid_status(self):
        created = tcreqsvc.create_request("user-query", "TC mới", "Mô tả")
        with self.assertRaises(tcreqsvc.TCRequestError):
            tcreqsvc.update_status(created["id"], "khong-hop-le")

    def test_update_status_requires_existing_request(self):
        with self.assertRaises(tcreqsvc.TCRequestError):
            tcreqsvc.update_status(999999, "done")

    def test_list_requests_filters_by_feature_and_status(self):
        tcreqsvc.create_request("freeze-balance", "A", "Mô tả A")
        b = tcreqsvc.create_request("user-query", "B", "Mô tả B")
        tcreqsvc.update_status(b["id"], "done", "Xong rồi")
        self.assertEqual(len(tcreqsvc.list_requests()), 2)
        self.assertEqual(len(tcreqsvc.list_requests(feature="user-query")), 1)
        self.assertEqual(len(tcreqsvc.list_requests(status="done")), 1)
        self.assertEqual(
            len(tcreqsvc.list_requests(feature="freeze-balance", status="done")), 0
        )

    def test_list_requests_orders_most_recently_updated_first(self):
        first = tcreqsvc.create_request("freeze-balance", "Cũ hơn", "Mô tả")
        second = tcreqsvc.create_request("freeze-balance", "Mới hơn", "Mô tả")
        tcreqsvc.update_status(first["id"], "in_progress")
        results = tcreqsvc.list_requests()
        self.assertEqual(results[0]["id"], first["id"])
        self.assertEqual(results[1]["id"], second["id"])


if __name__ == "__main__":
    unittest.main()
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `cd apps/ce_workflow_agent && ../../.venv/bin/python -m unittest test_service_tc_requests -v`
Expected: FAIL / ERROR — `ModuleNotFoundError: No module named 'service_tc_requests'`

- [ ] **Step 3: Write `service_tc_requests.py`**

Create `apps/ce_workflow_agent/service_tc_requests.py`:

```python
"""Shared backlog of proposed new automated regression testcases for CE Agent.

This module only stores and validates requests — it never generates or runs any automation
code. A request describes what an operator wants automated; a human later opens a real Claude
Code session to build/verify it (see CLAUDE.md's "When adding a 6th module" section) and records
the outcome back onto the same request via `update_status()`."""

from __future__ import annotations

import os
import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Any


DB_PATH = Path(os.getenv(
    "CE_TC_REQUESTS_DB_PATH",
    str(Path(__file__).resolve().parent / ".data" / "tc_requests.sqlite3"),
))
MAX_TITLE_CHARS = 200
MAX_DESCRIPTION_CHARS = 20_000
MAX_RESULT_NOTE_CHARS = 5_000

FEATURES = {
    "outapp-ticket", "freeze-balance", "money-recovery", "user-query", "tpe-transaction", "khac",
}
STATUSES = {"new", "in_progress", "done", "rejected"}


class TCRequestError(Exception):
    pass


def _connection() -> sqlite3.Connection:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(str(DB_PATH), timeout=10)
    connection.row_factory = sqlite3.Row
    connection.execute("""
        CREATE TABLE IF NOT EXISTS tc_requests (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            feature TEXT NOT NULL,
            title TEXT NOT NULL,
            description TEXT NOT NULL,
            status TEXT NOT NULL,
            result_note TEXT,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        )
    """)
    connection.execute("""
        CREATE INDEX IF NOT EXISTS idx_tc_requests_status_updated
        ON tc_requests(status, updated_at DESC)
    """)
    return connection


def _clean_feature(feature: str) -> str:
    value = str(feature or "").strip()
    if value not in FEATURES:
        raise TCRequestError(f"Feature không hợp lệ: {feature!r}.")
    return value


def _clean_status(status: str) -> str:
    value = str(status or "").strip()
    if value not in STATUSES:
        raise TCRequestError(f"Trạng thái không hợp lệ: {status!r}.")
    return value


def _clean_title_and_description(title: str, description: str) -> tuple[str, str]:
    clean_title = str(title or "").strip()
    clean_description = str(description or "").strip()
    if not clean_title:
        raise TCRequestError("Tiêu đề request không được để trống.")
    if len(clean_title) > MAX_TITLE_CHARS:
        raise TCRequestError(f"Tiêu đề request không được vượt quá {MAX_TITLE_CHARS} ký tự.")
    if not clean_description:
        raise TCRequestError("Mô tả request không được để trống.")
    if len(clean_description) > MAX_DESCRIPTION_CHARS:
        raise TCRequestError(
            f"Mô tả request không được vượt quá {MAX_DESCRIPTION_CHARS} ký tự."
        )
    return clean_title, clean_description


def _clean_result_note(result_note: str) -> str | None:
    value = str(result_note or "").strip()
    if len(value) > MAX_RESULT_NOTE_CHARS:
        raise TCRequestError(
            f"Ghi chú kết quả không được vượt quá {MAX_RESULT_NOTE_CHARS} ký tự."
        )
    return value or None


def _display(row: sqlite3.Row | dict[str, Any]) -> dict[str, Any]:
    request = dict(row)
    request["created_display"] = str(request.get("created_at") or "").replace("T", " ")[:16]
    request["updated_display"] = str(request.get("updated_at") or "").replace("T", " ")[:16]
    return request


def create_request(feature: str, title: str, description: str) -> dict[str, Any]:
    feature = _clean_feature(feature)
    title, description = _clean_title_and_description(title, description)
    now = datetime.now().astimezone().isoformat(timespec="seconds")
    try:
        with _connection() as connection:
            cursor = connection.execute(
                """
                INSERT INTO tc_requests
                    (feature, title, description, status, result_note, created_at, updated_at)
                VALUES (?, ?, ?, 'new', NULL, ?, ?)
                """,
                (feature, title, description, now, now),
            )
            new_id = cursor.lastrowid
    except (OSError, sqlite3.Error) as exc:
        raise TCRequestError(f"Không thể tạo request: {exc}") from None
    request = get_request(new_id)
    if not request:
        raise TCRequestError("Đã tạo nhưng không thể đọc lại request.")
    return request


def get_request(request_id: int | str) -> dict[str, Any] | None:
    try:
        normalized_id = int(request_id)
    except (TypeError, ValueError):
        return None
    try:
        with _connection() as connection:
            row = connection.execute(
                "SELECT * FROM tc_requests WHERE id = ?", (normalized_id,)
            ).fetchone()
    except (OSError, sqlite3.Error):
        return None
    return _display(row) if row else None


def list_requests(
    feature: str | None = None, status: str | None = None
) -> list[dict[str, Any]]:
    clauses = []
    params: list[str] = []
    if feature not in (None, ""):
        clauses.append("feature = ?")
        params.append(_clean_feature(feature))
    if status not in (None, ""):
        clauses.append("status = ?")
        params.append(_clean_status(status))
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    try:
        with _connection() as connection:
            rows = connection.execute(
                f"SELECT * FROM tc_requests {where} ORDER BY updated_at DESC, id DESC",
                params,
            ).fetchall()
    except (OSError, sqlite3.Error) as exc:
        raise TCRequestError(f"Không thể tải danh sách request: {exc}") from None
    return [_display(row) for row in rows]


def update_status(
    request_id: int | str, status: str, result_note: str = ""
) -> dict[str, Any]:
    status = _clean_status(status)
    result_note = _clean_result_note(result_note)
    try:
        normalized_id = int(request_id)
    except (TypeError, ValueError):
        raise TCRequestError("Mã request không hợp lệ.") from None
    now = datetime.now().astimezone().isoformat(timespec="seconds")
    try:
        with _connection() as connection:
            cursor = connection.execute(
                """
                UPDATE tc_requests
                SET status = ?, result_note = ?, updated_at = ?
                WHERE id = ?
                """,
                (status, result_note, now, normalized_id),
            )
            if cursor.rowcount != 1:
                raise TCRequestError("Không tìm thấy request cần cập nhật.")
    except TCRequestError:
        raise
    except (OSError, sqlite3.Error) as exc:
        raise TCRequestError(f"Không thể cập nhật request: {exc}") from None
    request = get_request(normalized_id)
    if not request:
        raise TCRequestError("Đã cập nhật nhưng không thể đọc lại request.")
    return request
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `cd apps/ce_workflow_agent && ../../.venv/bin/python -m unittest test_service_tc_requests -v`
Expected: all 9 tests PASS

- [ ] **Step 5: Compile check and commit**

```bash
.venv/bin/python -m compileall -q apps/ce_workflow_agent
git add apps/ce_workflow_agent/service_tc_requests.py apps/ce_workflow_agent/test_service_tc_requests.py
git commit -m "Add service_tc_requests.py — TC request queue data layer"
```

---

## Task 2: Routes, templates, and nav entry

**Files:**
- Modify: `apps/ce_workflow_agent/app.py` (add import, constants, 3 routes)
- Create: `apps/ce_workflow_agent/templates/tc_requests.html`
- Create: `apps/ce_workflow_agent/templates/tc_request_detail.html`
- Modify: `apps/ce_workflow_agent/templates/base.html` (sidebar nav entry)
- Test: `apps/ce_workflow_agent/test_tc_requests_route.py`

**Interfaces:**
- Consumes: `service_tc_requests.py`'s `create_request`, `get_request`, `list_requests`,
  `update_status`, `TCRequestError` (Task 1).
- Consumes: the existing `MAIN_FEATURES` dict in `app.py` (already defined, do not modify) for
  the 5 real features' human-readable titles.
- Produces: routes `GET /tc-requests`, `POST /tc-requests/save`, `GET /tc-requests/{request_id}`,
  each named `tc_requests_page`, `tc_requests_save`, `tc_request_detail` respectively (route
  tests reference these exact function names via `webapp.<name>`).

- [ ] **Step 1: Write the failing route/template tests**

Create `apps/ce_workflow_agent/test_tc_requests_route.py`:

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
    def __init__(self):
        self.session = {}


class TCRequestsRouteTest(unittest.IsolatedAsyncioTestCase):
    async def test_create_redirects_to_list(self):
        request = _RequestStub()
        with patch.object(
            webapp.tcreqsvc, "create_request", return_value={"id": 7}
        ) as create_request:
            response = await webapp.tc_requests_save(
                request,
                title="TC mới",
                description="Mô tả chi tiết",
                feature="freeze-balance",
                request_id="",
                status="",
                result_note="",
                user="qe",
            )
        self.assertEqual(response.status_code, 303)
        self.assertEqual(response.headers["location"], "/tc-requests")
        create_request.assert_called_once_with("freeze-balance", "TC mới", "Mô tả chi tiết")

    async def test_update_redirects_to_detail(self):
        request = _RequestStub()
        with patch.object(
            webapp.tcreqsvc, "update_status", return_value={"id": 7}
        ) as update_status:
            response = await webapp.tc_requests_save(
                request,
                title="",
                description="",
                feature="",
                request_id="7",
                status="done",
                result_note="Xong rồi",
                user="qe",
            )
        self.assertEqual(response.status_code, 303)
        self.assertEqual(response.headers["location"], "/tc-requests/7")
        update_status.assert_called_once_with("7", "done", "Xong rồi")

    async def test_save_error_on_create_redirects_to_list_with_flash(self):
        request = _RequestStub()
        with patch.object(
            webapp.tcreqsvc, "create_request", side_effect=webapp.tcreqsvc.TCRequestError("Lỗi")
        ):
            response = await webapp.tc_requests_save(
                request,
                title="",
                description="",
                feature="freeze-balance",
                request_id="",
                status="",
                result_note="",
                user="qe",
            )
        self.assertEqual(response.status_code, 303)
        self.assertEqual(response.headers["location"], "/tc-requests")
        self.assertEqual(request.session["_flashes"][0]["category"], "error")

    async def test_save_error_on_update_redirects_to_detail_with_flash(self):
        request = _RequestStub()
        with patch.object(
            webapp.tcreqsvc, "update_status", side_effect=webapp.tcreqsvc.TCRequestError("Lỗi")
        ):
            response = await webapp.tc_requests_save(
                request,
                title="",
                description="",
                feature="",
                request_id="7",
                status="done",
                result_note="",
                user="qe",
            )
        self.assertEqual(response.status_code, 303)
        self.assertEqual(response.headers["location"], "/tc-requests/7")

    async def test_detail_route_404_redirects_to_list_with_flash(self):
        request = _RequestStub()
        with patch.object(webapp.tcreqsvc, "get_request", return_value=None):
            response = await webapp.tc_request_detail(request, "999", user="qe")
        self.assertEqual(response.status_code, 303)
        self.assertEqual(response.headers["location"], "/tc-requests")
        self.assertEqual(request.session["_flashes"][0]["category"], "error")

    def test_template_exposes_save_and_filter_contract(self):
        list_template = (APP_DIR / "templates" / "tc_requests.html").read_text(encoding="utf-8")
        detail_template = (
            APP_DIR / "templates" / "tc_request_detail.html"
        ).read_text(encoding="utf-8")
        base = (APP_DIR / "templates" / "base.html").read_text(encoding="utf-8")
        self.assertIn('action="/tc-requests/save"', list_template)
        self.assertIn('name="title"', list_template)
        self.assertIn('name="description"', list_template)
        self.assertIn('name="feature"', list_template)
        self.assertIn('action="/tc-requests/save"', detail_template)
        self.assertIn('name="status"', detail_template)
        self.assertIn('name="result_note"', detail_template)
        self.assertIn('href="/tc-requests"', base)


if __name__ == "__main__":
    unittest.main()
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `cd apps/ce_workflow_agent && ../../.venv/bin/python -m unittest test_tc_requests_route -v`
Expected: FAIL/ERROR — `AttributeError: module 'app' has no attribute 'tcreqsvc'` (and the
template-contract test fails with `FileNotFoundError` since the templates don't exist yet)

- [ ] **Step 3: Add the import and constants to `app.py`**

In `apps/ce_workflow_agent/app.py`, find this line (existing import block):

```python
import service_notes as notesvc
```

Add immediately after it:

```python
import service_tc_requests as tcreqsvc
```

Then find the end of the existing `MAIN_FEATURES = { ... }` dict (it currently ends with the
`"livechat"` entry followed by a closing `}` on its own line). Immediately after that closing
`}`, add:

```python
# Feature labels for the TC Request Queue reuse MAIN_FEATURES' titles (single source of truth
# for these 5 slugs' display names) plus 1 literal for "khac" (module chưa có, no MAIN_FEATURES
# entry to reuse).
TC_REQUEST_FEATURES = [
    ("outapp-ticket", MAIN_FEATURES["outapp-ticket"]["title"]),
    ("freeze-balance", MAIN_FEATURES["freeze-balance"]["title"]),
    ("money-recovery", MAIN_FEATURES["money-recovery"]["title"]),
    ("user-query", MAIN_FEATURES["user-query"]["title"]),
    ("tpe-transaction", MAIN_FEATURES["tpe-transaction"]["title"]),
    ("khac", "Khác / module chưa có"),
]
TC_REQUEST_FEATURE_LABELS = dict(TC_REQUEST_FEATURES)
TC_REQUEST_STATUSES = [
    ("new", "Mới"),
    ("in_progress", "Đang xử lý"),
    ("done", "Hoàn thành"),
    ("rejected", "Từ chối"),
]
TC_REQUEST_STATUS_LABELS = dict(TC_REQUEST_STATUSES)
```

- [ ] **Step 4: Add the 3 routes to `app.py`**

Immediately after the `TC_REQUEST_STATUS_LABELS = dict(TC_REQUEST_STATUSES)` line added in Step 3,
add:

```python
# ── TC Request Queue ────────────────────────────────────────────────────
# Shared backlog for proposing new automated regression testcases — this feature only stores and
# displays requests, it never generates or runs automation code. See
# docs/superpowers/specs/2026-08-21-tc-request-queue-design.md.

@app.get("/tc-requests")
async def tc_requests_page(
    request: Request,
    feature: str = "",
    status: str = "",
    user: str = Depends(require_login),
):
    requests_list = []
    try:
        requests_list = tcreqsvc.list_requests(feature or None, status or None)
    except tcreqsvc.TCRequestError as exc:
        flash(request, str(exc), "error")
    return render(
        request,
        "tc_requests.html",
        section="tc-requests",
        requests=requests_list,
        feature_filter=feature,
        status_filter=status,
        feature_options=TC_REQUEST_FEATURES,
        status_options=TC_REQUEST_STATUSES,
        feature_labels=TC_REQUEST_FEATURE_LABELS,
        status_labels=TC_REQUEST_STATUS_LABELS,
    )


@app.post("/tc-requests/save")
async def tc_requests_save(
    request: Request,
    title: str = Form(""),
    description: str = Form(""),
    feature: str = Form(""),
    request_id: str = Form(""),
    status: str = Form(""),
    result_note: str = Form(""),
    user: str = Depends(require_login),
):
    if request_id:
        try:
            tc_request = tcreqsvc.update_status(request_id, status, result_note)
            flash(request, "Đã cập nhật request.")
            return RedirectResponse(url=f"/tc-requests/{tc_request['id']}", status_code=303)
        except tcreqsvc.TCRequestError as exc:
            flash(request, str(exc), "error")
            return RedirectResponse(url=f"/tc-requests/{request_id}", status_code=303)
    try:
        tcreqsvc.create_request(feature, title, description)
        flash(request, "Đã gửi request.")
        return RedirectResponse(url="/tc-requests", status_code=303)
    except tcreqsvc.TCRequestError as exc:
        flash(request, str(exc), "error")
        return RedirectResponse(url="/tc-requests", status_code=303)


@app.get("/tc-requests/{request_id}")
async def tc_request_detail(
    request: Request,
    request_id: str,
    user: str = Depends(require_login),
):
    tc_request = tcreqsvc.get_request(request_id)
    if not tc_request:
        flash(request, "Không tìm thấy request.", "error")
        return RedirectResponse(url="/tc-requests", status_code=303)
    return render(
        request,
        "tc_request_detail.html",
        section="tc-requests",
        tc_request=tc_request,
        status_options=TC_REQUEST_STATUSES,
        feature_labels=TC_REQUEST_FEATURE_LABELS,
        status_labels=TC_REQUEST_STATUS_LABELS,
    )
```

- [ ] **Step 5: Create `templates/tc_requests.html`**

Create `apps/ce_workflow_agent/templates/tc_requests.html`:

```html
{% extends "base.html" %}
{% block title %}TC Requests — CE Agent{% endblock %}
{% block content %}
<div class="notes-heading">
  <div>
    <h1>TC Requests</h1>
    <p class="muted">Đề xuất testcase automation mới cho từng feature — request nằm chờ tới khi
      có người xử lý trong 1 session Claude Code thật (xem
      docs/superpowers/specs/2026-08-21-tc-request-queue-design.md).</p>
  </div>
</div>

<section class="card" style="margin-bottom:20px">
  <div class="qtm-section-label">Gửi request mới</div>
  <form method="post" action="/tc-requests/save">
    <div class="form-row">
      <label for="tcreq-title">Tiêu đề</label>
      <input id="tcreq-title" type="text" name="title" maxlength="200" required
             placeholder="Ví dụ: Tự động hoá TC khoá thẻ Tap2pay">
    </div>
    <div class="form-row">
      <label for="tcreq-feature">Feature</label>
      <select id="tcreq-feature" name="feature" required>
        {% for value, label in feature_options %}
        <option value="{{ value }}">{{ label }}</option>
        {% endfor %}
      </select>
    </div>
    <div class="form-row">
      <label for="tcreq-description">Mô tả (các bước mong muốn + kết quả mong đợi)</label>
      <textarea id="tcreq-description" name="description" maxlength="20000" rows="6" required
                placeholder="Mô tả luồng CS Tool muốn automation và kết quả mong đợi…"></textarea>
    </div>
    <button class="btn" type="submit">Gửi request</button>
  </form>
</section>

<section class="card">
  <div class="qtm-section-label">Danh sách request</div>
  <form class="toolbar" method="get" action="/tc-requests" style="margin-bottom:12px">
    <select name="feature">
      <option value="">Tất cả feature</option>
      {% for value, label in feature_options %}
      <option value="{{ value }}" {{ "selected" if feature_filter == value }}>{{ label }}</option>
      {% endfor %}
    </select>
    <select name="status">
      <option value="">Tất cả trạng thái</option>
      {% for value, label in status_options %}
      <option value="{{ value }}" {{ "selected" if status_filter == value }}>{{ label }}</option>
      {% endfor %}
    </select>
    <button class="btn secondary" type="submit">Lọc</button>
    {% if feature_filter or status_filter %}<a href="/tc-requests">Xóa bộ lọc</a>{% endif %}
  </form>

  {% for item in requests %}
  <a class="notes-list-item" href="/tc-requests/{{ item.id }}" style="display:block; margin-bottom:8px">
    <strong>{{ item.title }}</strong>
    <span class="muted"> — {{ feature_labels.get(item.feature, item.feature) }} — {{ status_labels.get(item.status, item.status) }}</span>
    <br><small class="muted">Cập nhật {{ item.updated_display }}</small>
  </a>
  {% else %}
  <div class="notes-empty">
    <strong>{{ "Không có request phù hợp bộ lọc" if (feature_filter or status_filter) else "Chưa có request nào" }}</strong>
  </div>
  {% endfor %}
</section>
{% endblock %}
```

- [ ] **Step 6: Create `templates/tc_request_detail.html`**

Create `apps/ce_workflow_agent/templates/tc_request_detail.html`:

```html
{% extends "base.html" %}
{% block title %}{{ tc_request.title }} — TC Requests — CE Agent{% endblock %}
{% block content %}
<div class="notes-heading">
  <div>
    <h1>{{ tc_request.title }}</h1>
    <p class="muted">{{ feature_labels.get(tc_request.feature, tc_request.feature) }} — {{ status_labels.get(tc_request.status, tc_request.status) }}</p>
  </div>
  <a class="btn secondary" href="/tc-requests">← Danh sách</a>
</div>

<section class="card" style="margin-bottom:20px">
  <div class="qtm-section-label">Mô tả</div>
  <p style="white-space:pre-wrap">{{ tc_request.description }}</p>
  <p class="muted">Gửi lúc {{ tc_request.created_display }} — cập nhật lúc {{ tc_request.updated_display }}</p>
</section>

{% if tc_request.result_note %}
<section class="card" style="margin-bottom:20px">
  <div class="qtm-section-label">Kết quả</div>
  <p style="white-space:pre-wrap">{{ tc_request.result_note }}</p>
</section>
{% endif %}

<section class="card">
  <div class="qtm-section-label">Cập nhật</div>
  <form method="post" action="/tc-requests/save">
    <input type="hidden" name="request_id" value="{{ tc_request.id }}">
    <div class="form-row">
      <label for="tcreq-status">Trạng thái</label>
      <select id="tcreq-status" name="status" required>
        {% for value, label in status_options %}
        <option value="{{ value }}" {{ "selected" if tc_request.status == value }}>{{ label }}</option>
        {% endfor %}
      </select>
    </div>
    <div class="form-row">
      <label for="tcreq-result-note">Ghi chú / kết quả</label>
      <textarea id="tcreq-result-note" name="result_note" maxlength="5000" rows="4"
                placeholder="Vd: Đã thêm TC-09 vào freeze-balance, xem commit abc123">{{ tc_request.result_note or '' }}</textarea>
    </div>
    <button class="btn" type="submit">Lưu cập nhật</button>
  </form>
</section>
{% endblock %}
```

- [ ] **Step 7: Add the sidebar nav entry to `base.html`**

In `apps/ce_workflow_agent/templates/base.html`, find:

```html
          <a href="/notes" class="{{ 'active' if section == 'notes' }}"
             data-loading-link data-loading-message="Đang mở Notes…">
            <svg class="nav-icon" viewBox="0 0 20 20" fill="none"><path d="M5 3.5h8.5A1.5 1.5 0 0 1 15 5v10.5a1 1 0 0 1-1 1H5.5a1 1 0 0 1-1-1v-11a1 1 0 0 1 .5-1Z" stroke="currentColor" stroke-width="1.4" stroke-linejoin="round"/><path d="M7 7h5.5M7 10h5.5M7 13h3.5" stroke="currentColor" stroke-width="1.4" stroke-linecap="round"/></svg>
            Notes
          </a>
        </div>
```

Replace with:

```html
          <a href="/notes" class="{{ 'active' if section == 'notes' }}"
             data-loading-link data-loading-message="Đang mở Notes…">
            <svg class="nav-icon" viewBox="0 0 20 20" fill="none"><path d="M5 3.5h8.5A1.5 1.5 0 0 1 15 5v10.5a1 1 0 0 1-1 1H5.5a1 1 0 0 1-1-1v-11a1 1 0 0 1 .5-1Z" stroke="currentColor" stroke-width="1.4" stroke-linejoin="round"/><path d="M7 7h5.5M7 10h5.5M7 13h3.5" stroke="currentColor" stroke-width="1.4" stroke-linecap="round"/></svg>
            Notes
          </a>
          <a href="/tc-requests" class="{{ 'active' if section == 'tc-requests' }}"
             data-loading-link data-loading-message="Đang mở TC Requests…">
            <svg class="nav-icon" viewBox="0 0 20 20" fill="none"><path d="M4 5.5h12M4 10h12M4 14.5h7" stroke="currentColor" stroke-width="1.4" stroke-linecap="round"/></svg>
            TC Requests
          </a>
        </div>
```

- [ ] **Step 8: Run tests to verify they pass**

Run: `cd apps/ce_workflow_agent && ../../.venv/bin/python -m unittest test_tc_requests_route -v`
Expected: all 6 tests PASS

- [ ] **Step 9: Compile check, full suite, and commit**

```bash
.venv/bin/python -m compileall -q apps/ce_workflow_agent
.venv/bin/python -m unittest discover -s apps/ce_workflow_agent -p 'test_*.py'
git diff --check
git add apps/ce_workflow_agent/app.py apps/ce_workflow_agent/templates/tc_requests.html apps/ce_workflow_agent/templates/tc_request_detail.html apps/ce_workflow_agent/templates/base.html apps/ce_workflow_agent/test_tc_requests_route.py
git commit -m "Add TC Request Queue routes, templates, and nav entry"
```

---

## Task 3: Document the feature in CLAUDE.md

**Files:**
- Modify: `CLAUDE.md`

**Interfaces:**
- Consumes: nothing new — this is a documentation-only task describing Tasks 1-2's finished
  feature.

- [ ] **Step 1: Add a short section to `CLAUDE.md`**

In `CLAUDE.md`, find the `### The other 4 CSTool modules — "automated": "single"` pattern
section's end (right before the `## Testing convention` heading). Add a new subsection right
before `## Testing convention`:

```markdown
### TC Request Queue (`/tc-requests`) — a backlog, not an automation pipeline

`service_tc_requests.py` is a small SQLite-backed CRUD service (same structural pattern as
`service_notes.py`) letting an operator describe a desired new automated regression testcase
directly on the web app. It **only stores and displays requests** — it never generates, wires, or
runs any `browser_<feature>.py` / `REGRESSION_CASES` code, and there is no daemon/cron picking
requests up automatically (this repo/environment has none). A request gets resolved by a human
opening a real Claude Code session, working through the exact same manual process described in
the "When adding a 6th module" section above (with the user reviewing before anything runs
against live CS Tool), and then recording the outcome back onto the request via
`update_status()` (`done` + a `result_note` describing what was added, or `rejected` + a reason).
See `docs/superpowers/specs/2026-08-21-tc-request-queue-design.md` for the full design rationale,
including why a fully autonomous generate-and-run pipeline was explicitly rejected.
```

- [ ] **Step 2: Verify and commit**

```bash
git diff --check
git add CLAUDE.md
git commit -m "Document TC Request Queue in CLAUDE.md"
```
