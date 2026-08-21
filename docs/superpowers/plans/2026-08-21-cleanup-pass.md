# Cleanup Pass Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Fix the 7 parked minor findings from this session's 4 prior plans: consolidate duplicated `_Session` boilerplate, fix an idle-close/action-timeout mismatch, add tracing teardown symmetry, fix a stale docstring, document 2 conventions in CLAUDE.md, fix 3 correctness/hygiene gaps in the locator canary, and normalize the staleness badge's displayed date.

**Architecture:** Seven independent tasks, each touching its own file(s), each committed and reviewed separately so any one can be reverted without affecting the others.

**Tech Stack:** Python stdlib, Playwright `async_api`, Jinja2, `unittest` (matching each area's existing test convention: fake-Playwright-double tests for locator canary, plain `unittest.TestCase` for staleness, no test for pure prose/constant changes).

**Spec:** `docs/superpowers/specs/2026-08-21-cleanup-pass-design.md` (English, authoritative) / `.vi.md` (Vietnamese).

## Global Constraints

- Each of the 7 fixes is independently committed — no task depends on another task's code (Tasks 1-7 can run in any order; this plan lists them in the spec's own order for convenience).
- No behavior change beyond what's specified — this is a cleanup pass, not a feature addition. Don't fix anything not explicitly listed here (the spec's "Explicitly not doing" section is binding).
- Full test suite must stay green after every task.

---

### Task 1: Consolidate `_Session` boilerplate into `make_session()`

**Files:**
- Modify: `apps/ce_workflow_agent/browser_shared_session.py`
- Modify: `apps/ce_workflow_agent/browser_tpe.py`
- Modify: `apps/ce_workflow_agent/browser_freeze.py`
- Modify: `apps/ce_workflow_agent/browser_recovery.py`
- Modify: `apps/ce_workflow_agent/browser_userquery.py`

**Interfaces:**
- Produces: `browser_shared_session.make_session(name)` — a factory function returning an object with `.page`, `async ensure_ready()`, `.context` (property), `async save_state()`, `schedule_idle_close()` — identical public shape to what each of the 4 modules' own `_Session` class already exposed, so no other code in those 4 files needs to change.

- [ ] **Step 1: Add the factory to `browser_shared_session.py`**

Find:

```python
shared_browser = _SharedBrowser()
```

Replace with:

```python
shared_browser = _SharedBrowser()


def make_session(name):
    """Tạo 1 _Session generic cho module chỉ cần đúng 1 tab riêng trong shared_browser (không
    có tab phụ nào khác như browser_outapp.py's submit_page) — gộp boilerplate đang lặp giống
    hệt nhau ở browser_tpe.py/browser_freeze.py/browser_recovery.py/browser_userquery.py."""

    class _Session:
        def __init__(self):
            self.page = None

        async def ensure_ready(self):
            self.page = await shared_browser.get_page(name)

        @property
        def context(self):
            return shared_browser.context

        async def save_state(self):
            await shared_browser.save_state()

        def schedule_idle_close(self):
            shared_browser.schedule_idle_close()

    return _Session()
```

- [ ] **Step 2: Replace `browser_tpe.py`'s `_Session` class**

Find:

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


_session = _Session()
```

Replace with:

```python
_session = shared_session.make_session("tpe")
```

- [ ] **Step 3: Replace `browser_freeze.py`'s `_Session` class**

Find:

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


_session = _Session()
```

Replace with:

```python
_session = shared_session.make_session("freeze")
```

- [ ] **Step 4: Replace `browser_recovery.py`'s `_Session` class**

Find:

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


_session = _Session()
```

Replace with:

```python
_session = shared_session.make_session("recovery")
```

- [ ] **Step 5: Replace `browser_userquery.py`'s `_Session` class**

Find:

```python
class _Session:
    """Giữ 1 TAB riêng ("userquery") trong browser Chromium DÙNG CHUNG
    (browser_shared_session.py) — module này KHÔNG tự launch Chromium riêng nữa. Trước đây mỗi
    module launch browser riêng, khiến 1 lần chạy TC-04 ở Quản lý chứng từ (khoá tài khoản qua
    module này rồi tạo ticket Out-App qua browser_outapp.py) mở tới 2 cửa sổ Chromium cùng lúc —
    theo yêu cầu người vận hành, gộp về dùng chung đúng 1 cửa sổ. accept_downloads=True (cần cho
    nút "Xuất pdf"/"Xuất excel" của search_request_list()) đã bật sẵn ở context dùng chung."""

    def __init__(self):
        self.page = None

    async def ensure_ready(self):
        self.page = await shared_session.shared_browser.get_page("userquery")

    @property
    def context(self):
        return shared_session.shared_browser.context

    async def save_state(self):
        await shared_session.shared_browser.save_state()

    def schedule_idle_close(self):
        shared_session.shared_browser.schedule_idle_close()


_session = _Session()
```

Replace with:

```python
_session = shared_session.make_session("userquery")
```

Do NOT touch `browser_outapp.py` — its `_Session` has an extra `submit_page` attribute the factory doesn't support, and forcing it in would be a worse abstraction than leaving it as-is (per the spec).

- [ ] **Step 6: Compile-check, run full suite, and commit**

```bash
.venv/bin/python -m compileall -q apps/ce_workflow_agent
.venv/bin/python -m unittest discover -s apps/ce_workflow_agent -p 'test_*.py'
git add apps/ce_workflow_agent/browser_shared_session.py apps/ce_workflow_agent/browser_tpe.py \
        apps/ce_workflow_agent/browser_freeze.py apps/ce_workflow_agent/browser_recovery.py \
        apps/ce_workflow_agent/browser_userquery.py
git commit -m "Consolidate duplicated _Session boilerplate into make_session() factory"
```

Expected: all tests still pass (no new tests needed — this is a pure refactor with no new
branching logic; the existing test suite passing is the correctness signal, per the spec's
Testing section).

---

### Task 2: Fix `IDLE_CLOSE_SECONDS` vs. action-timeout mismatch

**Files:**
- Modify: `apps/ce_workflow_agent/browser_shared_session.py`

- [ ] **Step 1: Bump the constant**

Find:

```python
# Tự đóng browser nếu KHÔNG module nào có action mới trong 1 khoảng thời gian — tránh treo cửa
# sổ/tốn RAM khi người vận hành quên đóng sau khi test xong. Login vẫn giữ được nhờ storage_state
# đã lưu. Tăng từ 120s lên 300s (2026-08-13, phát hiện lúc debug TC-07): luồng ①②③ của Out-App
# Ticket cần người vận hành đọc kết quả/quyết định giữa các bước (vd đọc log ①, rồi mới bấm ②) —
# 120s quá ngắn, dễ khiến ② báo lỗi "Target page, context or browser has been closed" dù thao
# tác vẫn đang tiếp tục bình thường, không phải operator bỏ dở.
IDLE_CLOSE_SECONDS = 300
```

Replace with:

```python
# Tự đóng browser nếu KHÔNG module nào có action mới trong 1 khoảng thời gian — tránh treo cửa
# sổ/tốn RAM khi người vận hành quên đóng sau khi test xong. Login vẫn giữ được nhờ storage_state
# đã lưu. Tăng từ 120s lên 300s (2026-08-13, phát hiện lúc debug TC-07): luồng ①②③ của Out-App
# Ticket cần người vận hành đọc kết quả/quyết định giữa các bước (vd đọc log ①, rồi mới bấm ②) —
# 120s quá ngắn, dễ khiến ② báo lỗi "Target page, context or browser has been closed" dù thao
# tác vẫn đang tiếp tục bình thường, không phải operator bỏ dở. Tăng tiếp từ 300s lên 420s
# (2026-08-21, cleanup pass): mọi module đều có action timeout riêng 300-360s
# (ACTION_TIMEOUT_S/SEARCH_TIMEOUT_S/CREATE_TICKET_TIMEOUT_S/...) — 300s cũ THẤP HƠN mức 360s
# cao nhất, nghĩa là 1 action đang chạy lâu có thể bị đóng browser giữa chừng bởi chính idle
# timer này trước khi hết đúng budget riêng của nó. 420s để dư an toàn trên mọi ngưỡng 360s.
IDLE_CLOSE_SECONDS = 420
```

- [ ] **Step 2: Compile-check, run full suite, and commit**

```bash
.venv/bin/python -m compileall -q apps/ce_workflow_agent
.venv/bin/python -m unittest discover -s apps/ce_workflow_agent -p 'test_*.py'
git add apps/ce_workflow_agent/browser_shared_session.py
git commit -m "Fix IDLE_CLOSE_SECONDS to exceed every module's action timeout"
```

---

### Task 3: Add `tracing.stop()` teardown symmetry

**Files:**
- Modify: `apps/ce_workflow_agent/browser_shared_session.py`

- [ ] **Step 1: Add the stop call to `_close_after_idle()`**

Find:

```python
    async def _close_after_idle(self):
        try:
            await asyncio.sleep(IDLE_CLOSE_SECONDS)
        except asyncio.CancelledError:
            return
        async with self._lock:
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
            self.pages = {}
            self.idle_close_task = None
```

Replace with:

```python
    async def _close_after_idle(self):
        try:
            await asyncio.sleep(IDLE_CLOSE_SECONDS)
        except asyncio.CancelledError:
            return
        async with self._lock:
            try:
                if self.context:
                    await self.context.tracing.stop()
                if self.browser:
                    await self.browser.close()
                if self.playwright:
                    await self.playwright.stop()
            except Exception:
                pass
            self.playwright = None
            self.browser = None
            self.context = None
            self.pages = {}
            self.idle_close_task = None
```

- [ ] **Step 2: Compile-check, run full suite, and commit**

```bash
.venv/bin/python -m compileall -q apps/ce_workflow_agent
.venv/bin/python -m unittest discover -s apps/ce_workflow_agent -p 'test_*.py'
git add apps/ce_workflow_agent/browser_shared_session.py
git commit -m "Stop tracing before closing the browser on idle teardown"
```

---

### Task 4: Fix `browser_trace.py`'s stale docstring

**Files:**
- Modify: `apps/ce_workflow_agent/browser_trace.py`

- [ ] **Step 1: Update the module docstring**

Find:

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
```

Replace with:

```python
"""Playwright chunked-trace helper dùng chung cho mọi module browser_*.py. Lưu 1 đoạn trace
(`tracing.start_chunk`/`stop_chunk`) CHỈ khi action thất bại — khớp chính sách debug dump
_debug_*.png/html hiện có (không tốn disk cho các lần chạy pass). Dùng chunk thay vì
tracing.start()/stop() toàn context vì cả 5 module browser_*.py dùng CHUNG 1 BrowserContext qua
browser_shared_session.py — nhiều module không thể mỗi bên tự start()/stop() toàn context mà
không đè lên nhau. Xem spec:
docs/superpowers/specs/2026-08-20-browser-automation-tracing-design.md.

`context.tracing.start(...)` (khởi động tracing tổng, chỉ gọi 1 lần khi tạo context) là trách
nhiệm của từng module/browser_shared_session.py, KHÔNG nằm trong helper này.

GIỚI HẠN ĐÃ BIẾT: chunking giảm nhưng không loại bỏ hoàn toàn rủi ro va chạm nếu 2 request thật
cùng lúc chạm context dùng chung — 1 trace lưu ra có thể lẫn event của action khác đang chạy
song song. Không ảnh hưởng tới đúng/sai của action (mọi lỗi tracing đều bị nuốt), chỉ ảnh hưởng
độ tin cậy của trace lúc debug.
"""
```

- [ ] **Step 2: Compile-check, run full suite, and commit**

```bash
.venv/bin/python -m compileall -q apps/ce_workflow_agent
.venv/bin/python -m unittest discover -s apps/ce_workflow_agent -p 'test_*.py'
git add apps/ce_workflow_agent/browser_trace.py
git commit -m "Fix stale module count in browser_trace.py's docstring, add concurrency caveat"
```

---

### Task 5: Document the `"verified"` field and trace artifacts in `CLAUDE.md`

**Files:**
- Modify: `CLAUDE.md`

- [ ] **Step 1: Document the `"verified"` field**

Find:

```
- `REGRESSION_CASES["outapp-ticket"][0]["test_steps"]` entries carry a `"key"` (`"create"`/`"submit"`/`"approve"`) that ties each documented step to whichever button's real result should overwrite its actual/status cells — see `recomputeStatus()`/`setRowsByKey()` in `feature_detail.html`. Steps without a `key` are static reference values from the last real verification run, editable by hand via the per-row dropdown.

### The other 4 CSTool modules — `"automated": "single"` pattern
```

Replace with:

```
- `REGRESSION_CASES["outapp-ticket"][0]["test_steps"]` entries carry a `"key"` (`"create"`/`"submit"`/`"approve"`) that ties each documented step to whichever button's real result should overwrite its actual/status cells — see `recomputeStatus()`/`setRowsByKey()` in `feature_detail.html`. Steps without a `key` are static reference values from the last real verification run, editable by hand via the per-row dropdown.
- Any `REGRESSION_CASES` entry with an `"automated"` key can also carry `"verified": "YYYY-MM-DD"` — a hand-typed, optional, structured record of when that case's automation was last confirmed against the real CS Tool. This is the **authoritative** source for that fact; the "Verify qua browser automation thật (ngày) — ..." paragraphs in `docs/features/*.md` (see the "When adding a 6th module" bullet below) remain narrative/historical only, not a second source to keep in sync. `_regression_case_staleness()` in `app.py` reads it and shows a warning badge in `feature_detail.html`'s regression tab if it's been over `REGRESSION_STALENESS_DAYS` (60) days — see `docs/superpowers/specs/2026-08-21-regression-staleness-badge-design.md`. No backfill exists for older cases; the field is only ever set going forward as engineers verify a case for real.

### The other 4 CSTool modules — `"automated": "single"` pattern
```

- [ ] **Step 2: Document the trace artifacts**

Find:

```
- Every module wraps its action in `asyncio.wait_for(..., timeout=300-360)` — a headed Chromium window that loses OS focus can make a Playwright action hang forever with no exception, which previously took a 40-minute stuck request to diagnose (`browser_outapp.py`'s Trust Thẻ case) before this guard existed.
- **When adding a 6th module**:
```

Replace with:

```
- Every module wraps its action in `asyncio.wait_for(..., timeout=300-360)` — a headed Chromium window that loses OS focus can make a Playwright action hang forever with no exception, which previously took a 40-minute stuck request to diagnose (`browser_outapp.py`'s Trust Thẻ case) before this guard existed.
- On failure, every module's action (wrapped via `browser_trace.traced_action(...)`) also leaves a `_debug_<feature>_trace.zip` next to the existing screenshot/HTML dump — open it with `playwright show-trace apps/ce_workflow_agent/_debug_<feature>_trace.zip` for an action-by-action timeline (network, console, DOM snapshots), useful for exactly the kind of hang described above. Nothing is written on a successful run. See `docs/superpowers/specs/2026-08-20-browser-automation-tracing-design.md`.
- **When adding a 6th module**:
```

- [ ] **Step 3: Verify and commit**

```bash
git diff --check
git add CLAUDE.md
git commit -m "Document the 'verified' regression-case field and trace artifacts"
```

(No test to run — this is prose-only.)

---

### Task 6: Locator canary — 3 fixes

**Files:**
- Modify: `apps/ce_workflow_agent/browser_locator_canary.py`
- Modify: `apps/ce_workflow_agent/test_browser_locator_canary.py`
- Modify: `apps/ce_workflow_agent/templates/locator_canary.html`
- Modify: `apps/ce_workflow_agent/test_locator_canary_template.py`

**Interfaces:**
- No change to `_classify_module`'s return shape or `run_all_checks()`'s public behavior — only which exceptions map to which status.

#### Fix 6a: distinguish timeout from real error

- [ ] **Step 1: Write the failing test**

In `apps/ce_workflow_agent/test_browser_locator_canary.py`, find:

```python
import unittest

import browser_locator_canary as canary


class _FakeLocator:
    def __init__(self, visible=True, count=0):
        self._visible = visible
        self._count = count

    async def wait_for(self, state="visible", timeout=None):
        if not self._visible:
            raise TimeoutError("not visible")

    async def count(self):
        return self._count


class _FakePage:
    def __init__(self, anchor_visible=True, login_count=0, goto_error=None, url=None):
        self._anchor_visible = anchor_visible
        self._login_count = login_count
        self._goto_error = goto_error
        self.goto_calls = []
        # Nếu không truyền `url` riêng, mặc định page.url sẽ khớp URL goto() gần nhất — tức là
        # "không bị redirect", giữ đúng behavior cũ (fallback vào probe text "Login") cho các
        # test hiện có không quan tâm tới redirect.
        self._url_override = url
        self.url = ""

    async def goto(self, url, wait_until=None):
        self.goto_calls.append(url)
        self.url = self._url_override if self._url_override is not None else url
        if self._goto_error:
            raise self._goto_error

    def get_by_role(self, role, name=None, exact=False):
        return _FakeLocator(visible=self._anchor_visible)

    def locator(self, selector):
        return _FakeLocator(visible=self._anchor_visible)

    def get_by_text(self, text, exact=False):
        return _FakeLocator(count=self._login_count)
```

Replace with:

```python
import unittest

from playwright.async_api import TimeoutError as PlaywrightTimeoutError

import browser_locator_canary as canary


class _FakeLocator:
    def __init__(self, visible=True, count=0, wait_for_error=None):
        self._visible = visible
        self._count = count
        self._wait_for_error = wait_for_error

    async def wait_for(self, state="visible", timeout=None):
        if self._wait_for_error:
            raise self._wait_for_error
        if not self._visible:
            raise PlaywrightTimeoutError("not visible")

    async def count(self):
        return self._count


class _FakePage:
    def __init__(self, anchor_visible=True, login_count=0, goto_error=None, url=None,
                 anchor_wait_for_error=None):
        self._anchor_visible = anchor_visible
        self._login_count = login_count
        self._goto_error = goto_error
        self._anchor_wait_for_error = anchor_wait_for_error
        self.goto_calls = []
        # Nếu không truyền `url` riêng, mặc định page.url sẽ khớp URL goto() gần nhất — tức là
        # "không bị redirect", giữ đúng behavior cũ (fallback vào probe text "Login") cho các
        # test hiện có không quan tâm tới redirect.
        self._url_override = url
        self.url = ""

    async def goto(self, url, wait_until=None):
        self.goto_calls.append(url)
        self.url = self._url_override if self._url_override is not None else url
        if self._goto_error:
            raise self._goto_error

    def get_by_role(self, role, name=None, exact=False):
        return _FakeLocator(visible=self._anchor_visible, wait_for_error=self._anchor_wait_for_error)

    def locator(self, selector):
        return _FakeLocator(visible=self._anchor_visible, wait_for_error=self._anchor_wait_for_error)

    def get_by_text(self, text, exact=False):
        return _FakeLocator(count=self._login_count)
```

Then find:

```python
    async def test_error_when_goto_raises(self):
        page = _FakePage(goto_error=RuntimeError("net::ERR_CONNECTION_REFUSED"))
        result = await canary._classify_module(page, _fake_module(), timeout_ms=10)
        self.assertEqual(result["status"], "error")
        self.assertIn("Lỗi điều hướng", result["detail"])
```

Replace with:

```python
    async def test_error_when_goto_raises(self):
        page = _FakePage(goto_error=RuntimeError("net::ERR_CONNECTION_REFUSED"))
        result = await canary._classify_module(page, _fake_module(), timeout_ms=10)
        self.assertEqual(result["status"], "error")
        self.assertIn("Lỗi điều hướng", result["detail"])

    async def test_error_when_anchor_check_raises_non_timeout_exception(self):
        page = _FakePage(anchor_visible=False, anchor_wait_for_error=RuntimeError("trang crash"))
        result = await canary._classify_module(page, _fake_module(), timeout_ms=10)
        self.assertEqual(result["status"], "error")
        self.assertIn("trang crash", result["detail"])
```

- [ ] **Step 2: Run tests to verify the new test fails**

```bash
cd apps/ce_workflow_agent && ../../.venv/bin/python -m unittest test_browser_locator_canary -v
```

Expected: `test_error_when_anchor_check_raises_non_timeout_exception` FAILS (currently returns
`status: "drift"`, not `"error"`) — all other existing tests still PASS (the fake now raises
`PlaywrightTimeoutError` instead of the builtin `TimeoutError` for the "not visible" case, which
the current, unfixed `_classify_module` still catches via its blanket `except Exception: pass`,
so those tests are unaffected by this step alone).

- [ ] **Step 3: Fix `_classify_module`**

In `apps/ce_workflow_agent/browser_locator_canary.py`, find:

```python
from playwright.async_api import async_playwright
```

Replace with:

```python
from playwright.async_api import async_playwright
from playwright.async_api import TimeoutError as PlaywrightTimeoutError
```

Then find:

```python
    try:
        await module["locate"](page).wait_for(state="visible", timeout=timeout_ms)
        return {
            "name": module["name"], "url": module["url"], "status": "ok",
            "detail": "", "elapsed_ms": _elapsed_ms(start),
        }
    except Exception:
        pass
```

Replace with:

```python
    try:
        await module["locate"](page).wait_for(state="visible", timeout=timeout_ms)
        return {
            "name": module["name"], "url": module["url"], "status": "ok",
            "detail": "", "elapsed_ms": _elapsed_ms(start),
        }
    except PlaywrightTimeoutError:
        pass
    except Exception as e:
        return {
            "name": module["name"], "url": module["url"], "status": "error",
            "detail": f"Lỗi khi kiểm tra anchor: {e}", "elapsed_ms": _elapsed_ms(start),
        }
```

- [ ] **Step 4: Run tests to verify they pass**

```bash
cd apps/ce_workflow_agent && ../../.venv/bin/python -m unittest test_browser_locator_canary -v
```

Expected: all tests PASS (including the new one).

#### Fix 6b: disable the run button while running

- [ ] **Step 5: Write the failing test**

In `apps/ce_workflow_agent/test_locator_canary_template.py`, find:

```python
    def test_nav_has_locator_canary_link(self):
        base = (APP_DIR / "templates" / "base.html").read_text(encoding="utf-8")
        self.assertIn('href="/tools/locator-canary"', base)
        self.assertIn("locator-canary", base)


if __name__ == "__main__":
    unittest.main()
```

Replace with:

```python
    def test_nav_has_locator_canary_link(self):
        base = (APP_DIR / "templates" / "base.html").read_text(encoding="utf-8")
        self.assertIn('href="/tools/locator-canary"', base)
        self.assertIn("locator-canary", base)

    def test_run_button_disabled_while_running(self):
        template = (APP_DIR / "templates" / "locator_canary.html").read_text(encoding="utf-8")
        self.assertIn("runBtn.disabled = true", template)
        self.assertIn("runBtn.disabled = false", template)

    def test_results_escape_html_before_interpolation(self):
        template = (APP_DIR / "templates" / "locator_canary.html").read_text(encoding="utf-8")
        self.assertIn("function escapeHtml(", template)
        self.assertIn("escapeHtml(r.detail", template)


if __name__ == "__main__":
    unittest.main()
```

- [ ] **Step 6: Run test to verify it fails**

```bash
cd apps/ce_workflow_agent && ../../.venv/bin/python -m unittest test_locator_canary_template -v
```

Expected: the 2 new tests FAIL.

- [ ] **Step 7: Add the button-disable and HTML-escape fixes to the template**

In `apps/ce_workflow_agent/templates/locator_canary.html`, find:

```javascript
function canaryStatusBadge(status) {
  const map = {
    ok: ['✅ OK', 'var(--success-soft)', 'var(--success)'],
    drift: ['❌ Drift', 'var(--danger-soft)', 'var(--danger)'],
    not_logged_in: ['⚠️ Chưa đăng nhập', 'var(--border)', 'var(--muted)'],
    error: ['❌ Lỗi', 'var(--danger-soft)', 'var(--danger)'],
  };
  const [text, bg, color] = map[status] || ['? Không rõ', 'var(--border)', 'var(--muted)'];
  return `<span class="tc-status" style="font-size:12px; font-weight:700; padding:4px 10px; border-radius:999px; background:${bg}; color:${color}; white-space:nowrap">${text}</span>`;
}
```

Replace with:

```javascript
function canaryStatusBadge(status) {
  const map = {
    ok: ['✅ OK', 'var(--success-soft)', 'var(--success)'],
    drift: ['❌ Drift', 'var(--danger-soft)', 'var(--danger)'],
    not_logged_in: ['⚠️ Chưa đăng nhập', 'var(--border)', 'var(--muted)'],
    error: ['❌ Lỗi', 'var(--danger-soft)', 'var(--danger)'],
  };
  const [text, bg, color] = map[status] || ['? Không rõ', 'var(--border)', 'var(--muted)'];
  return `<span class="tc-status" style="font-size:12px; font-weight:700; padding:4px 10px; border-radius:999px; background:${bg}; color:${color}; white-space:nowrap">${text}</span>`;
}

function escapeHtml(str) {
  const div = document.createElement('div');
  div.textContent = str == null ? '' : String(str);
  return div.innerHTML;
}
```

Then find:

```javascript
async function runLocatorCanary() {
  const loadingHandle = startCanaryLoading();
  try {
    const res = await fetch('/tools/locator-canary/run', {
      method: 'POST',
      signal: loadingHandle?.signal,
    });
    let data;
    try {
      data = await res.json();
    } catch (parseErr) {
      throw new Error('HTTP ' + res.status);
    }
    if (!res.ok) throw new Error(data.detail || ('HTTP ' + res.status));

    const messageEl = document.getElementById('locator-canary-collapsed-message');
    if (data.collapsed) {
      messageEl.textContent = data.message;
      messageEl.style.display = 'block';
    } else {
      messageEl.style.display = 'none';
    }

    const tbody = document.getElementById('locator-canary-results-body');
    tbody.innerHTML = data.results.map(r => `
      <tr>
        <td style="padding:6px 8px;">${r.name}</td>
        <td style="padding:6px 8px;">${r.url}</td>
        <td style="padding:6px 8px;">${canaryStatusBadge(r.status)}</td>
        <td style="padding:6px 8px;">${r.detail || ''}</td>
        <td style="padding:6px 8px;">${r.elapsed_ms}</td>
      </tr>
    `).join('');
  } catch (e) {
    if (e.name !== 'AbortError') {
      alert('Lỗi khi chạy kiểm tra: ' + e.message);
    }
  } finally {
    finishCanaryLoading(loadingHandle);
  }
}
```

Replace with:

```javascript
async function runLocatorCanary() {
  const runBtn = document.getElementById('locator-canary-run-btn');
  runBtn.disabled = true;
  const loadingHandle = startCanaryLoading();
  try {
    const res = await fetch('/tools/locator-canary/run', {
      method: 'POST',
      signal: loadingHandle?.signal,
    });
    let data;
    try {
      data = await res.json();
    } catch (parseErr) {
      throw new Error('HTTP ' + res.status);
    }
    if (!res.ok) throw new Error(data.detail || ('HTTP ' + res.status));

    const messageEl = document.getElementById('locator-canary-collapsed-message');
    if (data.collapsed) {
      messageEl.textContent = data.message;
      messageEl.style.display = 'block';
    } else {
      messageEl.style.display = 'none';
    }

    const tbody = document.getElementById('locator-canary-results-body');
    tbody.innerHTML = data.results.map(r => `
      <tr>
        <td style="padding:6px 8px;">${escapeHtml(r.name)}</td>
        <td style="padding:6px 8px;">${escapeHtml(r.url)}</td>
        <td style="padding:6px 8px;">${canaryStatusBadge(r.status)}</td>
        <td style="padding:6px 8px;">${escapeHtml(r.detail || '')}</td>
        <td style="padding:6px 8px;">${r.elapsed_ms}</td>
      </tr>
    `).join('');
  } catch (e) {
    if (e.name !== 'AbortError') {
      alert('Lỗi khi chạy kiểm tra: ' + e.message);
    }
  } finally {
    finishCanaryLoading(loadingHandle);
    runBtn.disabled = false;
  }
}
```

- [ ] **Step 8: Run tests to verify they pass**

```bash
cd apps/ce_workflow_agent && ../../.venv/bin/python -m unittest test_locator_canary_template -v
```

Expected: all tests PASS.

- [ ] **Step 9: Compile-check, run full suite, and commit**

```bash
.venv/bin/python -m compileall -q apps/ce_workflow_agent
.venv/bin/python -m unittest discover -s apps/ce_workflow_agent -p 'test_*.py'
git diff --check
git add apps/ce_workflow_agent/browser_locator_canary.py apps/ce_workflow_agent/test_browser_locator_canary.py \
        apps/ce_workflow_agent/templates/locator_canary.html apps/ce_workflow_agent/test_locator_canary_template.py
git commit -m "Locator canary: distinguish timeout from error, disable run button while running, escape HTML"
```

---

### Task 7: Normalize the staleness badge's displayed date

**Files:**
- Modify: `apps/ce_workflow_agent/app.py`
- Modify: `apps/ce_workflow_agent/test_regression_staleness.py`

**Interfaces:**
- `_regression_case_staleness(tc)`'s return shape is unchanged (`{"verified", "days_since", "stale"}` or `None`) — only the `"verified"` value's format changes (always canonical `YYYY-MM-DD` now, regardless of input format).

- [ ] **Step 1: Write the failing test**

In `apps/ce_workflow_agent/test_regression_staleness.py`, find:

```python
    def test_not_stale_at_exactly_60_days(self):
        verified = (date.today() - timedelta(days=60)).isoformat()
        tc = {"id": "TC-01", "automated": True, "verified": verified}
        result = webapp._regression_case_staleness(tc)
        self.assertEqual(result["days_since"], 60)
        self.assertFalse(result["stale"])
```

Replace with:

```python
    def test_not_stale_at_exactly_60_days(self):
        verified = (date.today() - timedelta(days=60)).isoformat()
        tc = {"id": "TC-01", "automated": True, "verified": verified}
        result = webapp._regression_case_staleness(tc)
        self.assertEqual(result["days_since"], 60)
        self.assertFalse(result["stale"])

    def test_verified_date_normalized_to_canonical_iso_format(self):
        verified_date = date.today() - timedelta(days=10)
        non_canonical = verified_date.strftime("%Y%m%d")  # vd "20260801", không có gạch ngang
        tc = {"id": "TC-01", "automated": True, "verified": non_canonical}
        result = webapp._regression_case_staleness(tc)
        self.assertEqual(result["verified"], verified_date.isoformat())
```

- [ ] **Step 2: Run tests to verify the new test fails**

```bash
cd apps/ce_workflow_agent && ../../.venv/bin/python -m unittest test_regression_staleness -v
```

Expected: `test_verified_date_normalized_to_canonical_iso_format` FAILS — `result["verified"]`
currently equals the raw non-canonical input, not the canonical form.

- [ ] **Step 3: Fix `_regression_case_staleness`**

In `apps/ce_workflow_agent/app.py`, find:

```python
def _regression_case_staleness(tc):
    verified = tc.get("verified")
    if not tc.get("automated") or not verified:
        return None
    try:
        verified_date = date.fromisoformat(verified)
        days_since = (date.today() - verified_date).days
    except ValueError:
        return None  # ngày khai tay sai định dạng — không hiện badge, không làm sập cả trang feature
    return {
        "verified": verified,
        "days_since": days_since,
        "stale": days_since > REGRESSION_STALENESS_DAYS,
    }
```

Replace with:

```python
def _regression_case_staleness(tc):
    verified = tc.get("verified")
    if not tc.get("automated") or not verified:
        return None
    try:
        verified_date = date.fromisoformat(verified)
        days_since = (date.today() - verified_date).days
    except ValueError:
        return None  # ngày khai tay sai định dạng — không hiện badge, không làm sập cả trang feature
    return {
        "verified": verified_date.isoformat(),
        "days_since": days_since,
        "stale": days_since > REGRESSION_STALENESS_DAYS,
    }
```

- [ ] **Step 4: Run tests to verify they pass**

```bash
cd apps/ce_workflow_agent && ../../.venv/bin/python -m unittest test_regression_staleness -v
```

Expected: all tests PASS.

- [ ] **Step 5: Compile-check, run full suite, and commit**

```bash
.venv/bin/python -m compileall -q apps/ce_workflow_agent
.venv/bin/python -m unittest discover -s apps/ce_workflow_agent -p 'test_*.py'
git add apps/ce_workflow_agent/app.py apps/ce_workflow_agent/test_regression_staleness.py
git commit -m "Normalize the staleness badge's displayed verified date to canonical ISO format"
```

## Self-Review Notes (completed during planning)

- **Spec coverage**: all 7 fixes from the spec have a task each; the "Explicitly not doing" items
  (raw `alert()`, future-dated `"verified"`) have no task, correctly.
- **Placeholder scan**: no TBD/TODO; every step shows literal before/after code.
- **Type consistency**: `make_session(name)`'s returned object shape (Task 1) matches exactly
  what the 4 modules' own `_Session` already exposed — verified by reading each module's actual
  current file content during planning, not assumed from the spec's illustrative code.
- **A real bug caught during planning, not in the original spec**: the spec's Task 6a
  description didn't specify that the existing test double's `_FakeLocator.wait_for` raises
  Python's *builtin* `TimeoutError`, not `playwright.async_api.TimeoutError`. If the real code
  were changed to catch specifically the Playwright exception while the fake kept raising the
  builtin one, every existing "anchor not visible" test would silently break (misclassified as
  `"error"` instead of continuing to the login/drift check). Task 6's Step 1 updates the fake to
  raise the real Playwright exception class, keeping the fake test double honest about what real
  Playwright actually raises.
