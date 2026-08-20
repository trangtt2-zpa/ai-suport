# Shared Session Migration Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Migrate `browser_tpe.py`, `browser_freeze.py`, `browser_recovery.py` to use the shared browser session (`browser_shared_session.py`), so all 6 CS Tool automation modules share exactly 1 Chromium window instead of 5 modules potentially launching their own.

**Architecture:** Replace each module's private `_Session` class (its own `playwright`/`browser`/`context`/`page` lifecycle) with the thin shared-session shape already proven in `browser_outapp.py`: `ensure_ready()` calls `shared_session.shared_browser.get_page(name)`, `context` becomes a `@property` forwarding to the shared browser's context, and `save_state`/`schedule_idle_close` delegate outward. Each module's own now-redundant `STATE_PATH`, `IDLE_CLOSE_SECONDS`, `_close_after_idle()`, and — critically — the `tracing.start()` call each already has (added by the prior trace-on-failure plan) are removed, since the shared session already owns all of that centrally.

**Tech Stack:** Python stdlib, Playwright (`playwright.async_api`), no new dependencies.

**Spec:** `docs/superpowers/specs/2026-08-20-shared-session-migration-design.md` (English, authoritative) / `.vi.md` (Vietnamese).

## Global Constraints

- No change to any module's business logic, selectors, DOM interaction, or error messages — only how the browser/context/page are obtained and torn down.
- Every module keeps its existing `browser_trace.traced_action(_session.context, ...)` wiring unchanged — it must keep working once `_session.context` resolves to the shared context instead of a private one.
- The `tracing.start()` call each module's `ensure_ready()` currently has must be **removed**, not left in place — `browser_shared_session.py`'s own `_ensure_ready()` already calls it once for the shared context; a second call raises at runtime ("tracing has already been started"). No unit test can catch this — it only surfaces when two modules share the process, which is exactly why Task 4 below is a dedicated cross-module manual-verification task.
- Tab names: `"tpe"`, `"freeze"`, `"recovery"` (matching the existing `"outapp"`/`"userquery"` convention).

---

### Task 1: Migrate `browser_tpe.py`

**Files:**
- Modify: `apps/ce_workflow_agent/browser_tpe.py`

**Interfaces:**
- Consumes: `browser_shared_session.shared_browser` (`get_page(name)`, `.context` property, `save_state()`, `schedule_idle_close()`) — all already exist and are already used identically by `browser_outapp.py`.
- Produces: `_session.context` keeps resolving to a valid `BrowserContext` for `browser_trace.traced_action(...)` (already wired in this file from the prior plan) — no change needed to that call site.

- [ ] **Step 1: Update the imports**

Find:

```python
import asyncio
import os
from pathlib import Path

from playwright.async_api import async_playwright

import browser_trace
```

Replace with:

```python
import asyncio
import os
from pathlib import Path

import browser_shared_session as shared_session
import browser_trace
```

- [ ] **Step 2: Remove the now-redundant `STATE_PATH`/`IDLE_CLOSE_SECONDS` constants**

Find:

```python
CS_ROOT_URL = os.getenv("CS_URL", "https://qc-support.zalopay.vn/ce/master/v4")
TPE_CS_URL = CS_ROOT_URL.rstrip("/") + "/ce_loopup/tpe"
STATE_PATH = Path(__file__).resolve().parent / ".playwright_outapp_state.json"
LOGIN_WAIT_TIMEOUT_MS = 5 * 60 * 1000
SEARCH_TIMEOUT_S = 360
# Tự đóng browser nếu không có action mới trong 2 phút — tránh treo cửa sổ/tốn RAM khi người
# vận hành quên đóng sau khi test xong. Login vẫn giữ được nhờ storage_state đã lưu.
IDLE_CLOSE_SECONDS = 120
```

Replace with:

```python
CS_ROOT_URL = os.getenv("CS_URL", "https://qc-support.zalopay.vn/ce/master/v4")
TPE_CS_URL = CS_ROOT_URL.rstrip("/") + "/ce_loopup/tpe"
LOGIN_WAIT_TIMEOUT_MS = 5 * 60 * 1000
SEARCH_TIMEOUT_S = 360
```

- [ ] **Step 3: Replace the `_Session` class**

Find:

