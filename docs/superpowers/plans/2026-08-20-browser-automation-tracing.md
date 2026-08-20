# Browser Automation Trace-on-Failure Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add Playwright chunked-trace capture to all 6 CS Tool browser automation modules in `apps/ce_workflow_agent/`, saved to disk only when the wrapped action fails, so hangs/timeouts get an action-by-action timeline instead of just a static screenshot.

**Architecture:** One new stdlib-only helper module (`browser_trace.py`) exposes `start_chunk`/`discard_chunk`/`save_chunk_on_failure` plus an `traced_action` async context manager built on them. Each of the 6 modules calls `context.tracing.start(...)` once when its `BrowserContext` is created, then wraps its existing `try: return await asyncio.wait_for(_do_X(), timeout=...)` line in `async with browser_trace.traced_action(...)`, which saves a chunk to a fixed filename on failure and discards it on success. `browser_outapp.py`/`browser_userquery.py` share one `BrowserContext` via `browser_shared_session.py`, which is exactly why chunked tracing (not `start()`/`stop()` per action) is required — see the spec.

**Tech Stack:** Python stdlib, Playwright (`playwright.async_api`, already pinned `>=1.40`, installed `1.61.0` — confirmed to support `tracing.start_chunk`/`stop_chunk`), `unittest.IsolatedAsyncioTestCase` for the one genuinely unit-testable piece.

**Spec:** `docs/superpowers/specs/2026-08-20-browser-automation-tracing-design.md` (English, authoritative) / `.vi.md` (Vietnamese).

## Global Constraints

