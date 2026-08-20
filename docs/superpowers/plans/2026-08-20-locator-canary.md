# Locator Canary Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add an on-demand "Locator Canary" tool to the CE Agent web app that checks whether each of the 5 CS Tool action modules' known post-login anchor element still resolves, reporting drift early without ever touching a real regression case or auto-fixing anything.

**Architecture:** A new Playwright-driving module launches its own isolated headless Chromium (never `browser_shared_session.py`'s shared one), navigates to each of the 5 modules' CS Tool URL, and classifies each as `ok`/`not_logged_in`/`drift`/`error`. A new route pair in `app.py` exposes this as a button-triggered check; a new template renders the results using this app's existing loading-spinner and status-badge conventions.

**Tech Stack:** Python stdlib, Playwright `async_api`, FastAPI, Jinja2, `unittest.IsolatedAsyncioTestCase` with fake Playwright doubles (same technique as `test_browser_trace.py`).

**Spec:** `docs/superpowers/specs/2026-08-20-locator-canary-design.md` (English, authoritative) / `.vi.md` (Vietnamese).

**Deliberate naming deviation from the spec:** the spec calls the new module `service_locator_canary.py`. Repo research during planning found that **every** existing `service_*.py` file in this app is synchronous — none drive Playwright — while all Playwright-driving code lives in `browser_*.py` files and is `async`. Since this module's whole job is driving Playwright (inherently async), it is named `browser_locator_canary.py` instead, matching the established `browser_*.py` convention rather than introducing the first async file under the `service_*.py` name. No other part of the spec changes.

## Global Constraints

- No auto-fix, no AI-driven locator repair — this tool only classifies and reports.
- Uses its own isolated headless Chromium instance — never `browser_shared_session.py`'s `shared_browser` singleton, so it never contends for the one shared window/tab a real in-flight regression flow might be using.
- Reads `browser_shared_session.STATE_PATH` (the single existing `.playwright_outapp_state.json` path constant) read-only — never writes to it.
- Covers exactly 5 action modules: `browser_outapp.py`, `browser_userquery.py`, `browser_tpe.py`, `browser_freeze.py`, `browser_recovery.py`. `browser_shared_session.py` itself is not part of this check.
- On-demand only (button click) — no scheduling/cron, no historical storage of past runs.
- If all 5 modules come back `not_logged_in`, collapse into one top-level message instead of 5 separate warnings.

---

### Task 1: `browser_locator_canary.py` — classification logic + unit tests

**Files:**
- Create: `apps/ce_workflow_agent/browser_locator_canary.py`
- Create: `apps/ce_workflow_agent/test_browser_locator_canary.py`

**Interfaces:**
- Produces (used by Task 3's route wiring):
  - `async def run_all_checks() -> dict` — returns `{"collapsed": bool, "message": str | None, "results": list[dict]}`, where each result dict is `{"name": str, "url": str, "status": "ok"|"not_logged_in"|"drift"|"error", "detail": str, "elapsed_ms": int}`.

- [ ] **Step 1: Write the failing tests**

Create `apps/ce_workflow_agent/test_browser_locator_canary.py`:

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
    def __init__(self, anchor_visible=True, login_count=0, goto_error=None):
        self._anchor_visible = anchor_visible
        self._login_count = login_count
        self._goto_error = goto_error
        self.goto_calls = []

    async def goto(self, url, wait_until=None):
        self.goto_calls.append(url)
        if self._goto_error:
            raise self._goto_error

    def get_by_role(self, role, name=None, exact=False):
        return _FakeLocator(visible=self._anchor_visible)

    def locator(self, selector):
        return _FakeLocator(visible=self._anchor_visible)

    def get_by_text(self, text, exact=False):
        return _FakeLocator(count=self._login_count)


def _fake_module(locate=None):
    return {
        "name": "x", "url": "https://example.test/x", "anchor_description": "nút X",
        "locate": locate or (lambda page: page.get_by_role("button", name="X")),
    }


class ClassifyModuleTest(unittest.IsolatedAsyncioTestCase):
    async def test_ok_when_anchor_visible(self):
        page = _FakePage(anchor_visible=True)
        result = await canary._classify_module(page, _fake_module(), timeout_ms=10)
        self.assertEqual(result["status"], "ok")
        self.assertEqual(result["name"], "x")
        self.assertEqual(result["url"], "https://example.test/x")
        self.assertEqual(page.goto_calls, ["https://example.test/x"])

    async def test_not_logged_in_when_anchor_missing_and_login_present(self):
        page = _FakePage(anchor_visible=False, login_count=1)
        result = await canary._classify_module(page, _fake_module(), timeout_ms=10)
        self.assertEqual(result["status"], "not_logged_in")

    async def test_drift_when_anchor_missing_and_no_login_indicator(self):
        page = _FakePage(anchor_visible=False, login_count=0)
        result = await canary._classify_module(page, _fake_module(), timeout_ms=10)
        self.assertEqual(result["status"], "drift")
        self.assertIn("nút X", result["detail"])

    async def test_error_when_goto_raises(self):
        page = _FakePage(goto_error=RuntimeError("net::ERR_CONNECTION_REFUSED"))
        result = await canary._classify_module(page, _fake_module(), timeout_ms=10)
        self.assertEqual(result["status"], "error")
        self.assertIn("Lỗi điều hướng", result["detail"])

    async def test_locate_uses_css_locator_when_module_specifies_it(self):
        page = _FakePage(anchor_visible=True)
        module = _fake_module(locate=lambda p: p.locator('[id="type"]'))
        result = await canary._classify_module(page, module, timeout_ms=10)
        self.assertEqual(result["status"], "ok")


class BuildResponseTest(unittest.TestCase):
    def test_collapses_when_all_five_not_logged_in(self):
        results = [{"name": n, "status": "not_logged_in"} for n in
                   ["outapp", "userquery", "tpe", "freeze", "recovery"]]
        response = canary._build_response(results)
        self.assertTrue(response["collapsed"])
        self.assertIn("Chưa đăng nhập", response["message"])
        self.assertEqual(response["results"], results)

    def test_does_not_collapse_on_mixed_statuses(self):
        results = [{"name": "outapp", "status": "ok"},
                   {"name": "userquery", "status": "not_logged_in"}]
        response = canary._build_response(results)
        self.assertFalse(response["collapsed"])
        self.assertIsNone(response["message"])
        self.assertEqual(response["results"], results)

    def test_does_not_collapse_on_empty_results(self):
        response = canary._build_response([])
        self.assertFalse(response["collapsed"])


class ModulesTableTest(unittest.TestCase):
    def test_covers_exactly_the_5_action_modules(self):
        names = [m["name"] for m in canary.MODULES]
        self.assertEqual(sorted(names), ["freeze", "outapp", "recovery", "tpe", "userquery"])

    def test_each_module_url_is_a_non_empty_string(self):
        for module in canary.MODULES:
            self.assertIsInstance(module["url"], str)
            self.assertTrue(module["url"])


if __name__ == "__main__":
    unittest.main()
```

- [ ] **Step 2: Run tests to verify they fail**

```bash
cd apps/ce_workflow_agent && ../../.venv/bin/python -m unittest test_browser_locator_canary -v
```

Expected: FAIL / ModuleNotFoundError — `browser_locator_canary` doesn't exist yet.

- [ ] **Step 3: Write the implementation**

Create `apps/ce_workflow_agent/browser_locator_canary.py`:

```python
"""Locator canary — kiểm tra ĐỘC LẬP xem 5 trang CS Tool chính (mỗi trang 1 module
browser_*.py dùng) còn hiển thị đúng "mỏ neo" (nút/field) mà module đó mong đợi sau khi đăng
nhập hay không. KHÔNG chạy bất kỳ hành động nghiệp vụ thật nào (không tạo ticket, không submit)
— chỉ goto() rồi kiểm tra 1 locator. KHÔNG tự sửa selector — chỉ báo cáo trạng thái
ok/not_logged_in/drift/error cho người bảo trì browser_*.py tự quyết định. Dùng 1 Chromium
headless RIÊNG (không qua browser_shared_session.py) để không tranh chấp cửa sổ/tab đang dùng
cho regression case thật đang chạy dở.

Xem spec: docs/superpowers/specs/2026-08-20-locator-canary-design.md
"""

import time

from playwright.async_api import async_playwright

import browser_shared_session
import browser_outapp
import browser_userquery
import browser_tpe
import browser_freeze
import browser_recovery

TIMEOUT_MS = 8000

# Mỗi anchor mirror lại (qua đọc code, không import trực tiếp) đúng locator mà
# _ensure_logged_in() của module đó chờ sau login — nếu anchor thật của 1 module đổi, bảng này
# cần cập nhật đúng 1 dòng tương ứng.
MODULES = [
    {
        "name": "outapp",
        "url": browser_outapp.OUTAPP_TICKET_CS_URL,
        "anchor_description": "nút 'Tạo Link'",
        "locate": lambda page: page.get_by_role("button", name="Tạo Link"),
    },
    {
        "name": "userquery",
        "url": browser_userquery.USER_QUERY_CS_URL,
        "anchor_description": "field '#type'",
        "locate": lambda page: page.locator('[id="type"]'),
    },
    {
        "name": "tpe",
        "url": browser_tpe.TPE_CS_URL,
        "anchor_description": "nút 'Tìm kiếm'",
        "locate": lambda page: page.get_by_role("button", name="Tìm kiếm", exact=True),
    },
    {
        "name": "freeze",
        "url": browser_freeze.FREEZE_BALANCE_CS_URL,
        "anchor_description": "nút 'Tạo yêu cầu'",
        "locate": lambda page: page.get_by_role("button", name="Tạo yêu cầu"),
    },
    {
        "name": "recovery",
        "url": browser_recovery.MONEY_RECOVERY_CS_URL,
        "anchor_description": "nút 'Tạo yêu cầu'",
        "locate": lambda page: page.get_by_role("button", name="Tạo yêu cầu", exact=True),
    },
]


def _elapsed_ms(start):
    return int((time.monotonic() - start) * 1000)


async def _classify_module(page, module, timeout_ms=TIMEOUT_MS):
    start = time.monotonic()
    try:
        await page.goto(module["url"], wait_until="domcontentloaded")
    except Exception as e:
        return {
            "name": module["name"], "url": module["url"], "status": "error",
            "detail": f"Lỗi điều hướng: {e}", "elapsed_ms": _elapsed_ms(start),
        }

    try:
        await module["locate"](page).wait_for(state="visible", timeout=timeout_ms)
        return {
            "name": module["name"], "url": module["url"], "status": "ok",
            "detail": "", "elapsed_ms": _elapsed_ms(start),
        }
    except Exception:
        pass

    try:
        login_count = await page.get_by_text("Login", exact=False).count()
    except Exception:
        login_count = 0

    if login_count > 0:
        return {
            "name": module["name"], "url": module["url"], "status": "not_logged_in",
            "detail": "Chưa đăng nhập.", "elapsed_ms": _elapsed_ms(start),
        }

    return {
        "name": module["name"], "url": module["url"], "status": "drift",
        "detail": f"Không tìm thấy {module['anchor_description']} — UI có thể đã đổi.",
        "elapsed_ms": _elapsed_ms(start),
    }


def _build_response(results):
    if results and all(r["status"] == "not_logged_in" for r in results):
        return {
            "collapsed": True,
            "message": (
                "Chưa đăng nhập trên session đã lưu — chạy 1 regression case thật trước để "
                "làm mới session, rồi thử lại."
            ),
            "results": results,
        }
    return {"collapsed": False, "message": None, "results": results}


async def run_all_checks():
    """Mở 1 Chromium headless riêng, kiểm tra tuần tự cả 5 module, đóng lại, trả kết quả. KHÔNG
    dùng browser_shared_session.py — tránh tranh chấp cửa sổ/tab với regression case thật đang
    chạy dở."""
    async with async_playwright() as pw:
        browser = await pw.chromium.launch(headless=True)
        storage_state = (
            str(browser_shared_session.STATE_PATH)
            if browser_shared_session.STATE_PATH.exists() else None
        )
        context = await browser.new_context(storage_state=storage_state, no_viewport=True)
        page = await context.new_page()
        results = [await _classify_module(page, module) for module in MODULES]
        await browser.close()

    return _build_response(results)
```

- [ ] **Step 4: Run tests to verify they pass**

```bash
cd apps/ce_workflow_agent && ../../.venv/bin/python -m unittest test_browser_locator_canary -v
```

Expected: all tests PASS.

- [ ] **Step 5: Compile-check and commit**

```bash
.venv/bin/python -m compileall -q apps/ce_workflow_agent
git add apps/ce_workflow_agent/browser_locator_canary.py apps/ce_workflow_agent/test_browser_locator_canary.py
git commit -m "Add browser_locator_canary.py classification logic with unit tests"
```

---

### Task 2: `templates/locator_canary.html` + nav entry in `base.html`

**Files:**
- Create: `apps/ce_workflow_agent/templates/locator_canary.html`
- Modify: `apps/ce_workflow_agent/templates/base.html`
- Test: `apps/ce_workflow_agent/test_locator_canary_template.py`

**Interfaces:**
- Consumes: `POST /tools/locator-canary/run` (wired in Task 3 — this template's JS calls that URL by string literal; the route doesn't need to exist yet for this task's own test to pass, since the test only checks the template's static content, not a live request).
- Produces: a `data-loading-container-id="locator-canary-section"` region and a `runLocatorCanary()` JS function, referenced by nothing else in this task (Task 3 relies only on the route existing, not on calling into this JS).

- [ ] **Step 1: Write the failing test**

Create `apps/ce_workflow_agent/test_locator_canary_template.py`:

```python
import unittest
from pathlib import Path

APP_DIR = Path(__file__).resolve().parent


class LocatorCanaryTemplateTest(unittest.TestCase):
    def test_template_has_run_button_and_results_table(self):
        template = (APP_DIR / "templates" / "locator_canary.html").read_text(encoding="utf-8")
        self.assertIn('{% extends "base.html" %}', template)
        self.assertIn("/tools/locator-canary/run", template)
        self.assertIn('id="locator-canary-results-body"', template)
        self.assertIn('id="locator-canary-collapsed-message"', template)
        self.assertIn("CELoading", template)

    def test_nav_has_locator_canary_link(self):
        base = (APP_DIR / "templates" / "base.html").read_text(encoding="utf-8")
        self.assertIn('href="/tools/locator-canary"', base)
        self.assertIn("locator-canary", base)


if __name__ == "__main__":
    unittest.main()
```

- [ ] **Step 2: Run test to verify it fails**

```bash
cd apps/ce_workflow_agent && ../../.venv/bin/python -m unittest test_locator_canary_template -v
```

Expected: FAIL — `templates/locator_canary.html` doesn't exist yet, and `base.html` has no locator-canary link yet.

- [ ] **Step 3: Create the template**

Create `apps/ce_workflow_agent/templates/locator_canary.html`:

```html
{% extends "base.html" %}
{% block title %}Locator Canary — CE Agent{% endblock %}
{% block content %}
<div class="notes-heading">
  <div>
    <h1>Locator Canary</h1>
    <p class="muted">Kiểm tra độc lập xem 5 trang CS Tool chính còn hiển thị đúng anchor mà mỗi
      module automation mong đợi hay không — không ảnh hưởng tới regression case thật, không tự
      sửa selector.</p>
  </div>
</div>

<div class="card" id="locator-canary-section">
  <button class="btn" id="locator-canary-run-btn" type="button" onclick="runLocatorCanary()">▶ Chạy kiểm tra</button>
  <p id="locator-canary-collapsed-message" class="muted" style="display:none; margin-top:12px;"></p>
  <table style="margin-top:16px; width:100%; border-collapse:collapse;">
    <thead>
      <tr style="text-align:left; border-bottom:1px solid var(--border);">
        <th style="padding:6px 8px;">Module</th>
        <th style="padding:6px 8px;">URL</th>
        <th style="padding:6px 8px;">Trạng thái</th>
        <th style="padding:6px 8px;">Chi tiết</th>
        <th style="padding:6px 8px;">Thời gian (ms)</th>
      </tr>
    </thead>
    <tbody id="locator-canary-results-body">
      <tr><td colspan="5" class="muted" style="padding:6px 8px;">Chưa chạy lần nào.</td></tr>
    </tbody>
  </table>
</div>

<script>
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

function startCanaryLoading() {
  return window.CELoading?.start({
    containerId: 'locator-canary-section',
    message: 'Đang kiểm tra 5 trang CS Tool…',
    cancelLabel: 'Hủy kiểm tra',
  });
}
function finishCanaryLoading(handle) {
  window.CELoading?.finish(handle);
}

async function runLocatorCanary() {
  const loadingHandle = startCanaryLoading();
  try {
    const res = await fetch('/tools/locator-canary/run', {
      method: 'POST',
      signal: loadingHandle?.signal,
    });
    const data = await res.json();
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
</script>
{% endblock %}
```

- [ ] **Step 4: Add the nav entry**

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
          <a href="/tools/locator-canary" class="{{ 'active' if section == 'locator-canary' }}"
             data-loading-link data-loading-message="Đang mở Locator Canary…">
            <svg class="nav-icon" viewBox="0 0 20 20" fill="none"><path d="M10 3.5c-3.5 0-6.5 2.6-7.5 6.5 1 3.9 4 6.5 7.5 6.5s6.5-2.6 7.5-6.5c-1-3.9-4-6.5-7.5-6.5Z" stroke="currentColor" stroke-width="1.4" stroke-linejoin="round"/><circle cx="10" cy="10" r="2.3" stroke="currentColor" stroke-width="1.4"/></svg>
            Locator Canary
          </a>
        </div>
```

- [ ] **Step 5: Run test to verify it passes**

```bash
cd apps/ce_workflow_agent && ../../.venv/bin/python -m unittest test_locator_canary_template -v
```

Expected: PASS.

- [ ] **Step 6: Run the full test suite and commit**

```bash
.venv/bin/python -m unittest discover -s apps/ce_workflow_agent -p 'test_*.py'
git add apps/ce_workflow_agent/templates/locator_canary.html apps/ce_workflow_agent/templates/base.html apps/ce_workflow_agent/test_locator_canary_template.py
git commit -m "Add Locator Canary template and nav entry"
```

---

### Task 3: Wire the route pair in `app.py`

**Files:**
- Modify: `apps/ce_workflow_agent/app.py`
- Test: `apps/ce_workflow_agent/test_locator_canary_route.py`

**Interfaces:**
- Consumes: `browser_locator_canary.run_all_checks()` (Task 1), `templates/locator_canary.html` (Task 2).

- [ ] **Step 1: Write the failing test**

Create `apps/ce_workflow_agent/test_locator_canary_route.py` (mirrors the existing `test_notes_route.py` pattern — call the route handler function directly, no HTTP client needed):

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


class LocatorCanaryRouteTest(unittest.IsolatedAsyncioTestCase):
    async def test_run_route_returns_canary_result(self):
        fake_result = {
            "collapsed": False, "message": None,
            "results": [{"name": "tpe", "url": "https://x", "status": "ok",
                         "detail": "", "elapsed_ms": 120}],
        }
        with patch.object(webapp.canary, "run_all_checks", return_value=fake_result) as run_all_checks:
            response = await webapp.locator_canary_run(user="qe")
        self.assertEqual(response, fake_result)
        run_all_checks.assert_called_once()

    async def test_page_route_renders_template_with_section(self):
        request = _RequestStub()
        response = await webapp.locator_canary_page(request, user="qe")
        self.assertEqual(response.template.name, "locator_canary.html")
        self.assertEqual(response.context["section"], "locator-canary")


if __name__ == "__main__":
    unittest.main()
```

- [ ] **Step 2: Run test to verify it fails**

```bash
cd apps/ce_workflow_agent && ../../.venv/bin/python -m unittest test_locator_canary_route -v
```

Expected: FAIL — `webapp.canary` and `webapp.locator_canary_run`/`webapp.locator_canary_page` don't exist yet.

- [ ] **Step 3: Add the import**

In `apps/ce_workflow_agent/app.py`, find:

```python
import browser_tpe as btpesvc
```

Replace with:

```python
import browser_tpe as btpesvc
import browser_locator_canary as canary
```

- [ ] **Step 4: Add the two routes**

Find:

```python
@app.get("/data-test")
async def data_test_page(request: Request, user: str = Depends(require_login)):
```

Replace with:

```python
@app.get("/tools/locator-canary")
async def locator_canary_page(request: Request, user: str = Depends(require_login)):
    """Trang Locator Canary (nhóm Tools) — kiểm tra độc lập xem 5 trang CS Tool chính còn hiển
    thị đúng anchor mà mỗi module browser_*.py mong đợi hay không. Không ảnh hưởng tới bất kỳ
    regression case thật nào, không tự sửa selector — chỉ báo cáo. Xem
    docs/superpowers/specs/2026-08-20-locator-canary-design.md."""
    return render(request, "locator_canary.html", section="locator-canary")


@app.post("/tools/locator-canary/run")
async def locator_canary_run(user: str = Depends(require_login)):
    return await canary.run_all_checks()


@app.get("/data-test")
async def data_test_page(request: Request, user: str = Depends(require_login)):
```

- [ ] **Step 5: Run test to verify it passes**

```bash
cd apps/ce_workflow_agent && ../../.venv/bin/python -m unittest test_locator_canary_route -v
```

Expected: PASS.

- [ ] **Step 6: Run the full test suite**

```bash
.venv/bin/python -m unittest discover -s apps/ce_workflow_agent -p 'test_*.py'
```

Expected: all tests pass (including Tasks 1-2's tests and the pre-existing suite).

- [ ] **Step 7: Compile-check and commit**

```bash
.venv/bin/python -m compileall -q apps/ce_workflow_agent
git diff --check
git add apps/ce_workflow_agent/app.py apps/ce_workflow_agent/test_locator_canary_route.py
git commit -m "Wire /tools/locator-canary routes into app.py"
```

- [ ] **Step 8: Manual verification (required — no live browser/CS Tool access for the assistant)**

Start the web app (`.venv/bin/uvicorn app:app --host 0.0.0.0 --port 8800 --app-dir apps/ce_workflow_agent`), log in, open "Locator Canary" from the Tools nav group, click "Chạy kiểm tra", and confirm:
- All 5 rows appear with a status, and (assuming the operator is logged in to CS Tool via the shared `storage_state`) all 5 report `✅ OK`.
- The check completes in well under a minute and does not open any visible Chromium window (it's headless) or disturb any other in-flight regression flow.
- If the saved session is expired, confirm the collapsed "Chưa đăng nhập" message appears instead of 5 individual warnings.

## Self-Review Notes (completed during planning)

- **Spec coverage**: isolated headless Chromium (Task 1), read-only `STATE_PATH` reuse (Task 1), 5-module coverage with per-module classification (Task 1), collapse-on-all-not-logged-in (Task 1), on-demand button trigger with no scheduling/persistence (Tasks 2-3), loading-UI and badge convention reuse (Task 2) — all covered.
- **Placeholder scan**: no TBD/TODO; every step shows literal code.
- **Type consistency**: `run_all_checks()`'s return shape (`{"collapsed", "message", "results"}`) defined in Task 1 is consumed identically by Task 3's route and Task 2's (pre-written, ahead of Task 3) template JS — verified the field names (`collapsed`, `message`, `results`, and each result's `name`/`url`/`status`/`detail`/`elapsed_ms`) match exactly across all three tasks.
- **Naming deviation**: flagged at the top of this plan — `service_locator_canary.py` (spec) → `browser_locator_canary.py` (this plan), justified by the all-`service_*.py`-are-sync finding during planning research.