```python
class _Session:
    def __init__(self):
        self.playwright = None
        self.browser = None
        self.context = None
        self.page = None
        self.idle_close_task = None

    async def ensure_ready(self):
        self._cancel_idle_close()
        if self.page is not None:
            try:
                if not self.page.is_closed() and self.browser.is_connected():
                    return
            except Exception:
                pass
            self.playwright = None
            self.browser = None
            self.context = None
            self.page = None

        self.playwright = await async_playwright().start()
        self.browser = await self.playwright.chromium.launch(
            headless=False, args=["--start-maximized"]
        )
        storage_state = str(STATE_PATH) if STATE_PATH.exists() else None
        self.context = await self.browser.new_context(storage_state=storage_state, no_viewport=True)
        await self.context.tracing.start(screenshots=True, snapshots=True, sources=True)
        self.page = await self.context.new_page()

    async def save_state(self):
        await self.context.storage_state(path=str(STATE_PATH))

    def _cancel_idle_close(self):
        if self.idle_close_task and not self.idle_close_task.done():
            self.idle_close_task.cancel()
        self.idle_close_task = None

    def schedule_idle_close(self):
        self._cancel_idle_close()
        self.idle_close_task = asyncio.create_task(self._close_after_idle())

    async def _close_after_idle(self):
        try:
            await asyncio.sleep(IDLE_CLOSE_SECONDS)
        except asyncio.CancelledError:
            return
        try:
            if self.browser:
                await self.browser.close()
            if self.playwright:
                await self.playwright.stop()
        except Exception:
            pass
        self.playwright = None
        self.browser = None
        self.context = None
        self.page = None
        self.idle_close_task = None
```

Replace with:

```python
class _Session:
    """Giữ 1 TAB riêng ("tpe") trong browser Chromium DÙNG CHUNG (browser_shared_session.py) —
    module này KHÔNG tự launch Chromium riêng nữa."""

    def __init__(self):
        self.page = None

    async def ensure_ready(self):
        self.page = await shared_session.shared_browser.get_page("tpe")

    @property
    def context(self):
        return shared_session.shared_browser.context

    async def save_state(self):
        await shared_session.shared_browser.save_state()

    def schedule_idle_close(self):
        shared_session.shared_browser.schedule_idle_close()
```

- [ ] **Step 4: Verify `asyncio` is still needed**

`asyncio.wait_for(...)` is still called later in this file (inside `search_transactions()`), so keep `import asyncio` — do not remove it. Confirm with:

```bash
grep -n "asyncio\." apps/ce_workflow_agent/browser_tpe.py
```

Expected: at least one match outside the `_Session` class (the `wait_for` call in `search_transactions`).

- [ ] **Step 5: Compile-check**

```bash
.venv/bin/python -m compileall -q apps/ce_workflow_agent/browser_tpe.py
```

- [ ] **Step 6: Run the full test suite**

```bash
.venv/bin/python -m unittest discover -s apps/ce_workflow_agent -p 'test_*.py'
```

Expected: all tests pass (this task has no new unit tests of its own — the changed code only touches real Playwright session setup, which this repo's tests don't exercise; the full-suite run just confirms nothing else broke).

- [ ] **Step 7: Commit**

```bash
git add apps/ce_workflow_agent/browser_tpe.py
git commit -m "Migrate browser_tpe.py to the shared browser session"
```

---

### Task 2: Migrate `browser_freeze.py`

**Files:**
- Modify: `apps/ce_workflow_agent/browser_freeze.py`

**Interfaces:**
- Same as Task 1, tab name `"freeze"`.

- [ ] **Step 1: Update the imports**

Find:

```python
import asyncio
import os
from pathlib import Path

from playwright.async_api import async_playwright

import browser_trace
```

Replace with:

```python
import asyncio
import os
from pathlib import Path

import browser_shared_session as shared_session
import browser_trace
```

- [ ] **Step 2: Update the module docstring's stale claim**

This module's docstring currently claims each module keeps its own separate browser window — that becomes false after this migration. Find:

```python
Dùng LẠI session đăng nhập đã lưu của browser_outapp.py (`.playwright_outapp_state.json`) —
cùng domain CS Tool (qc-support.zalopay.vn), không cần đăng nhập riêng lần 2. Mỗi module vẫn
giữ singleton browser session RIÊNG (cửa sổ Chromium khác nhau), chỉ chia sẻ file cookie login.
```

Replace with:

```python
Dùng CHUNG 1 browser Chromium với các module khác qua browser_shared_session.py (tab riêng tên
"freeze") — không tự launch Chromium/context riêng nữa như trước.
```

- [ ] **Step 3: Remove the now-redundant `STATE_PATH`/`IDLE_CLOSE_SECONDS` constants**

Find:

