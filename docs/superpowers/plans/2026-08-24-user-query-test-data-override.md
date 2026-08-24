# Editable, Persisted Test Data Per Testcase (user-query) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Let an operator override the input value(s) a specific "Thông tin tài khoản" (user-query) testcase uses (UserID, search value, reason text, or bulk file path), on the Data Test tab, persisted server-side — while the current hardcoded values stay as the default, recoverable at any time.

**Architecture:** A new tiny SQLite-backed service module (`service_test_data_override.py`) stores `(feature_slug, tc_id, field_key) → value`; absence of a row means "use the code-level default". A new schema dict (`USER_QUERY_TC_OVERRIDE_FIELDS`) in `app.py` lists, per TC, which fields are overridable and where their default comes from. The Data Test tab gets a new editable list built from that schema; the Regression tab's existing `test_data` display and the Run route both resolve through the same schema + storage, so what's shown always matches what actually runs.

**Tech Stack:** Python 3.11, FastAPI, Jinja2, `sqlite3` (stdlib), vanilla JS (`fetch`), `unittest`.

## Global Constraints

- Scope is `apps/ce_workflow_agent` only, feature `user-query` only, and only these 14 TCs: TC-01, TC-02, TC-03, TC-04, TC-05, TC-06, TC-07, TC-08, TC-09, TC-10, TC-11, TC-12, TC-13, TC-20.
- Do **not** touch TC-14, TC-15, TC-16, TC-17, TC-18, TC-19 (no override support for these — see spec's Non-goals).
- Do **not** touch `service_test_data_factory.py`, its routes, or its existing UI block in `feature_detail.html` (the "Tạo test data pack" form + pack history + reference table) — this feature is fully separate.
- Do **not** touch `browser_userquery.py` — every function there already takes these values as plain parameters; the override layer sits only in `app.py`.
- Never mutate `REGRESSION_CASES` module-level dicts/lists in place — when building a display copy with overridden values spliced in, always copy (`dict(entry)` / new list), never edit the original list/dict objects.
- Every task ends green on: `.venv/bin/python -m unittest discover -s apps/ce_workflow_agent -p 'test_*.py'`, `.venv/bin/python -m compileall -q apps/ce_workflow_agent packages/ce_clients`, `git diff --check` (run from repo root `/Users/lap15188/Documents/ai-suport`).
- New service module follows the exact structural pattern of `service_tc_requests.py`: SQLite via stdlib `sqlite3`, `DB_PATH` from `Path(os.getenv("CE_TEST_DATA_OVERRIDE_DB_PATH", str(Path(__file__).resolve().parent / ".data" / "test_data_overrides.sqlite3")))`, connection helper creates the table if missing, custom `TestDataOverrideError` exception.
- This repo's standing doc-sync rule (`CLAUDE.md`, "Keep the doc in sync whenever `REGRESSION_CASES` changes"): this plan does not change any TC's tested behavior or expected outcome, so `docs/features/user_query.md`'s `## Checklist regression` section needs no change. It does add an operator-facing capability, so Task 3 adds one short paragraph to that doc's `### Lưu ý chung khi test` section (under `# Test`) — no TC-id references there, matching that section's existing tone.

---

### Task 1: `service_test_data_override.py` — storage layer

**Files:**
- Create: `apps/ce_workflow_agent/service_test_data_override.py`
- Create: `apps/ce_workflow_agent/test_service_test_data_override.py`

**Interfaces:**
- Consumes: nothing from other tasks (first task, self-contained).
- Produces (used by Task 2, Task 3, Task 4):
  - `class TestDataOverrideError(Exception)`
  - `get_current_value(feature_slug: str, tc_id: str, field_key: str, default: str) -> str`
  - `set_override(feature_slug: str, tc_id: str, field_key: str, value: str, updated_by: str) -> None`
  - `reset_to_default(feature_slug: str, tc_id: str, field_key: str) -> None`
  - `list_overrides(feature_slug: str) -> dict[tuple[str, str], str]` — keyed by `(tc_id, field_key)`

- [ ] **Step 1: Write the failing tests**

Create `apps/ce_workflow_agent/test_service_test_data_override.py`:

```python
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import service_test_data_override as tdovsvc


class TestDataOverrideServiceTest(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_patch = patch.object(
            tdovsvc, "DB_PATH", Path(self.temp_dir.name) / "test_data_overrides.sqlite3"
        )
        self.db_patch.start()

    def tearDown(self):
        self.db_patch.stop()
        self.temp_dir.cleanup()

    def test_get_current_value_falls_back_to_default_when_absent(self):
        value = tdovsvc.get_current_value("user-query", "TC-02", "search_value", "040300018544")
        self.assertEqual(value, "040300018544")

    def test_set_override_then_get_returns_override_not_default(self):
        tdovsvc.set_override("user-query", "TC-02", "search_value", "099999999999", "trangtt2")
        value = tdovsvc.get_current_value("user-query", "TC-02", "search_value", "040300018544")
        self.assertEqual(value, "099999999999")

    def test_set_override_upserts_on_repeated_save(self):
        tdovsvc.set_override("user-query", "TC-02", "search_value", "111111111111", "trangtt2")
        tdovsvc.set_override("user-query", "TC-02", "search_value", "222222222222", "trangtt2")
        value = tdovsvc.get_current_value("user-query", "TC-02", "search_value", "040300018544")
        self.assertEqual(value, "222222222222")

    def test_set_override_rejects_empty_value(self):
        with self.assertRaises(tdovsvc.TestDataOverrideError):
            tdovsvc.set_override("user-query", "TC-02", "search_value", "   ", "trangtt2")

    def test_reset_to_default_removes_override(self):
        tdovsvc.set_override("user-query", "TC-02", "search_value", "099999999999", "trangtt2")
        tdovsvc.reset_to_default("user-query", "TC-02", "search_value")
        value = tdovsvc.get_current_value("user-query", "TC-02", "search_value", "040300018544")
        self.assertEqual(value, "040300018544")

    def test_reset_to_default_is_a_noop_when_no_override_exists(self):
        tdovsvc.reset_to_default("user-query", "TC-02", "search_value")  # must not raise
        value = tdovsvc.get_current_value("user-query", "TC-02", "search_value", "040300018544")
        self.assertEqual(value, "040300018544")

    def test_list_overrides_returns_only_matching_feature_keyed_by_tc_and_field(self):
        tdovsvc.set_override("user-query", "TC-02", "search_value", "099999999999", "trangtt2")
        tdovsvc.set_override("user-query", "TC-07", "lock_reason", "Lý do test khác", "trangtt2")
        tdovsvc.set_override("freeze-balance", "TC-01", "user_id", "999999999999999", "trangtt2")
        overrides = tdovsvc.list_overrides("user-query")
        self.assertEqual(
            overrides,
            {("TC-02", "search_value"): "099999999999", ("TC-07", "lock_reason"): "Lý do test khác"},
        )

    def test_isolated_per_feature_slug(self):
        tdovsvc.set_override("freeze-balance", "TC-02", "search_value", "888888888888", "trangtt2")
        value = tdovsvc.get_current_value("user-query", "TC-02", "search_value", "040300018544")
        self.assertEqual(value, "040300018544")


if __name__ == "__main__":
    unittest.main()
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `cd /Users/lap15188/Documents/ai-suport && .venv/bin/python -m unittest apps.ce_workflow_agent.test_service_test_data_override -v` (or `cd apps/ce_workflow_agent && ../../.venv/bin/python -m unittest test_service_test_data_override -v`)
Expected: FAIL/ERROR with `ModuleNotFoundError: No module named 'service_test_data_override'`

- [ ] **Step 3: Write the implementation**

Create `apps/ce_workflow_agent/service_test_data_override.py`:

```python
"""Per-testcase test-data overrides for CE Agent regression TCs.

A row's absence means "use the code-level default" — the default itself is never stored here,
only what an operator explicitly chose to override. Same structural pattern as
service_tc_requests.py: SQLite-backed, own .sqlite3 file, own DB_PATH env override."""

from __future__ import annotations

import os
import sqlite3
from datetime import datetime
from pathlib import Path


DB_PATH = Path(os.getenv(
    "CE_TEST_DATA_OVERRIDE_DB_PATH",
    str(Path(__file__).resolve().parent / ".data" / "test_data_overrides.sqlite3"),
))
MAX_VALUE_CHARS = 500


class TestDataOverrideError(Exception):
    pass


def _connection() -> sqlite3.Connection:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(str(DB_PATH), timeout=10)
    connection.row_factory = sqlite3.Row
    connection.execute("""
        CREATE TABLE IF NOT EXISTS test_data_overrides (
            feature_slug TEXT NOT NULL,
            tc_id TEXT NOT NULL,
            field_key TEXT NOT NULL,
            value TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            updated_by TEXT NOT NULL,
            PRIMARY KEY (feature_slug, tc_id, field_key)
        )
    """)
    return connection


def get_current_value(feature_slug: str, tc_id: str, field_key: str, default: str) -> str:
    try:
        with _connection() as connection:
            row = connection.execute(
                """
                SELECT value FROM test_data_overrides
                WHERE feature_slug = ? AND tc_id = ? AND field_key = ?
                """,
                (feature_slug, tc_id, field_key),
            ).fetchone()
    except (OSError, sqlite3.Error):
        return default
    return row["value"] if row else default


def set_override(feature_slug: str, tc_id: str, field_key: str, value: str, updated_by: str) -> None:
    clean_value = str(value or "").strip()
    if not clean_value:
        raise TestDataOverrideError("Giá trị mới không được để trống — dùng 'Dùng lại mặc định' nếu muốn bỏ override.")
    if len(clean_value) > MAX_VALUE_CHARS:
        raise TestDataOverrideError(f"Giá trị không được vượt quá {MAX_VALUE_CHARS} ký tự.")
    now = datetime.now().astimezone().isoformat(timespec="milliseconds")
    try:
        with _connection() as connection:
            connection.execute(
                """
                INSERT INTO test_data_overrides
                    (feature_slug, tc_id, field_key, value, updated_at, updated_by)
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT (feature_slug, tc_id, field_key)
                DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at,
                              updated_by = excluded.updated_by
                """,
                (feature_slug, tc_id, field_key, clean_value, now, str(updated_by or "").strip()[:200]),
            )
    except (OSError, sqlite3.Error) as exc:
        raise TestDataOverrideError(f"Không thể lưu override: {exc}") from None


def reset_to_default(feature_slug: str, tc_id: str, field_key: str) -> None:
    try:
        with _connection() as connection:
            connection.execute(
                """
                DELETE FROM test_data_overrides
                WHERE feature_slug = ? AND tc_id = ? AND field_key = ?
                """,
                (feature_slug, tc_id, field_key),
            )
    except (OSError, sqlite3.Error) as exc:
        raise TestDataOverrideError(f"Không thể reset override: {exc}") from None


def list_overrides(feature_slug: str) -> dict[tuple[str, str], str]:
    try:
        with _connection() as connection:
            rows = connection.execute(
                "SELECT tc_id, field_key, value FROM test_data_overrides WHERE feature_slug = ?",
                (feature_slug,),
            ).fetchall()
    except (OSError, sqlite3.Error):
        return {}
    return {(row["tc_id"], row["field_key"]): row["value"] for row in rows}
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `cd /Users/lap15188/Documents/ai-suport/apps/ce_workflow_agent && ../../.venv/bin/python -m unittest test_service_test_data_override -v`
Expected: all 8 tests PASS

- [ ] **Step 5: Run full repo checks**

```bash
cd /Users/lap15188/Documents/ai-suport
.venv/bin/python -m unittest discover -s apps/ce_workflow_agent -p 'test_*.py'
.venv/bin/python -m compileall -q apps/ce_workflow_agent packages/ce_clients
git diff --check
```

Expected: all green (149 previously-existing tests + 8 new = 157 total).

- [ ] **Step 6: Commit**

```bash
git add apps/ce_workflow_agent/service_test_data_override.py apps/ce_workflow_agent/test_service_test_data_override.py
git commit -m "Add service_test_data_override.py — per-TC test data override storage"
```

---

### Task 2: Field schema + Run-route resolution

**Files:**
- Modify: `apps/ce_workflow_agent/app.py` (add `USER_QUERY_TC_OVERRIDE_FIELDS` + `_resolve_override_values()` near `USER_QUERY_TC_CONFIG` at line ~1525; modify `user_query_regression_run()` at line ~5075 — see exact before/after below)
- Create: `apps/ce_workflow_agent/test_user_query_test_data_override_route.py`

**Interfaces:**
- Consumes: `service_test_data_override.get_current_value` (Task 1).
- Produces (used by Task 3, Task 4):
  - `USER_QUERY_TC_OVERRIDE_FIELDS: dict[str, list[dict]]` — each field dict has `"key"`, `"label"`, `"default"` (a zero-arg callable).
  - `_resolve_override_values(tc_id: str) -> dict[str, str]` — key → current value (override or default) for every overridable field of `tc_id`.
  - Import alias `tdovsvc` for `service_test_data_override` at the top of `app.py` (alongside the existing `tcreqsvc`/`tdfsvc` aliases).

First, read `apps/ce_workflow_agent/app.py` around line 1525 (`USER_QUERY_TC_CONFIG`) and line 4949-4958 (`USER_QUERY_LOCK_DESCRIPTION`/`USER_QUERY_FRAUD_COMMENT`/`USER_QUERY_MMF_TOGGLE_REASON`/`USER_QUERY_MMF_RESTORE_REASON`) and line 4773 (`_require_test_user_id`) and confirm they still read exactly as below before editing (this file has changed a lot this session — confirm current line numbers with `grep -n` first, do not assume the line numbers here are still exact):

```python
USER_QUERY_TC_CONFIG = {
    "TC-01": {"info_type": "ZALOPAY_ID", "search_value": None, "expect_not_found": False},
    "TC-02": {"info_type": "Số giấy tờ", "search_value": "040300018544", "expect_not_found": False},
    "TC-03": {"info_type": "ZALOPAY_ID", "search_value": "999999999999999", "expect_not_found": True},
    "TC-04": {"info_type": "Số điện thoại", "search_value": "84388838362", "expect_not_found": False},
    "TC-05": {"info_type": "Số điện thoại Zalo", "search_value": "84388838362", "expect_not_found": False},
    "TC-06": {"info_type": "ZALO_ID", "search_value": "5646320553329780240", "expect_not_found": False},
}
```

Note on TC-03: its "search_value" (`999999999999999`) is the fake, deliberately-nonexistent id that actually gets typed into the search box — `test_user_id` (the real account) is also passed to `search_profile()` but is irrelevant to the pass/fail check since `expect_not_found=True` skips the found-user-id-matches check. So TC-03's overridable field is named `search_value` (the fake id), **not** `user_id` — there is no `user_id` override for TC-03.

- [ ] **Step 1: Write the failing tests**

Create `apps/ce_workflow_agent/test_user_query_test_data_override_route.py`:

```python
import os
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

APP_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(APP_DIR))
os.environ.setdefault("WEB_PASSWORD", "test-password")
os.environ.setdefault("OUTAPP_TICKET_TEST_USER_ID", "250505000000976")
os.environ.setdefault("WEB_SECRET_KEY", "test-secret-key")

import app as webapp  # noqa: E402


class ResolveOverrideValuesTest(unittest.TestCase):
    def test_returns_defaults_when_nothing_overridden(self):
        with patch.object(webapp.tdovsvc, "get_current_value", side_effect=lambda _f, _t, _k, default: default):
            values = webapp._resolve_override_values("TC-02")
        self.assertEqual(values["user_id"], "250505000000976")
        self.assertEqual(values["search_value"], "040300018544")

    def test_returns_override_when_present(self):
        def fake_get_current_value(_feature, tc_id, field_key, default):
            if tc_id == "TC-02" and field_key == "search_value":
                return "099999999999"
            return default

        with patch.object(webapp.tdovsvc, "get_current_value", side_effect=fake_get_current_value):
            values = webapp._resolve_override_values("TC-02")
        self.assertEqual(values["search_value"], "099999999999")
        self.assertEqual(values["user_id"], "250505000000976")

    def test_tc03_has_only_search_value_field_not_user_id(self):
        with patch.object(webapp.tdovsvc, "get_current_value", side_effect=lambda _f, _t, _k, default: default):
            values = webapp._resolve_override_values("TC-03")
        self.assertEqual(set(values.keys()), {"search_value"})
        self.assertEqual(values["search_value"], "999999999999999")

    def test_tc12_has_only_file_path_field(self):
        with patch.object(webapp.tdovsvc, "get_current_value", side_effect=lambda _f, _t, _k, default: default):
            values = webapp._resolve_override_values("TC-12")
        self.assertEqual(set(values.keys()), {"file_path"})

    def test_unknown_tc_returns_empty_dict(self):
        self.assertEqual(webapp._resolve_override_values("TC-99"), {})

    def test_all_14_scoped_tcs_have_a_schema_entry(self):
        for tc_id in ["TC-01", "TC-02", "TC-03", "TC-04", "TC-05", "TC-06", "TC-07", "TC-08",
                      "TC-09", "TC-10", "TC-11", "TC-12", "TC-13", "TC-20"]:
            self.assertIn(tc_id, webapp.USER_QUERY_TC_OVERRIDE_FIELDS, f"missing schema for {tc_id}")

    def test_excluded_tcs_have_no_schema_entry(self):
        for tc_id in ["TC-14", "TC-15", "TC-16", "TC-17", "TC-18", "TC-19"]:
            self.assertNotIn(tc_id, webapp.USER_QUERY_TC_OVERRIDE_FIELDS)


class RegressionRunUsesOverrideTest(unittest.IsolatedAsyncioTestCase):
    async def test_tc02_run_uses_overridden_search_value(self):
        request = type("Req", (), {"session": {}})()

        async def fake_search_profile(user_id, info_type=None, search_value=None, expect_not_found=False):
            self.assertEqual(search_value, "099999999999")
            return {"fields": {"UserID": user_id}, "sections": None, "kyc_detail": None}

        def fake_get_current_value(_feature, tc_id, field_key, default):
            if tc_id == "TC-02" and field_key == "search_value":
                return "099999999999"
            return default

        with patch.object(webapp.buqsvc, "search_profile", side_effect=fake_search_profile), \
             patch.object(webapp.tdovsvc, "get_current_value", side_effect=fake_get_current_value):
            await webapp.user_query_regression_run(request, "TC-02", user="qe")


if __name__ == "__main__":
    unittest.main()
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `cd /Users/lap15188/Documents/ai-suport/apps/ce_workflow_agent && ../../.venv/bin/python -m unittest test_user_query_test_data_override_route -v`
Expected: FAIL with `AttributeError: module 'app' has no attribute 'tdovsvc'` (or `_resolve_override_values`)

- [ ] **Step 3: Add the `tdovsvc` import**

Find the existing service-module import block in `apps/ce_workflow_agent/app.py` (near the top, alongside `import service_tc_requests as tcreqsvc` / `import service_test_data_factory as tdfsvc`) and add, in the same block:

```python
import service_test_data_override as tdovsvc
```

- [ ] **Step 4: Add `USER_QUERY_TC_OVERRIDE_FIELDS` and `_resolve_override_values()`**

Find `USER_QUERY_TC_CONFIG = {` in `app.py` (currently ~line 1525) and add this immediately after the dict's closing `}`:

```python
# Field schema for the editable-test-data feature (Data Test tab) — one entry per TC that
# supports an override, each field's "default" a zero-arg callable so it's read live from the
# same constant the route already used, never duplicated as a second literal. TC-14/15/16
# (act on whichever row is first/last in a live real-customer queue — no "test data" concept)
# and TC-17/18/19 (deliberately self-generate a brand-new UserID+phone every Run) are
# intentionally absent — see docs/superpowers/specs/2026-08-24-user-query-test-data-override-design.md.
USER_QUERY_TC_OVERRIDE_FIELDS = {
    "TC-01": [
        {"key": "user_id", "label": "UserId", "default": _require_test_user_id},
    ],
    "TC-02": [
        {"key": "user_id", "label": "UserId", "default": _require_test_user_id},
        {"key": "search_value", "label": "Số giấy tờ",
         "default": lambda: USER_QUERY_TC_CONFIG["TC-02"]["search_value"]},
    ],
    # Không có field "user_id" riêng cho TC-03 — search_value CHÍNH là id giả dùng để tra (test
    # user thật chỉ truyền kèm cho search_profile() nhưng bị bỏ qua vì expect_not_found=True).
    "TC-03": [
        {"key": "search_value", "label": "UserId giả (không tồn tại)",
         "default": lambda: USER_QUERY_TC_CONFIG["TC-03"]["search_value"]},
    ],
    "TC-04": [
        {"key": "user_id", "label": "UserId", "default": _require_test_user_id},
        {"key": "search_value", "label": "Số điện thoại",
         "default": lambda: USER_QUERY_TC_CONFIG["TC-04"]["search_value"]},
    ],
    "TC-05": [
        {"key": "user_id", "label": "UserId", "default": _require_test_user_id},
        {"key": "search_value", "label": "Số điện thoại Zalo",
         "default": lambda: USER_QUERY_TC_CONFIG["TC-05"]["search_value"]},
    ],
    "TC-06": [
        {"key": "user_id", "label": "UserId", "default": _require_test_user_id},
        {"key": "search_value", "label": "Zalo ID",
         "default": lambda: USER_QUERY_TC_CONFIG["TC-06"]["search_value"]},
    ],
    "TC-07": [
        {"key": "user_id", "label": "UserId", "default": _require_test_user_id},
        {"key": "lock_reason", "label": "Lý do khóa",
         "default": lambda: buqsvc.DEFAULT_LOCK_REASON},
    ],
    "TC-08": [
        {"key": "user_id", "label": "UserId", "default": _require_test_user_id},
        {"key": "fraud_comment", "label": "Mô tả (nội dung ghi chú)",
         "default": lambda: USER_QUERY_FRAUD_COMMENT},
    ],
    "TC-09": [
        {"key": "user_id", "label": "UserId", "default": _require_test_user_id},
        {"key": "toggle_reason", "label": "Lý do khóa/mở MMF",
         "default": lambda: USER_QUERY_MMF_TOGGLE_REASON},
    ],
    "TC-10": [
        {"key": "user_id", "label": "UserId", "default": _require_test_user_id},
    ],
    "TC-11": [
        {"key": "user_id", "label": "UserId", "default": _require_test_user_id},
    ],
    "TC-12": [
        {"key": "file_path", "label": "File upload",
         "default": lambda: buqsvc.BULK_ACCOUNT_TEST_FILE},
    ],
    "TC-13": [
        {"key": "file_path", "label": "File upload",
         "default": lambda: buqsvc.BULK_MMF_TEST_FILE},
    ],
    "TC-20": [
        {"key": "user_id", "label": "UserId", "default": _require_test_user_id},
    ],
}


def _resolve_override_values(tc_id: str) -> dict:
    """Current value (override if saved, else default) for every overridable field of `tc_id`.
    Single source both the Run route and the Data Test tab / Regression tab display resolve
    through, so none of them can drift from what the others show/use."""
    return {
        field["key"]: tdovsvc.get_current_value(
            "user-query", tc_id, field["key"], field["default"](),
        )
        for field in USER_QUERY_TC_OVERRIDE_FIELDS.get(tc_id, [])
    }
```

Note: `USER_QUERY_LOCK_DESCRIPTION`/`USER_QUERY_FRAUD_COMMENT`/`USER_QUERY_MMF_TOGGLE_REASON` are defined later in the file (~line 4949) than `USER_QUERY_TC_CONFIG` (~line 1525) — since the `default` values are wrapped in lambdas/function references (not evaluated at dict-definition time), this is fine; Python only resolves the names inside a lambda body when the lambda is *called*, which happens well after module load (on a real request). `_require_test_user_id` and `buqsvc.DEFAULT_LOCK_REASON`/`buqsvc.BULK_ACCOUNT_TEST_FILE`/`buqsvc.BULK_MMF_TEST_FILE` are already defined/imported earlier in the file, so those references work immediately too.

- [ ] **Step 5: Wire the 14 Run-route branches through `_resolve_override_values()`**

In `user_query_regression_run()` (~line 5075), replace each of the following blocks. Read the current exact text with `grep -n 'if tc_id == "TC-0' apps/ce_workflow_agent/app.py` first to confirm line numbers haven't shifted, then edit each block:

**TC-07** — before:
```python
    if tc_id == "TC-07":
        try:
            await buqsvc.create_account_request(
                test_user_id, "Khóa tài khoản", USER_QUERY_LOCK_DESCRIPTION,
                reason=buqsvc.DEFAULT_LOCK_REASON,
            )
            locked = await buqsvc.search_profile(test_user_id, info_type="ZALOPAY_ID")
            locked_status = locked["fields"].get("Trạng thái", "")
        except buqsvc.BrowserUserQueryError as e:
            raise HTTPException(status_code=400, detail=f"Lỗi khi tạo yêu cầu khóa: {e}")

        try:
            await buqsvc.create_account_request(
                test_user_id, "Mở khóa tài khoản", USER_QUERY_UNLOCK_DESCRIPTION,
            )
            unlocked = await buqsvc.search_profile(test_user_id, info_type="ZALOPAY_ID")
            unlocked_status = unlocked["fields"].get("Trạng thái", "")
        except buqsvc.BrowserUserQueryError as e:
            raise HTTPException(
                status_code=400,
                detail=f"Đã khóa thành công (Trạng thái: {locked_status}) NHƯNG mở khóa lại thất "
                       f"bại: {e} — cần vào CS Tool mở khóa tay trước khi chạy các TC khác.",
            )
```

after (only the `test_user_id`/reason substitutions change; everything else identical):
```python
    if tc_id == "TC-07":
        values = _resolve_override_values("TC-07")
        try:
            await buqsvc.create_account_request(
                values["user_id"], "Khóa tài khoản", USER_QUERY_LOCK_DESCRIPTION,
                reason=values["lock_reason"],
            )
            locked = await buqsvc.search_profile(values["user_id"], info_type="ZALOPAY_ID")
            locked_status = locked["fields"].get("Trạng thái", "")
        except buqsvc.BrowserUserQueryError as e:
            raise HTTPException(status_code=400, detail=f"Lỗi khi tạo yêu cầu khóa: {e}")

        try:
            await buqsvc.create_account_request(
                values["user_id"], "Mở khóa tài khoản", USER_QUERY_UNLOCK_DESCRIPTION,
            )
            unlocked = await buqsvc.search_profile(values["user_id"], info_type="ZALOPAY_ID")
            unlocked_status = unlocked["fields"].get("Trạng thái", "")
        except buqsvc.BrowserUserQueryError as e:
            raise HTTPException(
                status_code=400,
                detail=f"Đã khóa thành công (Trạng thái: {locked_status}) NHƯNG mở khóa lại thất "
                       f"bại: {e} — cần vào CS Tool mở khóa tay trước khi chạy các TC khác.",
            )
```

**TC-08** — before:
```python
    if tc_id == "TC-08":
        try:
            marked = await buqsvc.set_fraud_status(test_user_id, True, USER_QUERY_FRAUD_COMMENT)
        except buqsvc.BrowserUserQueryError as e:
            raise HTTPException(status_code=400, detail=f"Lỗi khi đánh dấu gian lận: {e}")

        try:
            unmarked = await buqsvc.set_fraud_status(test_user_id, False, USER_QUERY_FRAUD_COMMENT)
```

after:
```python
    if tc_id == "TC-08":
        values = _resolve_override_values("TC-08")
        try:
            marked = await buqsvc.set_fraud_status(values["user_id"], True, values["fraud_comment"])
        except buqsvc.BrowserUserQueryError as e:
            raise HTTPException(status_code=400, detail=f"Lỗi khi đánh dấu gian lận: {e}")

        try:
            unmarked = await buqsvc.set_fraud_status(values["user_id"], False, values["fraud_comment"])
```

**TC-09** — before:
```python
    if tc_id == "TC-09":
        try:
            toggled = await buqsvc.toggle_mmf_lock(test_user_id, USER_QUERY_MMF_TOGGLE_REASON)
        except buqsvc.BrowserUserQueryError as e:
            raise HTTPException(status_code=400, detail=f"Lỗi khi khóa/mở khóa MMF: {e}")

        try:
            restored = await buqsvc.toggle_mmf_lock(test_user_id, USER_QUERY_MMF_RESTORE_REASON)
```

after:
```python
    if tc_id == "TC-09":
        values = _resolve_override_values("TC-09")
        try:
            toggled = await buqsvc.toggle_mmf_lock(values["user_id"], values["toggle_reason"])
        except buqsvc.BrowserUserQueryError as e:
            raise HTTPException(status_code=400, detail=f"Lỗi khi khóa/mở khóa MMF: {e}")

        try:
            restored = await buqsvc.toggle_mmf_lock(values["user_id"], USER_QUERY_MMF_RESTORE_REASON)
```

(The restore-call reason stays hardcoded — only the first toggle's reason is in scope, per the design spec's field table.)

**TC-10** — before:
```python
    if tc_id == "TC-10":
        try:
            result = await buqsvc.open_device_activity_log(test_user_id)
```

after:
```python
    if tc_id == "TC-10":
        try:
            result = await buqsvc.open_device_activity_log(_resolve_override_values("TC-10")["user_id"])
```

**TC-11** — before:
```python
    if tc_id == "TC-11":
        try:
            result = await buqsvc.search_request_list(
                request_type="Mở khóa tài khoản", search_value=test_user_id, status="DONE",
                verify_export=True,
            )
```

after:
```python
    if tc_id == "TC-11":
        try:
            result = await buqsvc.search_request_list(
                request_type="Mở khóa tài khoản",
                search_value=_resolve_override_values("TC-11")["user_id"], status="DONE",
                verify_export=True,
            )
```

**TC-12** — before:
```python
    if tc_id == "TC-12":
        try:
            rows = await buqsvc.bulk_toggle_account_via_file(buqsvc.BULK_ACCOUNT_TEST_FILE)
```

after:
```python
    if tc_id == "TC-12":
        try:
            rows = await buqsvc.bulk_toggle_account_via_file(_resolve_override_values("TC-12")["file_path"])
```

**TC-13** — before:
```python
    if tc_id == "TC-13":
        try:
            result = await buqsvc.bulk_toggle_mmf_via_file(buqsvc.BULK_MMF_TEST_FILE)
```

after:
```python
    if tc_id == "TC-13":
        try:
            result = await buqsvc.bulk_toggle_mmf_via_file(_resolve_override_values("TC-13")["file_path"])
```

**TC-20** — before:
```python
    if tc_id == "TC-20":
        try:
            result = await buqsvc.view_tap2pay_card_history(test_user_id)
```

after:
```python
    if tc_id == "TC-20":
        try:
            result = await buqsvc.view_tap2pay_card_history(_resolve_override_values("TC-20")["user_id"])
```

**TC-01..06 generic branch** — before:
```python
    cfg = USER_QUERY_TC_CONFIG.get(tc_id)
    if cfg is None:
        raise HTTPException(status_code=404, detail=f"Không có cấu hình automation cho {tc_id}")
    try:
        result = await buqsvc.search_profile(test_user_id, info_type=cfg["info_type"],
                                              search_value=cfg["search_value"],
                                              expect_not_found=cfg["expect_not_found"])
    except buqsvc.BrowserUserQueryError as e:
        raise HTTPException(status_code=400, detail=str(e))
```

after:
```python
    cfg = USER_QUERY_TC_CONFIG.get(tc_id)
    if cfg is None:
        raise HTTPException(status_code=404, detail=f"Không có cấu hình automation cho {tc_id}")
    values = _resolve_override_values(tc_id)
    lookup_user_id = values.get("user_id", test_user_id)
    lookup_search_value = values.get("search_value", cfg["search_value"])
    try:
        result = await buqsvc.search_profile(lookup_user_id, info_type=cfg["info_type"],
                                              search_value=lookup_search_value,
                                              expect_not_found=cfg["expect_not_found"])
    except buqsvc.BrowserUserQueryError as e:
        raise HTTPException(status_code=400, detail=str(e))
```

(TC-01 has no `search_value` override field, so `values.get("search_value", cfg["search_value"])` falls back to `cfg["search_value"]` — which is `None` for TC-01, and `search_profile()` already defaults `search_value` to its `user_id` argument when `None`, so TC-01 correctly searches by whatever `user_id` was resolved. TC-03 has no `user_id` override field, so `lookup_user_id` falls back to plain `test_user_id`, matching current behavior exactly.)

- [ ] **Step 6: Run tests to verify they pass**

Run: `cd /Users/lap15188/Documents/ai-suport/apps/ce_workflow_agent && ../../.venv/bin/python -m unittest test_user_query_test_data_override_route -v`
Expected: all tests PASS

- [ ] **Step 7: Run full repo checks**

```bash
cd /Users/lap15188/Documents/ai-suport
.venv/bin/python -m unittest discover -s apps/ce_workflow_agent -p 'test_*.py'
.venv/bin/python -m compileall -q apps/ce_workflow_agent packages/ce_clients
git diff --check
```

- [ ] **Step 8: Commit**

```bash
git add apps/ce_workflow_agent/app.py apps/ce_workflow_agent/test_user_query_test_data_override_route.py
git commit -m "Resolve user-query TC input values through override store before Run"
```

---

### Task 3: Data Test tab UI — edit / save / reset

**Files:**
- Modify: `apps/ce_workflow_agent/app.py` (two new routes)
- Modify: `apps/ce_workflow_agent/templates/feature_detail.html` (new UI block + JS; remove one stale block)
- Modify: `apps/ce_workflow_agent/docs/features/user_query.md` (one short paragraph)
- Modify: `apps/ce_workflow_agent/test_user_query_test_data_override_route.py` (append route tests)

**Interfaces:**
- Consumes: `USER_QUERY_TC_OVERRIDE_FIELDS` (Task 2), `tdovsvc.set_override`/`reset_to_default`/`list_overrides` (Task 1).
- Produces (used by Task 4 only for the `list_overrides` read pattern, already available since Task 1): two new routes:
  - `POST /features/user-query/test-data-override/save` — form fields `tc_id`, `field_key`, `value`. Returns `{"value": <current value after save>}` on success; on `TestDataOverrideError`, `HTTPException(400, detail=str(e))`.
  - `POST /features/user-query/test-data-override/reset` — form fields `tc_id`, `field_key`. Returns `{"value": <default value after reset>}`.

- [ ] **Step 1: Write the failing tests**

Append to `apps/ce_workflow_agent/test_user_query_test_data_override_route.py` (add this class before the `if __name__ == "__main__":` line):

```python
class SaveResetOverrideRouteTest(unittest.IsolatedAsyncioTestCase):
    async def test_save_route_persists_and_returns_current_value(self):
        request = type("Req", (), {"session": {}})()
        with patch.object(webapp.tdovsvc, "set_override") as set_override:
            response = await webapp.user_query_test_data_override_save(
                request, tc_id="TC-02", field_key="search_value", value="099999999999", user="qe",
            )
        set_override.assert_called_once_with(
            "user-query", "TC-02", "search_value", "099999999999", "qe",
        )
        self.assertEqual(response["value"], "099999999999")

    async def test_save_route_rejects_field_not_in_schema(self):
        request = type("Req", (), {"session": {}})()
        with self.assertRaises(webapp.HTTPException):
            await webapp.user_query_test_data_override_save(
                request, tc_id="TC-02", field_key="not_a_real_field", value="x", user="qe",
            )

    async def test_save_route_propagates_service_error_as_400(self):
        request = type("Req", (), {"session": {}})()
        with patch.object(
            webapp.tdovsvc, "set_override",
            side_effect=webapp.tdovsvc.TestDataOverrideError("Giá trị không được để trống"),
        ):
            with self.assertRaises(webapp.HTTPException) as ctx:
                await webapp.user_query_test_data_override_save(
                    request, tc_id="TC-02", field_key="search_value", value="   ", user="qe",
                )
        self.assertEqual(ctx.exception.status_code, 400)

    async def test_reset_route_resets_and_returns_default(self):
        request = type("Req", (), {"session": {}})()
        with patch.object(webapp.tdovsvc, "reset_to_default") as reset_to_default, \
             patch.object(webapp, "_require_test_user_id", return_value="250505000000976"):
            response = await webapp.user_query_test_data_override_reset(
                request, tc_id="TC-02", field_key="search_value", user="qe",
            )
        reset_to_default.assert_called_once_with("user-query", "TC-02", "search_value")
        self.assertEqual(response["value"], "040300018544")

    def test_datatest_tab_template_has_override_block_and_routes(self):
        template_text = (APP_DIR / "templates" / "feature_detail.html").read_text(encoding="utf-8")
        self.assertIn("test-data-override", template_text)
        self.assertIn("/features/user-query/test-data-override/save", template_text)
        self.assertIn("/features/user-query/test-data-override/reset", template_text)
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `cd /Users/lap15188/Documents/ai-suport/apps/ce_workflow_agent && ../../.venv/bin/python -m unittest test_user_query_test_data_override_route -v`
Expected: FAIL with `AttributeError: module 'app' has no attribute 'user_query_test_data_override_save'`

- [ ] **Step 3: Add the two routes**

In `apps/ce_workflow_agent/app.py`, find the existing per-feature test-data routes (search for `/test-data/{pack_id}/verify` — the `feature_verify_test_data_pack` route) and add these two new routes directly after it:

```python
@app.post("/features/user-query/test-data-override/save")
async def user_query_test_data_override_save(
    request: Request, tc_id: str = Form(...), field_key: str = Form(...),
    value: str = Form(...), user: str = Depends(require_login),
):
    fields = USER_QUERY_TC_OVERRIDE_FIELDS.get(tc_id, [])
    if field_key not in {f["key"] for f in fields}:
        raise HTTPException(status_code=400, detail=f"Field '{field_key}' không hợp lệ cho {tc_id}.")
    try:
        tdovsvc.set_override("user-query", tc_id, field_key, value, user)
    except tdovsvc.TestDataOverrideError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return {"value": tdovsvc.get_current_value("user-query", tc_id, field_key, value)}


@app.post("/features/user-query/test-data-override/reset")
async def user_query_test_data_override_reset(
    request: Request, tc_id: str = Form(...), field_key: str = Form(...),
    user: str = Depends(require_login),
):
    fields = USER_QUERY_TC_OVERRIDE_FIELDS.get(tc_id, [])
    field = next((f for f in fields if f["key"] == field_key), None)
    if field is None:
        raise HTTPException(status_code=400, detail=f"Field '{field_key}' không hợp lệ cho {tc_id}.")
    try:
        tdovsvc.reset_to_default("user-query", tc_id, field_key)
    except tdovsvc.TestDataOverrideError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return {"value": field["default"]()}
```

`Form` is already imported at the top of `app.py` (`from fastapi import FastAPI, Request, Depends, Form, HTTPException`) and the `= Form(...)` parameter style is the dominant convention in this file (81 occurrences vs. 3 manual `await request.form()` calls) — the two routes above already use it; no changes needed to the import line.

- [ ] **Step 4: Feed `USER_QUERY_TC_OVERRIDE_FIELDS` + current values into the Data Test tab template context**

Find where `feature_detail()` (the `GET /features/{slug}` route) builds the context passed to `render(request, "feature_detail.html", ...)` — it already computes `test_data_factory`/`test_data_packs`/`test_data_guide` conditionally for slugs that have a `tdfsvc` schema. Add, alongside those (compute unconditionally — this list only has entries when `slug == "user-query"`, so it's naturally empty/absent for other features):

```python
    test_data_override_rows = []
    if slug == "user-query":
        current_overrides = tdovsvc.list_overrides("user-query")
        for tc_id, fields in USER_QUERY_TC_OVERRIDE_FIELDS.items():
            for field in fields:
                default_value = field["default"]()
                current_value = current_overrides.get((tc_id, field["key"]), default_value)
                test_data_override_rows.append({
                    "tc_id": tc_id, "field_key": field["key"], "label": field["label"],
                    "current_value": current_value, "default_value": default_value,
                    "is_overridden": current_value != default_value,
                })
```

and pass `test_data_override_rows=test_data_override_rows` into the `render(...)` call.

- [ ] **Step 5: Add the UI block to `feature_detail.html`**

Find the `datatest-section` block. Directly after its closing `</div>` for `test-data-factory-grid` (before the `{% if test_data_packs %}` history block, or after it — either position works; put it right after the main form/output grid, before "Lịch sử data pack"), add:

```html
  {% if test_data_override_rows %}
  <div class="test-data-override-block" id="test-data-override">
    <h3>🔧 Giá trị đang dùng cho từng testcase</h3>
    <p class="muted">Mặc định là giá trị hardcode trong code. Sửa để đổi giá trị mà nút "Run" ở tab Regression sẽ dùng — "Dùng lại mặc định" để bỏ override.</p>
    <div class="test-data-override-list">
      {% for row in test_data_override_rows %}
      <div class="test-data-override-row" id="tdov-row-{{ row.tc_id }}-{{ row.field_key }}">
        <span class="test-data-override-tc">{{ row.tc_id }}</span>
        <span class="test-data-override-label">{{ row.label }}</span>
        <span class="test-data-override-value" id="tdov-value-{{ row.tc_id }}-{{ row.field_key }}">{{ row.current_value }}</span>
        {% if row.is_overridden %}<span class="test-data-override-badge" id="tdov-badge-{{ row.tc_id }}-{{ row.field_key }}">(đã đổi)</span>{% endif %}
        <input type="text" class="test-data-override-input" id="tdov-input-{{ row.tc_id }}-{{ row.field_key }}"
               value="{{ row.current_value }}" style="display:none">
        <button type="button" class="btn secondary small" id="tdov-edit-{{ row.tc_id }}-{{ row.field_key }}"
                onclick="editOverride('{{ row.tc_id }}', '{{ row.field_key }}')">Sửa</button>
        <button type="button" class="btn small" id="tdov-save-{{ row.tc_id }}-{{ row.field_key }}"
                onclick="saveOverride('{{ row.tc_id }}', '{{ row.field_key }}')" style="display:none">Lưu</button>
        <button type="button" class="btn secondary small" id="tdov-cancel-{{ row.tc_id }}-{{ row.field_key }}"
                onclick="cancelEditOverride('{{ row.tc_id }}', '{{ row.field_key }}')" style="display:none">Hủy</button>
        <button type="button" class="btn secondary small" id="tdov-reset-{{ row.tc_id }}-{{ row.field_key }}"
                onclick="resetOverride('{{ row.tc_id }}', '{{ row.field_key }}')"
                style="{{ '' if row.is_overridden else 'display:none' }}">Dùng lại mặc định</button>
      </div>
      {% endfor %}
    </div>
  </div>
  {% endif %}
```

Then remove this now-stale block (it claims TC-17/18/19 still read a session-shared gRPC UserID from the Data Test tab — that stopped being true earlier this session, when TC-17/18/19 were changed to always self-generate a brand-new UserID+phone on every Run; this block was missed during that cleanup):

```html
  {% if grpc_created_user_id %}
  <div style="margin-top:16px; padding-top:16px; border-top:1px solid var(--border)">
    <p class="muted" style="font-size:13px; margin:0">
      ✓ TC-17/18/19 đang tự động dùng UserID: <b>{{ grpc_created_user_id }}</b> (tạo qua gRPC ở
      <a href="/data-test">Tools &gt; Data Test</a>, chỉ áp dụng cho session hiện tại của bạn —
      xoá/tạo mới cũng ở đó).
    </p>
  </div>
  {% endif %}
```

(Leave `grpc_created_user_id` itself computed in the route if other code still reads it — only remove this template block. If a search shows nothing else in `feature_detail.html` or `app.py`'s `feature_detail()` route references `grpc_created_user_id` after this removal, it's fine to leave the now-unused context variable — that's outside this task's scope to clean up further.)

- [ ] **Step 6: Add the JS**

Near `saveTestDataValue`/`loadTestData` in `feature_detail.html`'s `<script>` block, add:

```javascript
  function editOverride(tcId, fieldKey) {
    document.getElementById('tdov-value-' + tcId + '-' + fieldKey).style.display = 'none';
    const badge = document.getElementById('tdov-badge-' + tcId + '-' + fieldKey);
    if (badge) badge.style.display = 'none';
    document.getElementById('tdov-input-' + tcId + '-' + fieldKey).style.display = '';
    document.getElementById('tdov-edit-' + tcId + '-' + fieldKey).style.display = 'none';
    document.getElementById('tdov-save-' + tcId + '-' + fieldKey).style.display = '';
    document.getElementById('tdov-cancel-' + tcId + '-' + fieldKey).style.display = '';
  }

  function cancelEditOverride(tcId, fieldKey) {
    document.getElementById('tdov-input-' + tcId + '-' + fieldKey).style.display = 'none';
    document.getElementById('tdov-value-' + tcId + '-' + fieldKey).style.display = '';
    const badge = document.getElementById('tdov-badge-' + tcId + '-' + fieldKey);
    if (badge) badge.style.display = '';
    document.getElementById('tdov-edit-' + tcId + '-' + fieldKey).style.display = '';
    document.getElementById('tdov-save-' + tcId + '-' + fieldKey).style.display = 'none';
    document.getElementById('tdov-cancel-' + tcId + '-' + fieldKey).style.display = 'none';
  }

  async function saveOverride(tcId, fieldKey) {
    const input = document.getElementById('tdov-input-' + tcId + '-' + fieldKey);
    const saveBtn = document.getElementById('tdov-save-' + tcId + '-' + fieldKey);
    saveBtn.disabled = true;
    try {
      const res = await fetch('/features/user-query/test-data-override/save', {
        method: 'POST',
        headers: { 'Content-Type': 'application/x-www-form-urlencoded' },
        body: 'tc_id=' + encodeURIComponent(tcId) + '&field_key=' + encodeURIComponent(fieldKey)
              + '&value=' + encodeURIComponent(input.value),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || ('HTTP ' + res.status));
      applyOverrideDisplay(tcId, fieldKey, data.value, true);
      cancelEditOverride(tcId, fieldKey);
      document.getElementById('tdov-reset-' + tcId + '-' + fieldKey).style.display = '';
    } catch (e) {
      alert('Không lưu được: ' + e.message);
    } finally {
      saveBtn.disabled = false;
    }
  }

  async function resetOverride(tcId, fieldKey) {
    const resetBtn = document.getElementById('tdov-reset-' + tcId + '-' + fieldKey);
    resetBtn.disabled = true;
    try {
      const res = await fetch('/features/user-query/test-data-override/reset', {
        method: 'POST',
        headers: { 'Content-Type': 'application/x-www-form-urlencoded' },
        body: 'tc_id=' + encodeURIComponent(tcId) + '&field_key=' + encodeURIComponent(fieldKey),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || ('HTTP ' + res.status));
      applyOverrideDisplay(tcId, fieldKey, data.value, false);
      resetBtn.style.display = 'none';
    } catch (e) {
      alert('Không reset được: ' + e.message);
    } finally {
      resetBtn.disabled = false;
    }
  }

  function applyOverrideDisplay(tcId, fieldKey, value, isOverridden) {
    document.getElementById('tdov-value-' + tcId + '-' + fieldKey).textContent = value;
    document.getElementById('tdov-input-' + tcId + '-' + fieldKey).value = value;
    let badge = document.getElementById('tdov-badge-' + tcId + '-' + fieldKey);
    if (isOverridden && !badge) {
      badge = document.createElement('span');
      badge.className = 'test-data-override-badge';
      badge.id = 'tdov-badge-' + tcId + '-' + fieldKey;
      badge.textContent = '(đã đổi)';
      document.getElementById('tdov-value-' + tcId + '-' + fieldKey).insertAdjacentElement('afterend', badge);
    } else if (!isOverridden && badge) {
      badge.remove();
    }
    // Regression tab's test_data list (Task 4) shows the same current value under the same
    // tc_id/field_key convention as saveTestDataValue()/loadTestData() — keep it in sync here
    // too so switching tabs never shows a stale value without a reload.
    saveTestDataValue(tcId, fieldKey, value);
  }
```

- [ ] **Step 7: Add a minimal CSS block**

In `apps/ce_workflow_agent/static/style.css`, add:

```css
.test-data-override-block { margin-top: 20px; padding-top: 16px; border-top: 1px solid var(--border); }
.test-data-override-row { display: flex; align-items: center; gap: 10px; padding: 6px 0; flex-wrap: wrap; font-size: 13px; }
.test-data-override-tc { font-weight: 700; width: 56px; flex-shrink: 0; }
.test-data-override-label { color: var(--muted); width: 200px; flex-shrink: 0; }
.test-data-override-value { flex: 1; min-width: 120px; }
.test-data-override-badge { color: var(--muted); font-size: 11px; }
.test-data-override-input { flex: 1; min-width: 160px; padding: 4px 8px; }
```

- [ ] **Step 8: Add the doc paragraph**

In `apps/ce_workflow_agent/docs/features/user_query.md`, find the `### Lưu ý chung khi test` section (under `# Test`) and add one bullet:

```markdown
- Tab **🧬 Data Test** có khối "Giá trị đang dùng cho từng testcase" — cho đổi UserID/giá trị tra cứu/lý do/đường dẫn file mà TC-01→13, TC-20 sẽ dùng khi bấm Run ở tab Regression, không cần sửa code. Giá trị mặc định (hardcode) luôn còn nguyên, bấm "Dùng lại mặc định" để quay về bất cứ lúc nào. Không áp dụng cho TC-14/15/16 (hồ sơ khách hàng thật) hay TC-17/18/19 (tự tạo UserID mới mỗi lần Run).
```

- [ ] **Step 9: Run tests to verify they pass**

Run: `cd /Users/lap15188/Documents/ai-suport/apps/ce_workflow_agent && ../../.venv/bin/python -m unittest test_user_query_test_data_override_route -v`
Expected: all tests PASS

- [ ] **Step 10: Manual verification**

```bash
cd /Users/lap15188/Documents/ai-suport
lsof -ti:8800 | xargs -r kill 2>/dev/null; sleep 1
nohup .venv/bin/uvicorn app:app --host 0.0.0.0 --port 8800 --app-dir apps/ce_workflow_agent > /tmp/uvicorn.log 2>&1 &
disown
sleep 3
```

Log in, open `/features/user-query?tab=datatest`, confirm the new "🔧 Giá trị đang dùng cho từng testcase" list renders with all 14 TCs' fields, "Sửa" toggles to an input + Lưu/Hủy, saving an override shows the new value + "(đã đổi)" badge + a "Dùng lại mặc định" button, and resetting removes the badge and restores the original default text. Confirm the stale "TC-17/18/19 đang tự động dùng UserID..." block is gone.

- [ ] **Step 11: Run full repo checks**

```bash
cd /Users/lap15188/Documents/ai-suport
.venv/bin/python -m unittest discover -s apps/ce_workflow_agent -p 'test_*.py'
.venv/bin/python -m compileall -q apps/ce_workflow_agent packages/ce_clients
git diff --check
```

- [ ] **Step 12: Commit**

```bash
git add apps/ce_workflow_agent/app.py apps/ce_workflow_agent/templates/feature_detail.html \
        apps/ce_workflow_agent/static/style.css apps/ce_workflow_agent/docs/features/user_query.md \
        apps/ce_workflow_agent/test_user_query_test_data_override_route.py
git commit -m "Add Data Test tab editable-override UI for user-query"
```

---

### Task 4: Keep the Regression tab's test_data display honest

**Files:**
- Modify: `apps/ce_workflow_agent/app.py` (add `"key"` fields / missing rows to 14 TCs' `test_data` in `REGRESSION_CASES["user-query"]`; add splice step in `_grouped_regression_cases()`)
- Modify: `apps/ce_workflow_agent/test_user_query_test_data_override_route.py` (append splice tests)

**Interfaces:**
- Consumes: `USER_QUERY_TC_OVERRIDE_FIELDS` (Task 2), `tdovsvc.list_overrides` (Task 1).
- Produces: nothing new consumed by later tasks (this is the last task).

- [ ] **Step 1: Write the failing tests**

Append to `apps/ce_workflow_agent/test_user_query_test_data_override_route.py`:

```python
class RegressionTabTestDataReflectsOverrideTest(unittest.TestCase):
    def test_tc02_test_data_shows_overridden_search_value(self):
        with patch.object(
            webapp.tdovsvc, "list_overrides",
            return_value={("TC-02", "search_value"): "099999999999"},
        ):
            cases = webapp._grouped_regression_cases("user-query")
        tc02 = next(tc for tc in cases if tc["id"] == "TC-02")
        search_value_entry = next(e for e in tc02["test_data"] if e.get("key") == "search_value")
        self.assertEqual(search_value_entry["value"], "099999999999")

    def test_tc02_test_data_shows_default_when_no_override(self):
        with patch.object(webapp.tdovsvc, "list_overrides", return_value={}):
            cases = webapp._grouped_regression_cases("user-query")
        tc02 = next(tc for tc in cases if tc["id"] == "TC-02")
        search_value_entry = next(e for e in tc02["test_data"] if e.get("key") == "search_value")
        self.assertEqual(search_value_entry["value"], "040300018544")

    def test_original_regression_cases_test_data_never_mutated(self):
        def tc02_search_value_entry():
            tc02_source = next(
                tc for tc in webapp.REGRESSION_CASES["user-query"] if tc["id"] == "TC-02"
            )
            return next(e for e in tc02_source["test_data"] if e.get("key") == "search_value")

        original_value = tc02_search_value_entry()["value"]
        with patch.object(
            webapp.tdovsvc, "list_overrides",
            return_value={("TC-02", "search_value"): "099999999999"},
        ):
            webapp._grouped_regression_cases("user-query")
        still_original_value = tc02_search_value_entry()["value"]
        self.assertEqual(still_original_value, original_value)
        self.assertNotEqual(still_original_value, "099999999999")

    def test_tc03_test_data_uses_search_value_key_not_user_id(self):
        with patch.object(webapp.tdovsvc, "list_overrides", return_value={}):
            cases = webapp._grouped_regression_cases("user-query")
        tc03 = next(tc for tc in cases if tc["id"] == "TC-03")
        keys = {e.get("key") for e in tc03["test_data"] if e.get("key")}
        self.assertEqual(keys, {"search_value"})
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `cd /Users/lap15188/Documents/ai-suport/apps/ce_workflow_agent && ../../.venv/bin/python -m unittest test_user_query_test_data_override_route -v`
Expected: FAIL — `TC-02`'s `test_data` entries have no `"key"` yet, so `next(...)` raises `StopIteration`.

- [ ] **Step 3: Add `"key"` (and missing rows) to the 14 TCs' `test_data` in `REGRESSION_CASES["user-query"]`**

Read the current exact text of each block first with `grep -n '"id": "TC-XX"' apps/ce_workflow_agent/app.py` inside the `user-query` section (starts around line 2994, ends around line 3856 at TC-20 — confirm with `grep -n '"id": "TC-01"'` etc. since line numbers shift as earlier tasks edit the file) — then apply these edits. Each edit below shows the exact current `test_data` block as `before`, and the new block as `after`.

**TC-01** — before:
```python
            "test_data": [
                {"label": "Zalopay_id (Userid)", "value": "250505000000976"},
                {"label": "Loại thông tin", "value": "ZALOPAY_ID (USER_QUERY_TEST_INFO_TYPE, 1 trong 5 option: Số điện thoại/ZALOPAY_ID/ZALO_ID/Số giấy tờ/Số điện thoại Zalo)"},
            ],
```
after:
```python
            "test_data": [
                {"label": "Zalopay_id (Userid)", "value": "250505000000976", "key": "user_id"},
                {"label": "Loại thông tin", "value": "ZALOPAY_ID (USER_QUERY_TEST_INFO_TYPE, 1 trong 5 option: Số điện thoại/ZALOPAY_ID/ZALO_ID/Số giấy tờ/Số điện thoại Zalo)"},
            ],
```

**TC-02** — before:
```python
            "test_data": [
                {"label": "Số giấy tờ", "value": "040300018544 (lấy từ field \"Thông tin định danh\" của TC-01)"},
                {"label": "Loại thông tin", "value": "Số giấy tờ (khác ZALOPAY_ID ở TC-01)"},
            ],
```
after:
```python
            "test_data": [
                {"label": "UserId", "value": "250505000000976", "key": "user_id"},
                {"label": "Số giấy tờ", "value": "040300018544 (lấy từ field \"Thông tin định danh\" của TC-01)", "key": "search_value"},
                {"label": "Loại thông tin", "value": "Số giấy tờ (khác ZALOPAY_ID ở TC-01)"},
            ],
```

**TC-03** — before:
```python
            "test_data": [
                {"label": "UserId", "value": "999999999999999 (giá trị giả, không tồn tại thật)"},
            ],
```
after:
```python
            "test_data": [
                {"label": "UserId", "value": "999999999999999 (giá trị giả, không tồn tại thật)", "key": "search_value"},
            ],
```

**TC-04** — before:
```python
            "test_data": [
                {"label": "Số điện thoại", "value": "84388838362 (lấy từ field \"Số điện thoại\" của TC-01)"},
                {"label": "Loại thông tin", "value": "Số điện thoại (khác ZALOPAY_ID ở TC-01)"},
            ],
```
after:
```python
            "test_data": [
                {"label": "UserId", "value": "250505000000976", "key": "user_id"},
                {"label": "Số điện thoại", "value": "84388838362 (lấy từ field \"Số điện thoại\" của TC-01)", "key": "search_value"},
                {"label": "Loại thông tin", "value": "Số điện thoại (khác ZALOPAY_ID ở TC-01)"},
            ],
```

**TC-05** — before:
```python
            "test_data": [
                {"label": "Số điện thoại Zalo", "value": "84388838362 (test user này dùng cùng "
                                                            "số điện thoại cho cả Zalopay lẫn Zalo)"},
                {"label": "Loại thông tin", "value": "Số điện thoại Zalo (khác ZALOPAY_ID ở TC-01)"},
            ],
```
after:
```python
            "test_data": [
                {"label": "UserId", "value": "250505000000976", "key": "user_id"},
                {"label": "Số điện thoại Zalo", "value": "84388838362 (test user này dùng cùng "
                                                            "số điện thoại cho cả Zalopay lẫn Zalo)",
                 "key": "search_value"},
                {"label": "Loại thông tin", "value": "Số điện thoại Zalo (khác ZALOPAY_ID ở TC-01)"},
            ],
```

**TC-06** — before:
```python
            "test_data": [
                {"label": "Zalo ID", "value": "5646320553329780240 (Zalo ID thật của 250505000000976)"},
                {"label": "Loại thông tin", "value": "ZALO_ID (khác ZALOPAY_ID ở TC-01)"},
            ],
```
after:
```python
            "test_data": [
                {"label": "UserId", "value": "250505000000976", "key": "user_id"},
                {"label": "Zalo ID", "value": "5646320553329780240 (Zalo ID thật của 250505000000976)", "key": "search_value"},
                {"label": "Loại thông tin", "value": "ZALO_ID (khác ZALOPAY_ID ở TC-01)"},
            ],
```

**TC-07** — before:
```python
            "test_data": [
                {"label": "UserId", "value": "250505000000976"},
                {"label": "Lý do khóa", "value": "Khóa theo yêu cầu chủ ví Zalopay (Lí do khác gian lận)"},
            ],
```
after:
```python
            "test_data": [
                {"label": "UserId", "value": "250505000000976", "key": "user_id"},
                {"label": "Lý do khóa", "value": "Khóa theo yêu cầu chủ ví Zalopay (Lí do khác gian lận)", "key": "lock_reason"},
            ],
```

**TC-08** — before:
```python
            "test_data": [
                {"label": "UserId", "value": "250505000000976"},
                {"label": "Mô tả (nội dung ghi chú)", "value": "test"},
            ],
```
after:
```python
            "test_data": [
                {"label": "UserId", "value": "250505000000976", "key": "user_id"},
                {"label": "Mô tả (nội dung ghi chú)", "value": "test", "key": "fraud_comment"},
            ],
```

**TC-09** — before:
```python
            "test_data": [
                {"label": "UserId", "value": "250505000000976"},
                {"label": "Loại dịch vụ", "value": "MMF"},
            ],
```
after:
```python
            "test_data": [
                {"label": "UserId", "value": "250505000000976", "key": "user_id"},
                {"label": "Loại dịch vụ", "value": "MMF"},
                {"label": "Lý do khóa/mở MMF",
                 "value": "Test tự động - CE Agent regression TC-09 (kiểm tra khóa/mở khóa MMF)",
                 "key": "toggle_reason"},
            ],
```

**TC-10** — before:
```python
            "test_data": [
                {"label": "UserId", "value": "250505000000976"},
            ],
```
after (this exact 1-entry list appears ONLY in TC-10 — confirm via the surrounding `"summary"` line ("Bấm Device ID trong 'Hoạt động'...") before editing, since a bare `{"label": "UserId", "value": "250505000000976"}` line is not unique across the file):
```python
            "test_data": [
                {"label": "UserId", "value": "250505000000976", "key": "user_id"},
            ],
```

**TC-11** — before:
```python
            "test_data": [
                {"label": "Yêu cầu", "value": "Mở khóa tài khoản"},
                {"label": "Thông tin (UserId)", "value": "250505000000976"},
                {"label": "Trạng thái", "value": "DONE"},
            ],
```
after:
```python
            "test_data": [
                {"label": "Yêu cầu", "value": "Mở khóa tài khoản"},
                {"label": "Thông tin (UserId)", "value": "250505000000976", "key": "user_id"},
                {"label": "Trạng thái", "value": "DONE"},
            ],
```

**TC-12** — before:
```python
            "test_data": [
                {"label": "File upload", "value": "~/Downloads/auto_request_lock_unlookZLP.xlsx"},
            ],
```
after:
```python
            "test_data": [
                {"label": "File upload", "value": "~/Downloads/auto_request_lock_unlookZLP.xlsx", "key": "file_path"},
            ],
```

**TC-13** — before:
```python
            "test_data": [
                {"label": "File upload", "value": "~/Downloads/autotest_create-bulk-toggle-accountMMF.xlsx"},
            ],
```
after:
```python
            "test_data": [
                {"label": "File upload", "value": "~/Downloads/autotest_create-bulk-toggle-accountMMF.xlsx", "key": "file_path"},
            ],
```

**TC-20** — before:
```python
            "test_data": [
                {"label": "Zalopay_id (Userid)", "value": "250505000000976"},
            ],
```
after:
```python
            "test_data": [
                {"label": "Zalopay_id (Userid)", "value": "250505000000976", "key": "user_id"},
            ],
```

- [ ] **Step 4: Add the splice step to `_grouped_regression_cases()`**

Find `_grouped_regression_cases()` in `app.py` — its current body:

```python
def _grouped_regression_cases(slug: str) -> list:
    cases = REGRESSION_CASES.get(slug, [])
    if slug == "user-query":
        tc_groups, group_order, group_keys = USER_QUERY_TC_GROUPS, USER_QUERY_GROUP_ORDER, USER_QUERY_GROUP_KEYS
    elif slug == "outapp-ticket":
        tc_groups = {tc_id: cfg["request_type_label"] for tc_id, cfg in OUTAPP_TC_CONFIG.items()}
        group_order, group_keys = OUTAPP_TICKET_GROUP_ORDER, OUTAPP_TICKET_GROUP_KEYS
    else:
        return [{**tc, "staleness": _regression_case_staleness(tc)} for tc in cases]

    def _sort_key(indexed_tc):
        original_index, tc = indexed_tc
        group = tc_groups.get(tc["id"])
        group_rank = group_order.index(group) if group in group_order else len(group_order)
        return (group_rank, original_index)

    ordered = sorted(enumerate(cases), key=_sort_key)
    result = []
    for _, tc in ordered:
        group = tc_groups.get(tc["id"])
        result.append({
            **tc, "group": group, "group_key": group_keys.get(group),
            "staleness": _regression_case_staleness(tc),
        })
    return result
```

Replace it with (adds one helper above the function, and one splice call inside the loop — only for `slug == "user-query"`, since `USER_QUERY_TC_OVERRIDE_FIELDS` only has entries for that feature):

```python
def _with_current_test_data(tc: dict, overrides: dict) -> dict:
    """Returns a NEW tc dict whose test_data entries reflect the current override-or-default
    value for every field the Data Test tab can edit — never mutates the original REGRESSION_CASES
    entry, since that's shared, module-level state read by every request."""
    fields = USER_QUERY_TC_OVERRIDE_FIELDS.get(tc["id"])
    if not fields:
        return tc
    default_by_key = {f["key"]: f["default"] for f in fields}
    new_test_data = []
    for entry in tc["test_data"]:
        entry = dict(entry)
        key = entry.get("key")
        if key and key in default_by_key:
            entry["value"] = overrides.get((tc["id"], key), default_by_key[key]())
        new_test_data.append(entry)
    return {**tc, "test_data": new_test_data}


def _grouped_regression_cases(slug: str) -> list:
    cases = REGRESSION_CASES.get(slug, [])
    if slug == "user-query":
        tc_groups, group_order, group_keys = USER_QUERY_TC_GROUPS, USER_QUERY_GROUP_ORDER, USER_QUERY_GROUP_KEYS
    elif slug == "outapp-ticket":
        tc_groups = {tc_id: cfg["request_type_label"] for tc_id, cfg in OUTAPP_TC_CONFIG.items()}
        group_order, group_keys = OUTAPP_TICKET_GROUP_ORDER, OUTAPP_TICKET_GROUP_KEYS
    else:
        return [{**tc, "staleness": _regression_case_staleness(tc)} for tc in cases]

    def _sort_key(indexed_tc):
        original_index, tc = indexed_tc
        group = tc_groups.get(tc["id"])
        group_rank = group_order.index(group) if group in group_order else len(group_order)
        return (group_rank, original_index)

    overrides = tdovsvc.list_overrides(slug) if slug == "user-query" else {}
    ordered = sorted(enumerate(cases), key=_sort_key)
    result = []
    for _, tc in ordered:
        if slug == "user-query":
            tc = _with_current_test_data(tc, overrides)
        group = tc_groups.get(tc["id"])
        result.append({
            **tc, "group": group, "group_key": group_keys.get(group),
            "staleness": _regression_case_staleness(tc),
        })
    return result
```

- [ ] **Step 5: Run tests to verify they pass**

Run: `cd /Users/lap15188/Documents/ai-suport/apps/ce_workflow_agent && ../../.venv/bin/python -m unittest test_user_query_test_data_override_route -v`
Expected: all tests PASS

- [ ] **Step 6: Manual verification**

With the server running (restart it per Task 3 Step 10's commands if it was stopped), open `/features/user-query?tab=datatest`, save an override for TC-02's "Số giấy tờ" field, then switch to `?tab=regression`, expand TC-02, and confirm its "Số giấy tờ" Test Data row shows the new overridden value (not the original `040300018544 (lấy từ field...)` text). Reset it back on the Data Test tab and confirm the Regression tab's display reverts too on next page load.

- [ ] **Step 7: Run full repo checks**

```bash
cd /Users/lap15188/Documents/ai-suport
.venv/bin/python -m unittest discover -s apps/ce_workflow_agent -p 'test_*.py'
.venv/bin/python -m compileall -q apps/ce_workflow_agent packages/ce_clients
git diff --check
```

- [ ] **Step 8: Commit**

```bash
git add apps/ce_workflow_agent/app.py apps/ce_workflow_agent/test_user_query_test_data_override_route.py
git commit -m "Splice current test-data override values into Regression tab display"
```