- Trace is saved **only when the wrapped action raises** (timeout or any other exception) — never on success. No exceptions to this.
- One **fixed, overwritten filename per module** (or per action, for `browser_outapp.py`'s 3 distinct steps) — no timestamped history, no retention/cleanup logic.
- `browser_trace.py` is its own module, independent of `browser_shared_session.py` — the 3 standalone-session modules must not be made to depend on the shared-session refactor to get tracing.
- Tracing failures must never raise past the helper or mask/replace the real action's exception — always swallow internally (matches the existing screenshot-dump `except Exception: pass` pattern already in every module).
- No change to `browser_shared_session.py`'s migration status, no locator canary, no staleness badge — out of scope, separate sub-projects.
- No live CS Tool access from the assistant — every task that touches a `browser_*.py` module ends with a manual live-verification step the operator must run in the visible Chromium window, per this repo's existing testing convention (CLAUDE.md: "Browser automation against the real CS Tool is not covered by unit tests").

---

### Task 1: `browser_trace.py` helper + unit tests

**Files:**
- Create: `apps/ce_workflow_agent/browser_trace.py`
- Create: `apps/ce_workflow_agent/test_browser_trace.py`

**Interfaces:**
- Produces (used by every later task):
  - `async def start_chunk(context, name)`
  - `async def discard_chunk(context)`
  - `async def save_chunk_on_failure(context, path)`
  - `@contextlib.asynccontextmanager async def traced_action(context, name, debug_path)` — usage: `async with browser_trace.traced_action(context, name="...", debug_path=Path(...)): ...`

- [ ] **Step 1: Write the failing test**

Create `apps/ce_workflow_agent/test_browser_trace.py`:

```python
import unittest

import browser_trace


class _FakeTracing:
    def __init__(self, fail_on_stop_chunk=False):
        self.chunks_started = []
        self.chunks_stopped = []
        self._fail_on_stop_chunk = fail_on_stop_chunk

    async def start_chunk(self, name):
        self.chunks_started.append(name)

    async def stop_chunk(self, path=None):
        if self._fail_on_stop_chunk:
            raise RuntimeError("boom")
        self.chunks_stopped.append(path)


class _FakeContext:
    def __init__(self, fail_on_stop_chunk=False):
        self.tracing = _FakeTracing(fail_on_stop_chunk=fail_on_stop_chunk)


class BrowserTraceTest(unittest.IsolatedAsyncioTestCase):
    async def test_start_chunk_calls_tracing_start_chunk_with_name(self):
        context = _FakeContext()
        await browser_trace.start_chunk(context, name="feature-action")
        self.assertEqual(context.tracing.chunks_started, ["feature-action"])

    async def test_discard_chunk_stops_with_no_path(self):
        context = _FakeContext()
        await browser_trace.discard_chunk(context)
        self.assertEqual(context.tracing.chunks_stopped, [None])

    async def test_discard_chunk_swallows_tracing_errors(self):
        context = _FakeContext(fail_on_stop_chunk=True)
        await browser_trace.discard_chunk(context)  # must not raise

    async def test_save_chunk_on_failure_stops_with_path(self):
        context = _FakeContext()
        await browser_trace.save_chunk_on_failure(context, "/tmp/x_trace.zip")
        self.assertEqual(context.tracing.chunks_stopped, ["/tmp/x_trace.zip"])

    async def test_save_chunk_on_failure_swallows_tracing_errors(self):
        context = _FakeContext(fail_on_stop_chunk=True)
        await browser_trace.save_chunk_on_failure(context, "/tmp/x_trace.zip")  # must not raise

    async def test_traced_action_discards_on_success(self):
        context = _FakeContext()
        async with browser_trace.traced_action(context, name="f-a", debug_path="/tmp/x_trace.zip"):
            pass
        self.assertEqual(context.tracing.chunks_started, ["f-a"])
        self.assertEqual(context.tracing.chunks_stopped, [None])

    async def test_traced_action_saves_and_reraises_on_failure(self):
        context = _FakeContext()
        with self.assertRaises(ValueError):
            async with browser_trace.traced_action(context, name="f-a", debug_path="/tmp/x_trace.zip"):
                raise ValueError("action failed")
        self.assertEqual(context.tracing.chunks_stopped, ["/tmp/x_trace.zip"])


if __name__ == "__main__":
    unittest.main()
```

- [ ] **Step 2: Run test to verify it fails**

Run: `.venv/bin/python -m unittest apps.ce_workflow_agent.test_browser_trace -v` from the repo root (or `cd apps/ce_workflow_agent && ../../.venv/bin/python -m unittest test_browser_trace -v`)

Expected: FAIL / ModuleNotFoundError — `browser_trace` doesn't exist yet.

- [ ] **Step 3: Write the implementation**

Create `apps/ce_workflow_agent/browser_trace.py`:

```python
"""Playwright chunked-trace helper dùng chung cho mọi module browser_*.py. Lưu 1 đoạn trace
(`tracing.start_chunk`/`stop_chunk`) CHỈ khi action thất bại — khớp chính sách debug dump
_debug_*.png/html hiện có (không tốn disk cho các lần chạy pass). Dùng chunk thay vì
tracing.start()/stop() toàn context vì browser_outapp.py/browser_userquery.py dùng CHUNG 1
BrowserContext qua browser_shared_session.py — 2 module không thể mỗi bên tự start()/stop()
toàn context mà không đè lên nhau. Xem spec:
docs/superpowers/specs/2026-08-20-browser-automation-tracing-design.md.

`context.tracing.start(...)` (khởi động tracing tổng, chỉ gọi 1 lần khi tạo context) là trách
nhiệm của từng module/browser_shared_session.py, KHÔNG nằm trong helper này.
"""

import contextlib


async def start_chunk(context, name):
    await context.tracing.start_chunk(name=name)


async def discard_chunk(context):
    """Kết thúc chunk hiện tại, KHÔNG ghi file (dùng khi action thành công)."""
    try:
        await context.tracing.stop_chunk()
    except Exception:
        pass


async def save_chunk_on_failure(context, path):
    """Kết thúc chunk hiện tại, ghi ra `path` (dùng khi action raise). Không bao giờ raise —
    tracing chỉ là công cụ chẩn đoán phụ trợ, lỗi ở đây không được che lấp lỗi thật của action."""
    try:
        await context.tracing.stop_chunk(path=str(path))
    except Exception:
        pass


@contextlib.asynccontextmanager
async def traced_action(context, name, debug_path):
    """Bọc 1 action bằng 1 chunk trace riêng trên `context`: lưu ra `debug_path` nếu action bên
    trong `async with` raise, discard (không ghi file) nếu thành công. Luôn re-raise exception
    gốc — không nuốt lỗi của action, chỉ thêm side effect lưu trace trước khi lỗi tiếp tục lan
    lên except block của caller (nơi vẫn chụp screenshot/HTML như cũ)."""
    await start_chunk(context, name)
    try:
        yield
    except BaseException:
        await save_chunk_on_failure(context, debug_path)
        raise
    else:
        await discard_chunk(context)
```

- [ ] **Step 4: Run test to verify it passes**

Run: `cd apps/ce_workflow_agent && ../../.venv/bin/python -m unittest test_browser_trace -v`
Expected: all 7 tests PASS.

- [ ] **Step 5: Compile-check and commit**

```bash
.venv/bin/python -m compileall -q apps/ce_workflow_agent
git add apps/ce_workflow_agent/browser_trace.py apps/ce_workflow_agent/test_browser_trace.py
git commit -m "Add browser_trace.py chunked-tracing helper with unit tests"
```

---

### Task 2: Enable context-level tracing in all 5 session classes

**Files:**
- Modify: `apps/ce_workflow_agent/browser_tpe.py` (`_Session.ensure_ready`)
- Modify: `apps/ce_workflow_agent/browser_freeze.py` (`_Session.ensure_ready`)
- Modify: `apps/ce_workflow_agent/browser_recovery.py` (`_Session.ensure_ready`)
- Modify: `apps/ce_workflow_agent/browser_shared_session.py` (`_SharedBrowser._ensure_ready`)

**Interfaces:**
- Consumes: nothing new (plain `context.tracing.start(...)`, no `browser_trace.py` import needed here).
- Produces: every `BrowserContext` created by these 4 session-holders now has tracing active, a precondition for Tasks 3–7's `start_chunk`/`stop_chunk` calls to work (chunked tracing requires `tracing.start()` to have been called first).

- [ ] **Step 1: `browser_tpe.py`**

In `apps/ce_workflow_agent/browser_tpe.py`, inside `_Session.ensure_ready`, find:

```python
        self.playwright = await async_playwright().start()
        self.browser = await self.playwright.chromium.launch(
            headless=False, args=["--start-maximized"]
        )
        storage_state = str(STATE_PATH) if STATE_PATH.exists() else None
        self.context = await self.browser.new_context(storage_state=storage_state, no_viewport=True)
        self.page = await self.context.new_page()
```

Replace with:

```python
        self.playwright = await async_playwright().start()
        self.browser = await self.playwright.chromium.launch(
            headless=False, args=["--start-maximized"]
        )
        storage_state = str(STATE_PATH) if STATE_PATH.exists() else None
        self.context = await self.browser.new_context(storage_state=storage_state, no_viewport=True)
        await self.context.tracing.start(screenshots=True, snapshots=True, sources=True)
        self.page = await self.context.new_page()
```

- [ ] **Step 2: `browser_freeze.py`**

Same exact before/after block as Step 1 (byte-identical in this file), inside `_Session.ensure_ready`.

- [ ] **Step 3: `browser_recovery.py`**

Same exact before/after block as Step 1 (byte-identical in this file), inside `_Session.ensure_ready`.

- [ ] **Step 4: `browser_shared_session.py`**

In `apps/ce_workflow_agent/browser_shared_session.py`, inside `_SharedBrowser._ensure_ready`, find:

```python
            self.playwright = await async_playwright().start()
            self.browser = await self.playwright.chromium.launch(
                headless=False, args=["--start-maximized"]
            )
            storage_state = str(STATE_PATH) if STATE_PATH.exists() else None
            self.context = await self.browser.new_context(
                storage_state=storage_state, no_viewport=True, accept_downloads=True,
            )
            self.pages = {}
```

Replace with:

```python
            self.playwright = await async_playwright().start()
            self.browser = await self.playwright.chromium.launch(
                headless=False, args=["--start-maximized"]
            )
            storage_state = str(STATE_PATH) if STATE_PATH.exists() else None
            self.context = await self.browser.new_context(
                storage_state=storage_state, no_viewport=True, accept_downloads=True,
            )
            await self.context.tracing.start(screenshots=True, snapshots=True, sources=True)
            self.pages = {}
```

- [ ] **Step 5: Compile-check and commit**

```bash
.venv/bin/python -m compileall -q apps/ce_workflow_agent
git diff --check
git add apps/ce_workflow_agent/browser_tpe.py apps/ce_workflow_agent/browser_freeze.py \
        apps/ce_workflow_agent/browser_recovery.py apps/ce_workflow_agent/browser_shared_session.py
git commit -m "Start Playwright tracing on every browser automation context"
```

- [ ] **Step 6: Manual verification (required — no live browser access for the assistant)**

Run the web app (`./.venv/bin/uvicorn app:app --host 0.0.0.0 --port 8800 --app-dir apps/ce_workflow_agent`), trigger any one existing regression "Run" button (e.g. TPE lookup), and confirm in the server log there is no new exception/traceback caused by `tracing.start()` (e.g. "Tracing has already been started" — would indicate a stale context being reused across a reconnect; if seen, report back with the traceback before continuing to Task 3).

---

### Task 3: Wire tracing into `browser_tpe.py::search_transactions`

**Files:**
- Modify: `apps/ce_workflow_agent/browser_tpe.py`

**Interfaces:**
- Consumes: `browser_trace.traced_action(context, name, debug_path)` from Task 1; `_session.context` (existing instance attribute).

- [ ] **Step 1: Add the import**

Find:

```python
from playwright.async_api import async_playwright
```

Replace with:

```python
from playwright.async_api import async_playwright

import browser_trace
```

- [ ] **Step 2: Wrap the action**

Find:

```python
    try:
        return await asyncio.wait_for(_do_search(), timeout=SEARCH_TIMEOUT_S)
    except asyncio.TimeoutError as e:
```

Replace with:

```python
    try:
        async with browser_trace.traced_action(
            _session.context, name="tpe-search_transactions",
            debug_path=Path(__file__).resolve().parent / "_debug_tpe_trace.zip",
        ):
            return await asyncio.wait_for(_do_search(), timeout=SEARCH_TIMEOUT_S)
    except asyncio.TimeoutError as e:
```

- [ ] **Step 3: Compile-check and commit**

```bash
.venv/bin/python -m compileall -q apps/ce_workflow_agent
git add apps/ce_workflow_agent/browser_tpe.py
git commit -m "Capture Playwright trace on TPE lookup failure"
```

- [ ] **Step 4: Manual verification**

In the visible Chromium window, trigger a real failure for this action (e.g. search for a `user_id` guaranteed to have zero transactions, which already raises `BrowserTpeError` per the existing "no rows found" branch) and confirm `apps/ce_workflow_agent/_debug_tpe_trace.zip` is created. Open it with `playwright show-trace apps/ce_workflow_agent/_debug_tpe_trace.zip` and confirm it shows the actual steps taken. Then run one successful search and confirm the trace file is **not** rewritten (check its mtime doesn't change, or delete it first and confirm it stays absent after a pass).

---

### Task 4: Wire tracing into `browser_freeze.py::create_ticket`

**Files:**
- Modify: `apps/ce_workflow_agent/browser_freeze.py`

**Interfaces:**
- Consumes: same as Task 3.

- [ ] **Step 1: Add the import**

Find:

```python
from playwright.async_api import async_playwright
```

Replace with:

```python
from playwright.async_api import async_playwright

import browser_trace
```

- [ ] **Step 2: Wrap the action**

Find:

```python
    try:
        return await asyncio.wait_for(_do_create(), timeout=CREATE_TICKET_TIMEOUT_S)
    except asyncio.TimeoutError as e:
```

Replace with:

```python
    try:
        async with browser_trace.traced_action(
            _session.context, name="freeze-create_ticket",
            debug_path=Path(__file__).resolve().parent / "_debug_freeze_trace.zip",
        ):
            return await asyncio.wait_for(_do_create(), timeout=CREATE_TICKET_TIMEOUT_S)
    except asyncio.TimeoutError as e:
```

- [ ] **Step 3: Compile-check and commit**

```bash
.venv/bin/python -m compileall -q apps/ce_workflow_agent
git add apps/ce_workflow_agent/browser_freeze.py
git commit -m "Capture Playwright trace on Freeze Balance ticket-creation failure"
```

- [ ] **Step 4: Manual verification**

Same shape as Task 3 Step 4: force one real failure (e.g. temporarily point `FREEZE_BALANCE_TEST_AMOUNT`/`FREEZE_BALANCE_TEST_OPTION_INDEX` at an invalid value if that reliably fails validation, or ask the operator to just interrupt/cancel mid-flow) and confirm `_debug_freeze_trace.zip` is written and opens correctly; confirm one successful create leaves no trace file.

---

### Task 5: Wire tracing into `browser_recovery.py::create_request`

**Files:**
- Modify: `apps/ce_workflow_agent/browser_recovery.py`

**Interfaces:**
- Consumes: same as Task 3.

- [ ] **Step 1: Add the import**

Find:

```python
from playwright.async_api import async_playwright
```

Replace with:

```python
from playwright.async_api import async_playwright

import browser_trace
```

- [ ] **Step 2: Wrap the action**

Find:

```python
    try:
        return await asyncio.wait_for(_do_create(), timeout=CREATE_REQUEST_TIMEOUT_S)
    except asyncio.TimeoutError as e:
```

Replace with:

```python
    try:
        async with browser_trace.traced_action(
            _session.context, name="recovery-create_request",
            debug_path=Path(__file__).resolve().parent / "_debug_recovery_trace.zip",
        ):
            return await asyncio.wait_for(_do_create(), timeout=CREATE_REQUEST_TIMEOUT_S)
    except asyncio.TimeoutError as e:
```

- [ ] **Step 3: Compile-check and commit**

```bash
.venv/bin/python -m compileall -q apps/ce_workflow_agent
git add apps/ce_workflow_agent/browser_recovery.py
git commit -m "Capture Playwright trace on Money Recovery request-creation failure"
```

- [ ] **Step 4: Manual verification**

Same shape as Task 3 Step 4, against `create_request()`.

---

### Task 6: Wire tracing into `browser_outapp.py`'s 3 actions

**Files:**
- Modify: `apps/ce_workflow_agent/browser_outapp.py`

**Interfaces:**
- Consumes: `browser_trace.traced_action`; `_session.context` (existing `@property` forwarding to `browser_shared_session.shared_browser.context`).
- Note: each of the 3 actions gets its **own** trace filename (`_debug_outapp_create_trace.zip`, `_debug_outapp_submit_trace.zip`, `_debug_outapp_approve_trace.zip`) per the spec — unlike the other modules, this one flow has 3 operator-facing buttons and distinguishing which step failed matters.

- [ ] **Step 1: Add the import**

Find:

```python
import browser_shared_session as shared_session
```

Replace with:

```python
import browser_shared_session as shared_session
import browser_trace
```

- [ ] **Step 2: Wrap `create_ticket`**

Find:

```python
    try:
        return await asyncio.wait_for(_do_create(), timeout=ACTION_TIMEOUT_S)
    except asyncio.TimeoutError as e:
        debug_dir = Path(__file__).resolve().parent
        try:
            await page.screenshot(path=str(debug_dir / "_debug_outapp.png"), full_page=True)
            (debug_dir / "_debug_outapp.html").write_text(await page.content(), encoding="utf-8")
        except Exception:
            pass
        raise BrowserOutAppError(
            f"Timeout sau {ACTION_TIMEOUT_S}s khi tạo ticket — cửa sổ Chromium có thể đang bị "
            "che/mất focus khiến action bị treo. Kiểm tra cửa sổ trực tiếp."
        ) from e
    except BrowserOutAppError:
        raise
    except Exception as e:
        debug_dir = Path(__file__).resolve().parent
        try:
            await page.screenshot(path=str(debug_dir / "_debug_outapp.png"), full_page=True)
            (debug_dir / "_debug_outapp.html").write_text(await page.content(), encoding="utf-8")
        except Exception:
            pass
        raise BrowserOutAppError(f"Lỗi khi tạo ticket qua browser: {e}") from e
    finally:
        _session.schedule_idle_close()
```

(this is the block ending `create_ticket` — locate it by the surrounding `_do_create()` reference, there is exactly one in the file). Replace only the first line inside the `try:`:

```python
    try:
        async with browser_trace.traced_action(
            _session.context, name="outapp-create_ticket",
            debug_path=Path(__file__).resolve().parent / "_debug_outapp_create_trace.zip",
        ):
            return await asyncio.wait_for(_do_create(), timeout=ACTION_TIMEOUT_S)
    except asyncio.TimeoutError as e:
        debug_dir = Path(__file__).resolve().parent
        try:
            await page.screenshot(path=str(debug_dir / "_debug_outapp.png"), full_page=True)
            (debug_dir / "_debug_outapp.html").write_text(await page.content(), encoding="utf-8")
        except Exception:
            pass
        raise BrowserOutAppError(
            f"Timeout sau {ACTION_TIMEOUT_S}s khi tạo ticket — cửa sổ Chromium có thể đang bị "
            "che/mất focus khiến action bị treo. Kiểm tra cửa sổ trực tiếp."
        ) from e
    except BrowserOutAppError:
        raise
    except Exception as e:
        debug_dir = Path(__file__).resolve().parent
        try:
            await page.screenshot(path=str(debug_dir / "_debug_outapp.png"), full_page=True)
            (debug_dir / "_debug_outapp.html").write_text(await page.content(), encoding="utf-8")
        except Exception:
            pass
        raise BrowserOutAppError(f"Lỗi khi tạo ticket qua browser: {e}") from e
    finally:
        _session.schedule_idle_close()
```

- [ ] **Step 3: Wrap `submit_documents`**

Find (unique via the `_do_submit()` reference and its Vietnamese message "submit chứng từ"):

```python
    try:
        return await asyncio.wait_for(_do_submit(), timeout=ACTION_TIMEOUT_S)
    except asyncio.TimeoutError as e:
```

Replace with:

```python
    try:
        async with browser_trace.traced_action(
            _session.context, name="outapp-submit_documents",
            debug_path=Path(__file__).resolve().parent / "_debug_outapp_submit_trace.zip",
        ):
            return await asyncio.wait_for(_do_submit(), timeout=ACTION_TIMEOUT_S)
    except asyncio.TimeoutError as e:
```

- [ ] **Step 4: Wrap `approve_ticket`**

Find (unique via the `_do_approve()` reference):

```python
    try:
        return await asyncio.wait_for(_do_approve(), timeout=ACTION_TIMEOUT_S)
    except asyncio.TimeoutError as e:
```

Replace with:

```python
    try:
        async with browser_trace.traced_action(
            _session.context, name="outapp-approve_ticket",
            debug_path=Path(__file__).resolve().parent / "_debug_outapp_approve_trace.zip",
        ):
            return await asyncio.wait_for(_do_approve(), timeout=ACTION_TIMEOUT_S)
    except asyncio.TimeoutError as e:
```

- [ ] **Step 5: Compile-check and commit**

```bash
.venv/bin/python -m compileall -q apps/ce_workflow_agent
git add apps/ce_workflow_agent/browser_outapp.py
git commit -m "Capture Playwright trace on Out-App Ticket ①②③ step failures"
```

- [ ] **Step 6: Manual verification**

Run the full ①②③ flow once with a deliberate failure injected at each step in turn (e.g. step ① with an already-locked test user if that reliably errors, step ③ with an intentionally wrong `expected_request_type`) and confirm each produces its own distinct `_debug_outapp_<step>_trace.zip`. Then run one full successful ①②③ pass and confirm none of the 3 trace files gets created (or is left over from a previous failure — delete all 3 first if testing a clean run).

---

### Task 7: Wire tracing into `browser_userquery.py`'s 11 actions

**Files:**
- Modify: `apps/ce_workflow_agent/browser_userquery.py`

**Interfaces:**
- Consumes: `browser_trace.traced_action`; `_session.context` (existing `@property`).
- All 11 actions share **one** trace filename, `_debug_userquery_trace.zip` — matching the existing single shared `_debug_userquery.png`/`.html` convention already used by every one of these 11 functions today (confirmed: none of them use a per-function debug filename currently).

- [ ] **Step 1: Add the import**

Find:

```python
import browser_shared_session as shared_session
```

Replace with:

```python
import browser_shared_session as shared_session
import browser_trace
```

- [ ] **Step 2: Wrap `search_profile`**

Find:

```python
    try:
        return await asyncio.wait_for(_do_search(), timeout=SEARCH_TIMEOUT_S)
    except asyncio.TimeoutError as e:
        debug_dir = Path(__file__).resolve().parent
        try:
            await page.screenshot(path=str(debug_dir / "_debug_userquery.png"), full_page=True)
            (debug_dir / "_debug_userquery.html").write_text(await page.content(), encoding="utf-8")
        except Exception:
            pass
        raise BrowserUserQueryError(
            f"Timeout sau {SEARCH_TIMEOUT_S}s khi tra cứu profile — cửa sổ Chromium có thể đang "
            "bị che/mất focus khiến action bị treo. Kiểm tra cửa sổ trực tiếp."
        ) from e
```

Replace the first 2 lines with:

```python
    try:
        async with browser_trace.traced_action(
            _session.context, name="userquery-search_profile",
            debug_path=Path(__file__).resolve().parent / "_debug_userquery_trace.zip",
        ):
            return await asyncio.wait_for(_do_search(), timeout=SEARCH_TIMEOUT_S)
    except asyncio.TimeoutError as e:
        debug_dir = Path(__file__).resolve().parent
        try:
            await page.screenshot(path=str(debug_dir / "_debug_userquery.png"), full_page=True)
            (debug_dir / "_debug_userquery.html").write_text(await page.content(), encoding="utf-8")
        except Exception:
            pass
        raise BrowserUserQueryError(
            f"Timeout sau {SEARCH_TIMEOUT_S}s khi tra cứu profile — cửa sổ Chromium có thể đang "
            "bị che/mất focus khiến action bị treo. Kiểm tra cửa sổ trực tiếp."
        ) from e
```

(from here on, every remaining step in this task follows the **exact same shape**: find `    try:\n        return await asyncio.wait_for(<inner_call>, timeout=SEARCH_TIMEOUT_S)\n    except asyncio.TimeoutError as e:` — disambiguated by the unique Vietnamese timeout message that follows it on the next 2 lines, quoted below for each — and insert the `async with browser_trace.traced_action(...)` wrap with the chunk name shown, same `debug_path` as Step 2 every time.)

- [ ] **Step 3: Wrap `create_account_request`**

Anchor (unique message): `f"Timeout sau {SEARCH_TIMEOUT_S}s khi tạo yêu cầu '{request_type}' — cửa sổ Chromium "`

Find:

```python
    try:
        return await asyncio.wait_for(_do_create(), timeout=SEARCH_TIMEOUT_S)
    except asyncio.TimeoutError as e:
        debug_dir = Path(__file__).resolve().parent
        try:
            await page.screenshot(path=str(debug_dir / "_debug_userquery.png"), full_page=True)
            (debug_dir / "_debug_userquery.html").write_text(await page.content(), encoding="utf-8")
        except Exception:
            pass
        raise BrowserUserQueryError(
            f"Timeout sau {SEARCH_TIMEOUT_S}s khi tạo yêu cầu '{request_type}' — cửa sổ Chromium "
            "có thể đang bị che/mất focus khiến action bị treo. Kiểm tra cửa sổ trực tiếp."
        ) from e
```

Replace the first 2 lines with:

```python
    try:
        async with browser_trace.traced_action(
            _session.context, name="userquery-create_account_request",
            debug_path=Path(__file__).resolve().parent / "_debug_userquery_trace.zip",
        ):
            return await asyncio.wait_for(_do_create(), timeout=SEARCH_TIMEOUT_S)
    except asyncio.TimeoutError as e:
        debug_dir = Path(__file__).resolve().parent
        try:
            await page.screenshot(path=str(debug_dir / "_debug_userquery.png"), full_page=True)
            (debug_dir / "_debug_userquery.html").write_text(await page.content(), encoding="utf-8")
        except Exception:
            pass
        raise BrowserUserQueryError(
            f"Timeout sau {SEARCH_TIMEOUT_S}s khi tạo yêu cầu '{request_type}' — cửa sổ Chromium "
            "có thể đang bị che/mất focus khiến action bị treo. Kiểm tra cửa sổ trực tiếp."
        ) from e
```

- [ ] **Step 4: Wrap `set_fraud_status`**

Anchor: `f"Timeout sau {SEARCH_TIMEOUT_S}s khi đánh dấu/bỏ gian lận — cửa sổ Chromium có thể "`

Find `    try:\n        return await asyncio.wait_for(_do_set(), timeout=SEARCH_TIMEOUT_S)\n    except asyncio.TimeoutError as e:` (this exact `_do_set()` call is unique in the file). Insert before it, same as Step 2/3:

```python
    try:
        async with browser_trace.traced_action(
            _session.context, name="userquery-set_fraud_status",
            debug_path=Path(__file__).resolve().parent / "_debug_userquery_trace.zip",
        ):
            return await asyncio.wait_for(_do_set(), timeout=SEARCH_TIMEOUT_S)
    except asyncio.TimeoutError as e:
```

(then leave everything below `except asyncio.TimeoutError as e:` untouched — same for every remaining step in this task; only the 2-line `try:`/`return await ...` block is replaced with the 5-line traced version each time, indentation inside `async with` shifted by 4 spaces).

- [ ] **Step 5: Wrap `toggle_mmf_lock`**

Find `    try:\n        return await asyncio.wait_for(_do_toggle(), timeout=SEARCH_TIMEOUT_S)\n    except asyncio.TimeoutError as e:` (`_do_toggle()` unique in file). Replace with:

```python
    try:
        async with browser_trace.traced_action(
            _session.context, name="userquery-toggle_mmf_lock",
            debug_path=Path(__file__).resolve().parent / "_debug_userquery_trace.zip",
        ):
            return await asyncio.wait_for(_do_toggle(), timeout=SEARCH_TIMEOUT_S)
    except asyncio.TimeoutError as e:
```

- [ ] **Step 6: Wrap `open_device_activity_log`**

Find `    try:\n        return await asyncio.wait_for(_do_open(), timeout=SEARCH_TIMEOUT_S)\n    except asyncio.TimeoutError as e:` (`_do_open()` unique in file). Replace with:

```python
    try:
        async with browser_trace.traced_action(
            _session.context, name="userquery-open_device_activity_log",
            debug_path=Path(__file__).resolve().parent / "_debug_userquery_trace.zip",
        ):
            return await asyncio.wait_for(_do_open(), timeout=SEARCH_TIMEOUT_S)
    except asyncio.TimeoutError as e:
```

- [ ] **Step 7: Wrap `search_request_list`**

There are **two** `_do_search()` calls in this file (the other is `search_profile`, already handled in Step 2). Disambiguate via the following unique anchor message a few lines down: `f"Timeout sau {SEARCH_TIMEOUT_S}s khi lọc danh sách Yêu cầu — cửa sổ Chromium có thể "`.

Find:

```python
    try:
        return await asyncio.wait_for(_do_search(), timeout=SEARCH_TIMEOUT_S)
    except asyncio.TimeoutError as e:
        debug_dir = Path(__file__).resolve().parent
        try:
            await page.screenshot(path=str(debug_dir / "_debug_userquery.png"), full_page=True)
            (debug_dir / "_debug_userquery.html").write_text(await page.content(), encoding="utf-8")
        except Exception:
            pass
        raise BrowserUserQueryError(
            f"Timeout sau {SEARCH_TIMEOUT_S}s khi lọc danh sách Yêu cầu — cửa sổ Chromium có thể "
            "đang bị che/mất focus khiến action bị treo. Kiểm tra cửa sổ trực tiếp."
        ) from e
```

Replace the first 2 lines with:

```python
    try:
        async with browser_trace.traced_action(
            _session.context, name="userquery-search_request_list",
            debug_path=Path(__file__).resolve().parent / "_debug_userquery_trace.zip",
        ):
            return await asyncio.wait_for(_do_search(), timeout=SEARCH_TIMEOUT_S)
    except asyncio.TimeoutError as e:
        debug_dir = Path(__file__).resolve().parent
        try:
            await page.screenshot(path=str(debug_dir / "_debug_userquery.png"), full_page=True)
            (debug_dir / "_debug_userquery.html").write_text(await page.content(), encoding="utf-8")
        except Exception:
            pass
        raise BrowserUserQueryError(
            f"Timeout sau {SEARCH_TIMEOUT_S}s khi lọc danh sách Yêu cầu — cửa sổ Chromium có thể "
            "đang bị che/mất focus khiến action bị treo. Kiểm tra cửa sổ trực tiếp."
        ) from e
```

- [ ] **Step 8: Wrap `create_and_process_user_request`**

Find `    try:\n        return await asyncio.wait_for(_do_create_and_process(), timeout=SEARCH_TIMEOUT_S)\n    except asyncio.TimeoutError as e:` (unique). Replace with:

```python
    try:
        async with browser_trace.traced_action(
            _session.context, name="userquery-create_and_process_user_request",
            debug_path=Path(__file__).resolve().parent / "_debug_userquery_trace.zip",
        ):
            return await asyncio.wait_for(_do_create_and_process(), timeout=SEARCH_TIMEOUT_S)
    except asyncio.TimeoutError as e:
```

- [ ] **Step 9: Wrap `bulk_toggle_account_via_file`**

There are **two** `_do_bulk()` calls in this file (the other is `bulk_toggle_mmf_via_file`, Step 10). Disambiguate via anchor: `f"Timeout sau {SEARCH_TIMEOUT_S}s khi khóa/mở khóa hàng loạt — cửa sổ Chromium có "`.

Find:

```python
    try:
        return await asyncio.wait_for(_do_bulk(), timeout=SEARCH_TIMEOUT_S)
    except asyncio.TimeoutError as e:
        debug_dir = Path(__file__).resolve().parent
        try:
            await page.screenshot(path=str(debug_dir / "_debug_userquery.png"), full_page=True)
            (debug_dir / "_debug_userquery.html").write_text(await page.content(), encoding="utf-8")
        except Exception:
            pass
        raise BrowserUserQueryError(
            f"Timeout sau {SEARCH_TIMEOUT_S}s khi khóa/mở khóa hàng loạt — cửa sổ Chromium có "
            "thể đang bị che/mất focus khiến action bị treo. Kiểm tra cửa sổ trực tiếp."
        ) from e
```

Replace the first 2 lines with:

```python
    try:
        async with browser_trace.traced_action(
            _session.context, name="userquery-bulk_toggle_account_via_file",
            debug_path=Path(__file__).resolve().parent / "_debug_userquery_trace.zip",
        ):
            return await asyncio.wait_for(_do_bulk(), timeout=SEARCH_TIMEOUT_S)
    except asyncio.TimeoutError as e:
        debug_dir = Path(__file__).resolve().parent
        try:
            await page.screenshot(path=str(debug_dir / "_debug_userquery.png"), full_page=True)
            (debug_dir / "_debug_userquery.html").write_text(await page.content(), encoding="utf-8")
        except Exception:
            pass
        raise BrowserUserQueryError(
            f"Timeout sau {SEARCH_TIMEOUT_S}s khi khóa/mở khóa hàng loạt — cửa sổ Chromium có "
            "thể đang bị che/mất focus khiến action bị treo. Kiểm tra cửa sổ trực tiếp."
        ) from e
```

- [ ] **Step 10: Wrap `bulk_toggle_mmf_via_file`**

Disambiguate the second `_do_bulk()` via anchor: `f"Timeout sau {SEARCH_TIMEOUT_S}s khi tạo yêu cầu khóa/mở MMF hàng loạt — cửa sổ "`.

Find:

```python
    try:
        return await asyncio.wait_for(_do_bulk(), timeout=SEARCH_TIMEOUT_S)
    except asyncio.TimeoutError as e:
        debug_dir = Path(__file__).resolve().parent
        try:
            await page.screenshot(path=str(debug_dir / "_debug_userquery.png"), full_page=True)
            (debug_dir / "_debug_userquery.html").write_text(await page.content(), encoding="utf-8")
        except Exception:
            pass
        raise BrowserUserQueryError(
            f"Timeout sau {SEARCH_TIMEOUT_S}s khi tạo yêu cầu khóa/mở MMF hàng loạt — cửa sổ "
            "Chromium có thể đang bị che/mất focus khiến action bị treo. Kiểm tra cửa sổ trực tiếp."
        ) from e
```

Replace the first 2 lines with:

```python
    try:
        async with browser_trace.traced_action(
            _session.context, name="userquery-bulk_toggle_mmf_via_file",
            debug_path=Path(__file__).resolve().parent / "_debug_userquery_trace.zip",
        ):
            return await asyncio.wait_for(_do_bulk(), timeout=SEARCH_TIMEOUT_S)
    except asyncio.TimeoutError as e:
        debug_dir = Path(__file__).resolve().parent
        try:
            await page.screenshot(path=str(debug_dir / "_debug_userquery.png"), full_page=True)
            (debug_dir / "_debug_userquery.html").write_text(await page.content(), encoding="utf-8")
        except Exception:
            pass
        raise BrowserUserQueryError(
            f"Timeout sau {SEARCH_TIMEOUT_S}s khi tạo yêu cầu khóa/mở MMF hàng loạt — cửa sổ "
            "Chromium có thể đang bị che/mất focus khiến action bị treo. Kiểm tra cửa sổ trực tiếp."
        ) from e
```

- [ ] **Step 11: Wrap `review_kyc_post_check`**

There are **two** `_do_review()` calls (the other is `review_face_authen_post_check`, Step 12). Disambiguate via anchor: `f"Timeout sau {SEARCH_TIMEOUT_S}s khi hậu kiểm KYC — cửa sổ Chromium có thể đang bị "`.

Find `    try:\n        return await asyncio.wait_for(_do_review(), timeout=SEARCH_TIMEOUT_S)\n    except asyncio.TimeoutError as e:` immediately followed by that message. Replace the first 2 lines with:

```python
    try:
        async with browser_trace.traced_action(
            _session.context, name="userquery-review_kyc_post_check",
            debug_path=Path(__file__).resolve().parent / "_debug_userquery_trace.zip",
        ):
            return await asyncio.wait_for(_do_review(), timeout=SEARCH_TIMEOUT_S)
    except asyncio.TimeoutError as e:
```

- [ ] **Step 12: Wrap `review_face_authen_post_check`**

Disambiguate the second `_do_review()` via anchor: `f"Timeout sau {SEARCH_TIMEOUT_S}s khi hậu kiểm Face Authen — cửa sổ Chromium có thể "`.

Find `    try:\n        return await asyncio.wait_for(_do_review(), timeout=SEARCH_TIMEOUT_S)\n    except asyncio.TimeoutError as e:` immediately followed by that message. Replace the first 2 lines with:

```python
    try:
        async with browser_trace.traced_action(
            _session.context, name="userquery-review_face_authen_post_check",
            debug_path=Path(__file__).resolve().parent / "_debug_userquery_trace.zip",
        ):
            return await asyncio.wait_for(_do_review(), timeout=SEARCH_TIMEOUT_S)
    except asyncio.TimeoutError as e:
```

- [ ] **Step 13: Compile-check**

```bash
.venv/bin/python -m compileall -q apps/ce_workflow_agent
git diff --check
```

Also grep-count to confirm all 11 sites were touched: `grep -c 'browser_trace.traced_action' apps/ce_workflow_agent/browser_userquery.py` must print `11`.

- [ ] **Step 14: Commit**

```bash
git add apps/ce_workflow_agent/browser_userquery.py
git commit -m "Capture Playwright trace on all 11 User Query action failures"
```

- [ ] **Step 15: Manual verification**

Pick 2–3 of the 11 actions (at minimum: one read-only like `search_profile`, one write action like `toggle_mmf_lock`), force a real failure in each (e.g. an already-invalid `user_id` for `search_profile`), and confirm `_debug_userquery_trace.zip` is written and opens correctly each time. Confirm one successful action leaves no trace file (delete it first, then run a pass, then check it's still absent).

---

## Self-Review Notes (completed during planning)

- **Spec coverage**: every module/action listed in the spec's Scope section has a task (Tasks 3–6) or is folded into Task 7 (the spec named 5 of `browser_userquery.py`'s functions as examples via "plus its other automated actions" — actual inspection of the file and `app.py`'s routes found all 11 public functions are wired to a real UI action, so all 11 are covered here, not just the 5 named as examples).
- **Placeholder scan**: no TBD/TODO; every step shows literal before/after code.
- **Type consistency**: `traced_action(context, name, debug_path)` signature (Task 1) is used identically in every call site across Tasks 3–7.
- **Naming**: outapp gets 3 distinct trace filenames (spec explicitly required this); every other module gets exactly 1 shared filename, matching each module's existing shared `_debug_<feature>.png`/`.html` naming today.