```python
CS_ROOT_URL = os.getenv("CS_URL", "https://qc-support.zalopay.vn/ce/master/v4")
FREEZE_BALANCE_CS_URL = CS_ROOT_URL.rstrip("/") + "/apps/freeze_balance_module/ticket-list"
# Dùng CHUNG file state với browser_outapp.py — cùng domain/session CS Tool, tránh phải đăng
# nhập tay lần 2 cho module khác trong cùng CS Tool.
STATE_PATH = Path(__file__).resolve().parent / ".playwright_outapp_state.json"
LOGIN_WAIT_TIMEOUT_MS = 5 * 60 * 1000
# An toàn chặn treo vô hạn (verify thật 2026-07-30: cửa sổ mất focus có thể khiến 1 action
# Playwright treo mãi không lỗi, gặp lần đầu ở browser_outapp.py với Trust Thẻ, gặp lại ở đây).
# 360s = đủ rộng cho cả trường hợp session vừa hết hạn cần chờ login tay thật (tối đa
# LOGIN_WAIT_TIMEOUT_MS = 5 phút, nằm trong _ensure_logged_in) CỘNG THÊM buffer cho phần điền
# form (~10-20s bình thường) — vẫn có giới hạn rõ ràng, không còn treo vô thời hạn như trước.
CREATE_TICKET_TIMEOUT_S = 360
# Tự đóng browser nếu không có action mới trong 2 phút — tránh treo cửa sổ/tốn RAM khi người
# vận hành quên đóng sau khi test xong. Login vẫn giữ được nhờ storage_state đã lưu.
IDLE_CLOSE_SECONDS = 120
```

Replace with:

```python
CS_ROOT_URL = os.getenv("CS_URL", "https://qc-support.zalopay.vn/ce/master/v4")
FREEZE_BALANCE_CS_URL = CS_ROOT_URL.rstrip("/") + "/apps/freeze_balance_module/ticket-list"
LOGIN_WAIT_TIMEOUT_MS = 5 * 60 * 1000
# An toàn chặn treo vô hạn (verify thật 2026-07-30: cửa sổ mất focus có thể khiến 1 action
# Playwright treo mãi không lỗi, gặp lần đầu ở browser_outapp.py với Trust Thẻ, gặp lại ở đây).
# 360s = đủ rộng cho cả trường hợp session vừa hết hạn cần chờ login tay thật (tối đa
# LOGIN_WAIT_TIMEOUT_MS = 5 phút, nằm trong _ensure_logged_in) CỘNG THÊM buffer cho phần điền
# form (~10-20s bình thường) — vẫn có giới hạn rõ ràng, không còn treo vô thời hạn như trước.
CREATE_TICKET_TIMEOUT_S = 360
```

- [ ] **Step 4: Replace the `_Session` class**

Find:

```python
class _Session:
    """Giữ 1 browser context + page duy nhất cho cả process — riêng cửa sổ so với
    browser_outapp.py, chỉ dùng chung file login state."""

    def __init__(self):
        self.playwright = None
        self.browser = None
        self.context = None
        self.page = None
        self.idle_close_task = None

    async def ensure_ready(self):
        self._cancel_idle_close()
        if self.page is not None:
            try:
                if not self.page.is_closed() and self.browser.is_connected():
                    return
            except Exception:
                pass
            self.playwright = None
            self.browser = None
            self.context = None
            self.page = None

        self.playwright = await async_playwright().start()
        self.browser = await self.playwright.chromium.launch(
            headless=False, args=["--start-maximized"]
        )
        storage_state = str(STATE_PATH) if STATE_PATH.exists() else None
        self.context = await self.browser.new_context(storage_state=storage_state, no_viewport=True)
        await self.context.tracing.start(screenshots=True, snapshots=True, sources=True)
        self.page = await self.context.new_page()

    async def save_state(self):
        await self.context.storage_state(path=str(STATE_PATH))

    def _cancel_idle_close(self):
        if self.idle_close_task and not self.idle_close_task.done():
            self.idle_close_task.cancel()
        self.idle_close_task = None

    def schedule_idle_close(self):
        self._cancel_idle_close()
        self.idle_close_task = asyncio.create_task(self._close_after_idle())

    async def _close_after_idle(self):
        try:
            await asyncio.sleep(IDLE_CLOSE_SECONDS)
        except asyncio.CancelledError:
            return
        try:
            if self.browser:
                await self.browser.close()
            if self.playwright:
                await self.playwright.stop()
        except Exception:
            pass
        self.playwright = None
        self.browser = None
        self.context = None
        self.page = None
        self.idle_close_task = None
```

Replace with:

```python
class _Session:
    """Giữ 1 TAB riêng ("freeze") trong browser Chromium DÙNG CHUNG (browser_shared_session.py)
    — module này KHÔNG tự launch Chromium riêng nữa."""

    def __init__(self):
        self.page = None

    async def ensure_ready(self):
        self.page = await shared_session.shared_browser.get_page("freeze")

    @property
    def context(self):
        return shared_session.shared_browser.context

    async def save_state(self):
        await shared_session.shared_browser.save_state()

    def schedule_idle_close(self):
        shared_session.shared_browser.schedule_idle_close()
```

- [ ] **Step 5: Verify `asyncio` is still needed**

```bash
grep -n "asyncio\." apps/ce_workflow_agent/browser_freeze.py
```

Expected: at least one match outside `_Session` (the `wait_for` call in `create_ticket`) — keep `import asyncio`.

- [ ] **Step 6: Compile-check**

```bash
.venv/bin/python -m compileall -q apps/ce_workflow_agent/browser_freeze.py
```

- [ ] **Step 7: Run the full test suite**

```bash
.venv/bin/python -m unittest discover -s apps/ce_workflow_agent -p 'test_*.py'
```

Expected: all tests pass.

- [ ] **Step 8: Commit**

```bash
git add apps/ce_workflow_agent/browser_freeze.py
git commit -m "Migrate browser_freeze.py to the shared browser session"
```

---

### Task 3: Migrate `browser_recovery.py`

**Files:**
- Modify: `apps/ce_workflow_agent/browser_recovery.py`

**Interfaces:**
- Same as Task 1, tab name `"recovery"`.

- [ ] **Step 1: Update the imports**

Find:

```python
import asyncio
import os
from pathlib import Path

from playwright.async_api import async_playwright

import browser_trace
```

Replace with:

```python
import asyncio
import os
from pathlib import Path

import browser_shared_session as shared_session
import browser_trace
```

- [ ] **Step 2: Remove the now-redundant `STATE_PATH`/`IDLE_CLOSE_SECONDS` constants**

Find:

```python
CS_ROOT_URL = os.getenv("CS_URL", "https://qc-support.zalopay.vn/ce/master/v4")
MONEY_RECOVERY_CS_URL = CS_ROOT_URL.rstrip("/") + "/apps/cxm_regain_money_module/requests"
STATE_PATH = Path(__file__).resolve().parent / ".playwright_outapp_state.json"
LOGIN_WAIT_TIMEOUT_MS = 5 * 60 * 1000
CREATE_REQUEST_TIMEOUT_S = 360  # xem lý do ở browser_freeze.py (cửa sổ mất focus có thể treo)
# Tự đóng browser nếu không có action mới trong 2 phút — tránh treo cửa sổ/tốn RAM khi người
# vận hành quên đóng sau khi test xong. Login vẫn giữ được nhờ storage_state đã lưu.
IDLE_CLOSE_SECONDS = 120
```

Replace with:

```python
CS_ROOT_URL = os.getenv("CS_URL", "https://qc-support.zalopay.vn/ce/master/v4")
MONEY_RECOVERY_CS_URL = CS_ROOT_URL.rstrip("/") + "/apps/cxm_regain_money_module/requests"
LOGIN_WAIT_TIMEOUT_MS = 5 * 60 * 1000
CREATE_REQUEST_TIMEOUT_S = 360  # xem lý do ở browser_freeze.py (cửa sổ mất focus có thể treo)
```

- [ ] **Step 3: Replace the `_Session` class**

Find:

```python
class _Session:
    def __init__(self):
        self.playwright = None
        self.browser = None
        self.context = None
        self.page = None
        self.idle_close_task = None

    async def ensure_ready(self):
        self._cancel_idle_close()
        if self.page is not None:
            try:
                if not self.page.is_closed() and self.browser.is_connected():
                    return
            except Exception:
                pass
            self.playwright = None
            self.browser = None
            self.context = None
            self.page = None

        self.playwright = await async_playwright().start()
        self.browser = await self.playwright.chromium.launch(
            headless=False, args=["--start-maximized"]
        )
        storage_state = str(STATE_PATH) if STATE_PATH.exists() else None
        self.context = await self.browser.new_context(storage_state=storage_state, no_viewport=True)
        await self.context.tracing.start(screenshots=True, snapshots=True, sources=True)
        self.page = await self.context.new_page()

    async def save_state(self):
        await self.context.storage_state(path=str(STATE_PATH))

    def _cancel_idle_close(self):
        if self.idle_close_task and not self.idle_close_task.done():
            self.idle_close_task.cancel()
        self.idle_close_task = None

    def schedule_idle_close(self):
        self._cancel_idle_close()
        self.idle_close_task = asyncio.create_task(self._close_after_idle())

    async def _close_after_idle(self):
        try:
            await asyncio.sleep(IDLE_CLOSE_SECONDS)
        except asyncio.CancelledError:
            return
        try:
            if self.browser:
                await self.browser.close()
            if self.playwright:
                await self.playwright.stop()
        except Exception:
            pass
        self.playwright = None
        self.browser = None
        self.context = None
        self.page = None
        self.idle_close_task = None
```

Replace with:

```python
class _Session:
    """Giữ 1 TAB riêng ("recovery") trong browser Chromium DÙNG CHUNG
    (browser_shared_session.py) — module này KHÔNG tự launch Chromium riêng nữa."""

    def __init__(self):
        self.page = None

    async def ensure_ready(self):
        self.page = await shared_session.shared_browser.get_page("recovery")

    @property
    def context(self):
        return shared_session.shared_browser.context

    async def save_state(self):
        await shared_session.shared_browser.save_state()

    def schedule_idle_close(self):
        shared_session.shared_browser.schedule_idle_close()
```

- [ ] **Step 4: Verify `asyncio` and `Path` are still needed**

```bash
grep -n "asyncio\.\|Path(" apps/ce_workflow_agent/browser_recovery.py
```

Expected: matches outside `_Session` — `asyncio.wait_for` in `create_request`, and `Path(...)` in `ATTACHMENT_PATH`'s definition and in the debug-dump `except` blocks. Keep both imports.

- [ ] **Step 5: Compile-check**

```bash
.venv/bin/python -m compileall -q apps/ce_workflow_agent/browser_recovery.py
```

- [ ] **Step 6: Run the full test suite**

```bash
.venv/bin/python -m unittest discover -s apps/ce_workflow_agent -p 'test_*.py'
```

Expected: all tests pass.

- [ ] **Step 7: Commit**

```bash
git add apps/ce_workflow_agent/browser_recovery.py
git commit -m "Migrate browser_recovery.py to the shared browser session"
```

---

### Task 4: Cross-module manual verification (no unit test can cover this)

**Files:** none modified — this task is manual verification only, using the running web app.

**Interfaces:** none — this task consumes the completed Tasks 1-3 as-is.

This task exists because the single sharpest risk in this migration — a duplicate `context.tracing.start()` call raising once two modules share the process — can **only** surface when two of the now-6 shared-session modules actually run in the same server process. Nothing in `compileall` or the `unittest` suite exercises this.

- [ ] **Step 1: Start the web app**

```bash
.venv/bin/uvicorn app:app --host 0.0.0.0 --port 8800 --app-dir apps/ce_workflow_agent
```

- [ ] **Step 2: Run one action from each of the 3 migrated modules, one at a time**

Via the web UI (or `curl`), trigger:
- The TPE lookup regression case (`browser_tpe.search_transactions`)
- The Freeze Balance create-ticket regression case (`browser_freeze.create_ticket`)
- The Money Recovery create-request regression case (`browser_recovery.create_request`)

For each: confirm it succeeds, and confirm in the visible Chromium window that **no second Chromium window opens** — all 3 (plus Out-App Ticket / User Query if you also exercise those) should share one window, each on its own tab.

- [ ] **Step 3: Run a second migrated module immediately after the first, in the same server process**

This is the step that actually exercises the duplicate-`tracing.start()` risk. Without restarting the server between them, run e.g. the TPE lookup, then immediately the Freeze Balance create-ticket. Confirm the second one does **not** fail with an error mentioning "tracing" or "already been started". If it does, that means a `tracing.start()` call was missed during removal in one of Task 1-3 — go back and check that specific file's `ensure_ready()`.

- [ ] **Step 4: Confirm trace-on-failure still works post-migration**

Force one real failure in one of the 3 migrated modules (e.g. an invalid input that the module already raises a domain error for) and confirm its `_debug_<feature>_trace.zip` is still written correctly (this re-confirms the trace-on-failure plan's wiring survived the session migration intact, since `_session.context` now resolves through the shared session's `@property` instead of a plain attribute).

- [ ] **Step 5: Record the outcome**

If all of the above pass, this plan is done — no commit needed for this task (nothing was changed). If anything failed, report back with the specific error before considering this plan complete.
