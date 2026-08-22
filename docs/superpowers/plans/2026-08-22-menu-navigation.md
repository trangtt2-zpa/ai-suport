# Menu-Click Navigation Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Replace the hardcoded deep-link `page.goto()` at the entry point of each of the 5
`browser_*.py` modules' `_ensure_logged_in()` with real menu clicks from the CS Tool root page,
matching how a human operator actually navigates.

**Architecture:** Each module gets a new small module-local async helper
`_navigate_to_<feature>(page)` holding that module's verified click sequence. `_ensure_logged_in()`
swaps `goto(<FEATURE_DEEP_LINK>)` for `goto(CS_ROOT_URL)` followed by a call to that helper, in
both the fast-path check and the retry loop. No shared abstraction between modules — each keeps
its own helper, matching this codebase's existing style of independent-but-parallel modules.

**Tech Stack:** Playwright `async_api` (already in use), Python stdlib only otherwise.

## Global Constraints

- Scope is ONLY the entry-point navigation inside each module's `_ensure_logged_in()`. Internal
  `page.goto()` calls elsewhere in a module (mid-action refresh/search) are OUT OF SCOPE — do not
  touch them.
- Every click added MUST use `exact=True`. Verified live 2026-08-22: `"Phong toả & Thu hồi"` is a
  group whose header text contains the substring `"Thu hồi"` — a non-exact `text=Thu hồi` locator
  matches the group header instead of the leaf item and produces zero navigation.
- No new automated tests are needed or expected — none of these functions are unit-testable
  without a real browser, matching the existing untested state of all 5 modules'
  `_ensure_logged_in()`.
- Every task must end green on:
  - `.venv/bin/python -m compileall -q apps/ce_workflow_agent`
  - `.venv/bin/python -m unittest discover -s apps/ce_workflow_agent -p 'test_*.py'`
  - `git diff --check`
- **Known, accepted gap** (documented in the spec, must be repeated in each task's commit/PR
  description, not silently dropped): the click sequences were verified live only against the
  **already-logged-in** case. The **post-login retry branch** (clicking through the menu again
  after a fresh SSO login redirects to root) could not be verified without deliberately
  invalidating the current valid session — someone must confirm that branch the next time the
  SSO session expires naturally (~daily) and one of these modules runs.
- Repo root for all commands below: `/Users/lap15188/Documents/ai-suport`.

---

## Task 1: `browser_userquery.py`

**Files:**
- Modify: `apps/ce_workflow_agent/browser_userquery.py:40-83` (the `_ensure_logged_in` function)

**Interfaces:**
- Produces: `_navigate_to_user_query(page)` — module-local, no other task depends on its name
  (each module's helper is independent).

- [ ] **Step 1: Replace `_ensure_logged_in`**

Current code (`apps/ce_workflow_agent/browser_userquery.py:40-83`):

```python
async def _ensure_logged_in(page):
    """Điều hướng tới trang Thông tin tài khoản; nếu session hết hạn thì lái qua Login +
    account picker. QUAN TRỌNG (verify thật 2026-07-31): sau khi login xong, trang redirect về
    URL GỐC CS Tool (`.../v4`) — KHÔNG tự quay lại đúng deep-link như Out-App Ticket/Freeze
    Balance/Money Recovery. Phải tự `goto()` lại URL đích, lặp lại tối đa 15 lần x 20s (~5 phút)
    để chờ user thao tác Face/PIN/security key xong rồi mới goto lại thành công."""
    await page.goto(USER_QUERY_CS_URL, wait_until="load")
    try:
        await page.locator('[id="type"]').wait_for(timeout=4000)
        return
    except Exception:
        pass

    try:
        await page.get_by_text("Login", exact=False).first.click(timeout=5000)
        await page.wait_for_timeout(1000)
    except Exception:
        pass

    try:
        sso_email = os.getenv("OUTAPP_TICKET_SSO_EMAIL", "trangtt2@vng.com.vn")
        account_tile = page.get_by_text(sso_email.split("@")[0], exact=False).first
        await account_tile.wait_for(timeout=6000)
        await account_tile.click()
    except Exception:
        pass

    deadline_polls = LOGIN_WAIT_TIMEOUT_MS // 20000
    for _ in range(deadline_polls):
        try:
            await page.locator('[id="type"]').wait_for(timeout=20000)
            await _session.save_state()
            return
        except Exception:
            try:
                await page.goto(USER_QUERY_CS_URL, wait_until="load", timeout=10000)
            except Exception:
                pass

    raise BrowserUserQueryError(
        "Không thấy màn hình Thông tin tài khoản sau khi chờ đăng nhập — kiểm tra lại thao tác "
        "đăng nhập trong cửa sổ vừa mở."
    )
```

Replace with:

```python
async def _navigate_to_user_query(page):
    """Click qua menu thật từ trang gốc CS Tool tới Thông tin tài khoản — giống cách 1 operator
    thật vào tay, thay vì goto() thẳng deep-link. Verify sống 2026-08-22: "Phong toả & Thu hồi"
    là 1 group mà text chứa cả substring "Thu hồi" của item con ở feature khác — LUÔN dùng
    exact=True, non-exact match có thể trúng nhầm header group (đóng lại group thay vì mở đúng
    item)."""
    await page.get_by_text("TÀI KHOẢN", exact=True).first.click()
    await page.wait_for_timeout(500)
    await page.get_by_text("Thông tin", exact=True).first.click()


async def _ensure_logged_in(page):
    """Điều hướng tới trang Thông tin tài khoản qua menu thật (xem _navigate_to_user_query());
    nếu session hết hạn thì lái qua Login + account picker. QUAN TRỌNG (verify thật 2026-07-31):
    sau khi login xong, trang có thể redirect về URL GỐC CS Tool (`.../v4`) — phải tự `goto()`
    lại trang gốc rồi click qua menu lần nữa, lặp lại tối đa 15 lần x 20s (~5 phút) để chờ user
    thao tác Face/PIN/security key xong.

    GAP ĐÃ BIẾT (2026-08-22): nhánh retry này (click lại sau khi login lại) chỉ được thiết kế
    theo đúng logic cũ, CHƯA verify sống được (không chủ động làm hết hạn session hiện tại để
    test) — cần verify lần đăng nhập lại tự nhiên tiếp theo."""
    await page.goto(CS_ROOT_URL, wait_until="load")
    try:
        await _navigate_to_user_query(page)
        await page.locator('[id="type"]').wait_for(timeout=4000)
        return
    except Exception:
        pass

    try:
        await page.get_by_text("Login", exact=False).first.click(timeout=5000)
        await page.wait_for_timeout(1000)
    except Exception:
        pass

    try:
        sso_email = os.getenv("OUTAPP_TICKET_SSO_EMAIL", "trangtt2@vng.com.vn")
        account_tile = page.get_by_text(sso_email.split("@")[0], exact=False).first
        await account_tile.wait_for(timeout=6000)
        await account_tile.click()
    except Exception:
        pass

    deadline_polls = LOGIN_WAIT_TIMEOUT_MS // 20000
    for _ in range(deadline_polls):
        try:
            await _navigate_to_user_query(page)
            await page.locator('[id="type"]').wait_for(timeout=20000)
            await _session.save_state()
            return
        except Exception:
            try:
                await page.goto(CS_ROOT_URL, wait_until="load", timeout=10000)
            except Exception:
                pass

    raise BrowserUserQueryError(
        "Không thấy màn hình Thông tin tài khoản sau khi chờ đăng nhập — kiểm tra lại thao tác "
        "đăng nhập trong cửa sổ vừa mở."
    )
```

- [ ] **Step 2: Verify**

```bash
.venv/bin/python -m compileall -q apps/ce_workflow_agent
.venv/bin/python -m unittest discover -s apps/ce_workflow_agent -p 'test_*.py'
git diff --check
```

Expected: compileall exits 0, full suite still green (this change adds no automated coverage —
none is possible without a real browser — it must simply not break anything else), `git diff
--check` clean.

- [ ] **Step 3: Commit**

```bash
git add apps/ce_workflow_agent/browser_userquery.py
git commit -m "Navigate to Thông tin tài khoản via real menu clicks instead of deep-link goto()"
```

---

## Task 2: `browser_tpe.py`

**Files:**
- Modify: `apps/ce_workflow_agent/browser_tpe.py:33-71` (the `_ensure_logged_in` function)

**Interfaces:**
- Produces: `_navigate_to_tpe(page)` — module-local.

- [ ] **Step 1: Replace `_ensure_logged_in`**

Current code (`apps/ce_workflow_agent/browser_tpe.py:33-71`):

```python
async def _ensure_logged_in(page):
    """Giống browser_userquery.py._ensure_logged_in() — sau login CÓ THỂ bị redirect về URL
    gốc CS Tool thay vì quay lại đúng deep-link, nên poll + tự goto() lại thay vì chỉ chờ 1 lần."""
    await page.goto(TPE_CS_URL, wait_until="load")
    try:
        await page.get_by_role("button", name="Tìm kiếm", exact=True).wait_for(timeout=4000)
        return
    except Exception:
        pass

    try:
        await page.get_by_text("Login", exact=False).first.click(timeout=5000)
        await page.wait_for_timeout(1000)
    except Exception:
        pass

    try:
        sso_email = os.getenv("OUTAPP_TICKET_SSO_EMAIL", "trangtt2@vng.com.vn")
        account_tile = page.get_by_text(sso_email.split("@")[0], exact=False).first
        await account_tile.wait_for(timeout=6000)
        await account_tile.click()
    except Exception:
        pass

    deadline_polls = LOGIN_WAIT_TIMEOUT_MS // 20000
    for _ in range(deadline_polls):
        try:
            await page.get_by_role("button", name="Tìm kiếm", exact=True).wait_for(timeout=20000)
            await _session.save_state()
            return
        except Exception:
            try:
                await page.goto(TPE_CS_URL, wait_until="load", timeout=10000)
            except Exception:
                pass

    raise BrowserTpeError(
        "Không thấy màn hình TPE - Thông tin giao dịch sau khi chờ đăng nhập — kiểm tra lại "
        "thao tác đăng nhập trong cửa sổ vừa mở."
    )
```

Replace with:

```python
async def _navigate_to_tpe(page):
    """Click qua menu thật từ trang gốc CS Tool tới TPE - Thông tin giao dịch. Verify sống
    2026-08-22: "Thông tin giao dịch" là 1 group cần expand trước, item con thật tên đúng
    "TPE - Thông tin giao dịch" (khớp y hệt title dùng ở MAIN_FEATURES trong app.py) — luôn
    exact=True, xem browser_userquery.py._navigate_to_user_query() cho lý do."""
    await page.get_by_text("Thông tin giao dịch", exact=True).first.click()
    await page.wait_for_timeout(500)
    await page.get_by_text("TPE - Thông tin giao dịch", exact=True).first.click()


async def _ensure_logged_in(page):
    """Giống browser_userquery.py._ensure_logged_in() — điều hướng qua menu thật (xem
    _navigate_to_tpe()); sau login CÓ THỂ bị redirect về URL gốc CS Tool, nên poll + tự goto()
    lại trang gốc rồi click qua menu lần nữa thay vì chỉ chờ 1 lần.

    GAP ĐÃ BIẾT (2026-08-22): nhánh retry chưa verify sống được, xem
    browser_userquery.py._ensure_logged_in() cho chi tiết."""
    await page.goto(CS_ROOT_URL, wait_until="load")
    try:
        await _navigate_to_tpe(page)
        await page.get_by_role("button", name="Tìm kiếm", exact=True).wait_for(timeout=4000)
        return
    except Exception:
        pass

    try:
        await page.get_by_text("Login", exact=False).first.click(timeout=5000)
        await page.wait_for_timeout(1000)
    except Exception:
        pass

    try:
        sso_email = os.getenv("OUTAPP_TICKET_SSO_EMAIL", "trangtt2@vng.com.vn")
        account_tile = page.get_by_text(sso_email.split("@")[0], exact=False).first
        await account_tile.wait_for(timeout=6000)
        await account_tile.click()
    except Exception:
        pass

    deadline_polls = LOGIN_WAIT_TIMEOUT_MS // 20000
    for _ in range(deadline_polls):
        try:
            await _navigate_to_tpe(page)
            await page.get_by_role("button", name="Tìm kiếm", exact=True).wait_for(timeout=20000)
            await _session.save_state()
            return
        except Exception:
            try:
                await page.goto(CS_ROOT_URL, wait_until="load", timeout=10000)
            except Exception:
                pass

    raise BrowserTpeError(
        "Không thấy màn hình TPE - Thông tin giao dịch sau khi chờ đăng nhập — kiểm tra lại "
        "thao tác đăng nhập trong cửa sổ vừa mở."
    )
```

- [ ] **Step 2: Verify**

```bash
.venv/bin/python -m compileall -q apps/ce_workflow_agent
.venv/bin/python -m unittest discover -s apps/ce_workflow_agent -p 'test_*.py'
git diff --check
```

- [ ] **Step 3: Commit**

```bash
git add apps/ce_workflow_agent/browser_tpe.py
git commit -m "Navigate to TPE - Thông tin giao dịch via real menu clicks instead of deep-link goto()"
```

---

## Task 3: `browser_freeze.py`

**Files:**
- Modify: `apps/ce_workflow_agent/browser_freeze.py:48-79` (the `_ensure_logged_in` function)

**Interfaces:**
- Produces: `_navigate_to_freeze_balance(page)` — module-local.

- [ ] **Step 1: Replace `_ensure_logged_in`**

Current code (`apps/ce_workflow_agent/browser_freeze.py:48-79`) has NO retry-poll loop today
(single wait up to `LOGIN_WAIT_TIMEOUT_MS`, then hard-fail):

```python
async def _ensure_logged_in(page):
    """Điều hướng tới trang danh sách Freeze Balance; nếu session hết hạn thì lái qua bước
    Login + account picker giống browser_outapp.py._ensure_logged_in() (cùng SSO CS Tool)."""
    await page.goto(FREEZE_BALANCE_CS_URL, wait_until="domcontentloaded")
    try:
        await page.get_by_role("button", name="Tạo yêu cầu").wait_for(timeout=5000)
        return
    except Exception:
        pass

    try:
        await page.get_by_text("Login", exact=False).first.click(timeout=5000)
        await page.wait_for_timeout(1000)
    except Exception:
        pass

    try:
        sso_email = os.getenv("OUTAPP_TICKET_SSO_EMAIL", "trangtt2@vng.com.vn")
        account_tile = page.get_by_text(sso_email.split("@")[0], exact=False).first
        await account_tile.wait_for(timeout=6000)
        await account_tile.click()
    except Exception:
        pass

    try:
        await page.get_by_role("button", name="Tạo yêu cầu").wait_for(timeout=LOGIN_WAIT_TIMEOUT_MS)
    except Exception as e:
        raise BrowserFreezeError(
            "Không thấy màn hình Freeze Balance sau khi chờ đăng nhập — kiểm tra lại URL CS "
            "Tool / thao tác đăng nhập trong cửa sổ vừa mở."
        ) from e
    await _session.save_state()
```

Replace with — this ADDS the poll-loop structure (matching `browser_tpe.py`'s shape) in place of
the single wait, per the spec's "Unifying the retry structure" decision:

```python
async def _navigate_to_freeze_balance(page):
    """Click qua menu thật từ trang gốc CS Tool tới Phong tỏa số dư (Đóng băng số dư). Verify
    sống 2026-08-22: "Phong toả & Thu hồi" là 1 group cần expand trước — group header text CHỨA
    substring "Thu hồi" (của item con Money Recovery), nên mọi click ở đây PHẢI exact=True, xem
    browser_userquery.py._navigate_to_user_query() cho chi tiết bug thật gặp."""
    await page.get_by_text("Phong toả & Thu hồi", exact=True).first.click()
    await page.wait_for_timeout(500)
    await page.get_by_text("Đóng băng số dư", exact=True).first.click()


async def _ensure_logged_in(page):
    """Điều hướng tới trang danh sách Freeze Balance qua menu thật (xem
    _navigate_to_freeze_balance()); nếu session hết hạn thì lái qua bước Login + account picker
    giống browser_outapp.py._ensure_logged_in() (cùng SSO CS Tool). Đổi 2026-08-22: thêm vòng
    lặp poll+goto-root-lại (trước đây chỉ chờ 1 lần rồi hard-fail) — từ nay điều hướng vào đầu
    luôn xuất phát từ trang gốc giống 3 module kia (userquery/tpe/outapp), nên áp dụng đồng nhất
    cấu trúc retry của các module đó, đề phòng login redirect về gốc giống các module kia.

    GAP ĐÃ BIẾT (2026-08-22): nhánh retry chưa verify sống được, xem
    browser_userquery.py._ensure_logged_in() cho chi tiết."""
    await page.goto(CS_ROOT_URL, wait_until="domcontentloaded")
    try:
        await _navigate_to_freeze_balance(page)
        await page.get_by_role("button", name="Tạo yêu cầu").wait_for(timeout=5000)
        return
    except Exception:
        pass

    try:
        await page.get_by_text("Login", exact=False).first.click(timeout=5000)
        await page.wait_for_timeout(1000)
    except Exception:
        pass

    try:
        sso_email = os.getenv("OUTAPP_TICKET_SSO_EMAIL", "trangtt2@vng.com.vn")
        account_tile = page.get_by_text(sso_email.split("@")[0], exact=False).first
        await account_tile.wait_for(timeout=6000)
        await account_tile.click()
    except Exception:
        pass

    deadline_polls = LOGIN_WAIT_TIMEOUT_MS // 20000
    for _ in range(deadline_polls):
        try:
            await _navigate_to_freeze_balance(page)
            await page.get_by_role("button", name="Tạo yêu cầu").wait_for(timeout=20000)
            await _session.save_state()
            return
        except Exception:
            try:
                await page.goto(CS_ROOT_URL, wait_until="domcontentloaded", timeout=10000)
            except Exception:
                pass

    raise BrowserFreezeError(
        "Không thấy màn hình Freeze Balance sau khi chờ đăng nhập — kiểm tra lại URL CS "
        "Tool / thao tác đăng nhập trong cửa sổ vừa mở."
    )
```

- [ ] **Step 2: Verify**

```bash
.venv/bin/python -m compileall -q apps/ce_workflow_agent
.venv/bin/python -m unittest discover -s apps/ce_workflow_agent -p 'test_*.py'
git diff --check
```

- [ ] **Step 3: Commit**

```bash
git add apps/ce_workflow_agent/browser_freeze.py
git commit -m "Navigate to Phong tỏa số dư via real menu clicks; add retry-poll loop"
```

---

## Task 4: `browser_recovery.py`

**Files:**
- Modify: `apps/ce_workflow_agent/browser_recovery.py:56-92` (the `_ensure_logged_in` function)

**Interfaces:**
- Produces: `_navigate_to_money_recovery(page)` — module-local.

- [ ] **Step 1: Replace `_ensure_logged_in`**

Current code (`apps/ce_workflow_agent/browser_recovery.py:56-92`) also has NO retry-poll loop
today, and its failure branch writes debug artifacts (`_debug_recovery.png`/`.html`) and embeds
the current URL in the error message — **this debug-dump behavior must be preserved**, just moved
inside the new loop's final `raise`:

```python
async def _ensure_logged_in(page):
    await page.goto(MONEY_RECOVERY_CS_URL, wait_until="domcontentloaded")
    try:
        await page.get_by_role("button", name="Tạo yêu cầu", exact=True).wait_for(timeout=5000)
        return
    except Exception:
        pass

    try:
        await page.get_by_text("Login", exact=False).first.click(timeout=5000)
        await page.wait_for_timeout(1000)
    except Exception:
        pass

    try:
        sso_email = os.getenv("OUTAPP_TICKET_SSO_EMAIL", "trangtt2@vng.com.vn")
        account_tile = page.get_by_text(sso_email.split("@")[0], exact=False).first
        await account_tile.wait_for(timeout=6000)
        await account_tile.click()
    except Exception:
        pass

    try:
        await page.get_by_role("button", name="Tạo yêu cầu", exact=True).wait_for(timeout=LOGIN_WAIT_TIMEOUT_MS)
    except Exception as e:
        debug_dir = Path(__file__).resolve().parent
        current_url = "unknown"
        try:
            current_url = page.url
            await page.screenshot(path=str(debug_dir / "_debug_recovery.png"), full_page=True)
            (debug_dir / "_debug_recovery.html").write_text(await page.content(), encoding="utf-8")
        except Exception:
            pass
        raise BrowserRecoveryError(
            "Không thấy màn hình Thu hồi tiền sau khi chờ đăng nhập — kiểm tra lại URL CS Tool / "
            f"thao tác đăng nhập trong cửa sổ vừa mở. URL hiện tại khi timeout: {current_url}"
        ) from e
    await _session.save_state()
```

Replace with — adds the poll-loop structure, preserves the debug-dump on final failure:

```python
async def _navigate_to_money_recovery(page):
    """Click qua menu thật từ trang gốc CS Tool tới Thu hồi tiền. Verify sống 2026-08-22:
    "Phong toả & Thu hồi" là 1 group cần expand trước — group header text CHỨA substring
    "Thu hồi" của chính item con này, nên click item con PHẢI exact=True (non-exact trúng nhầm
    header, đóng lại group thay vì mở đúng item) — xem
    browser_userquery.py._navigate_to_user_query() cho chi tiết bug thật gặp."""
    await page.get_by_text("Phong toả & Thu hồi", exact=True).first.click()
    await page.wait_for_timeout(500)
    await page.get_by_text("Thu hồi", exact=True).first.click()


async def _ensure_logged_in(page):
    """Điều hướng tới trang Thu hồi tiền qua menu thật (xem _navigate_to_money_recovery()); nếu
    session hết hạn thì lái qua Login + account picker. Đổi 2026-08-22: thêm vòng lặp
    poll+goto-root-lại (trước đây chỉ chờ 1 lần rồi hard-fail) — cùng lý do đồng nhất với
    browser_freeze.py.

    GAP ĐÃ BIẾT (2026-08-22): nhánh retry chưa verify sống được, xem
    browser_userquery.py._ensure_logged_in() cho chi tiết."""
    await page.goto(CS_ROOT_URL, wait_until="domcontentloaded")
    try:
        await _navigate_to_money_recovery(page)
        await page.get_by_role("button", name="Tạo yêu cầu", exact=True).wait_for(timeout=5000)
        return
    except Exception:
        pass

    try:
        await page.get_by_text("Login", exact=False).first.click(timeout=5000)
        await page.wait_for_timeout(1000)
    except Exception:
        pass

    try:
        sso_email = os.getenv("OUTAPP_TICKET_SSO_EMAIL", "trangtt2@vng.com.vn")
        account_tile = page.get_by_text(sso_email.split("@")[0], exact=False).first
        await account_tile.wait_for(timeout=6000)
        await account_tile.click()
    except Exception:
        pass

    deadline_polls = LOGIN_WAIT_TIMEOUT_MS // 20000
    for _ in range(deadline_polls):
        try:
            await _navigate_to_money_recovery(page)
            await page.get_by_role("button", name="Tạo yêu cầu", exact=True).wait_for(timeout=20000)
            await _session.save_state()
            return
        except Exception:
            try:
                await page.goto(CS_ROOT_URL, wait_until="domcontentloaded", timeout=10000)
            except Exception:
                pass

    debug_dir = Path(__file__).resolve().parent
    current_url = "unknown"
    try:
        current_url = page.url
        await page.screenshot(path=str(debug_dir / "_debug_recovery.png"), full_page=True)
        (debug_dir / "_debug_recovery.html").write_text(await page.content(), encoding="utf-8")
    except Exception:
        pass
    raise BrowserRecoveryError(
        "Không thấy màn hình Thu hồi tiền sau khi chờ đăng nhập — kiểm tra lại URL CS Tool / "
        f"thao tác đăng nhập trong cửa sổ vừa mở. URL hiện tại khi timeout: {current_url}"
    )
```

Note: the original `raise ... from e` chained the caught `Exception`; the new version raises
without `from e` since the final failure is no longer inside a single `try/except` — it's after
the loop exhausts, matching the exact same pattern already used in
`browser_userquery.py`/`browser_tpe.py`/`browser_outapp.py`'s final `raise` (none of those chain
`from e` either).

- [ ] **Step 2: Verify**

```bash
.venv/bin/python -m compileall -q apps/ce_workflow_agent
.venv/bin/python -m unittest discover -s apps/ce_workflow_agent -p 'test_*.py'
git diff --check
```

- [ ] **Step 3: Commit**

```bash
git add apps/ce_workflow_agent/browser_recovery.py
git commit -m "Navigate to Thu hồi tiền via real menu clicks; add retry-poll loop"
```

---

## Task 5: `browser_outapp.py`

**Files:**
- Modify: `apps/ce_workflow_agent/browser_outapp.py:119-171` (the `_ensure_logged_in` function)

**Interfaces:**
- Produces: `_navigate_to_outapp_ticket(page)` — module-local.

- [ ] **Step 1: Replace `_ensure_logged_in`**

Current code (`apps/ce_workflow_agent/browser_outapp.py:119-171`):

```python
async def _ensure_logged_in(page):
    """Điều hướng tới CS Tool; nếu chưa đăng nhập (session hết hạn — xảy ra ~hàng ngày), tự lái
    qua bấm "Login" + chọn account trong picker (hoặc điền email nếu picker không hiện) — verify
    thật 2026-07-29 các bước này tự động được, KHÔNG cần chính chủ. Chỉ còn lại đúng phần thật
    sự cần user tự thao tác: Face/fingerprint/PIN/security key (và "Stay signed in?" nếu hiện).

    QUAN TRỌNG (phát hiện 2026-08-11, giống browser_userquery.py/browser_tpe.py): sau khi user
    thao tác xong bước sinh trắc học, CS Tool CÓ THỂ redirect về URL GỐC thay vì quay lại đúng
    deep-link `/apps/out_app_ticket` — chờ 1 lần duy nhất trên trang gốc đó thì nút "Tạo Link"
    không bao giờ xuất hiện, treo tới hết LOGIN_WAIT_TIMEOUT_MS rồi lỗi ("đứng ở trang home").
    Poll + tự `goto()` lại thay vì chỉ chờ 1 lần để chịu được cả 2 trường hợp."""
    await page.goto(OUTAPP_TICKET_CS_URL, wait_until="domcontentloaded")
    try:
        await page.get_by_role("button", name="Tạo Link").wait_for(timeout=5000)
        return  # đã đăng nhập sẵn (storage_state còn hiệu lực)
    except Exception:
        pass

    try:
        await page.get_by_text("Login", exact=False).first.click(timeout=5000)
        await page.wait_for_timeout(1000)
    except Exception:
        pass  # có thể trang đã ở bước khác (session còn dở dang) — không chặn luồng

    try:
        account_tile = page.get_by_text(SSO_EMAIL.split("@")[0], exact=False).first
        await account_tile.wait_for(timeout=6000)
        await account_tile.click()
    except Exception:
        try:
            email_box = page.get_by_placeholder("Email, phone, or Skype")
            await email_box.wait_for(timeout=6000)
            await email_box.fill(SSO_EMAIL)
            await page.get_by_role("button", name="Next").click()
        except Exception:
            pass  # không thấy account picker lẫn email box — để user tự thao tác trong lúc chờ dưới

    deadline_polls = LOGIN_WAIT_TIMEOUT_MS // 20000
    for _ in range(deadline_polls):
        try:
            await page.get_by_role("button", name="Tạo Link").wait_for(timeout=20000)
            await _session.save_state()
            return
        except Exception:
            try:
                await page.goto(OUTAPP_TICKET_CS_URL, wait_until="domcontentloaded", timeout=10000)
            except Exception:
                pass

    raise BrowserOutAppError(
        "Không thấy màn hình Out-App Ticket sau khi chờ đăng nhập — "
        "kiểm tra lại URL CS Tool / thao tác đăng nhập trong cửa sổ vừa mở."
    )
```

Replace with — Out-App Ticket has NO sidebar entry, it's only reachable via the global search
modal:

```python
async def _navigate_to_outapp_ticket(page):
    """Click qua UI thật từ trang gốc CS Tool tới Out-App Ticket — feature này KHÔNG có mục
    riêng trong sidebar, chỉ tìm được qua search chung (icon 🔍 ở header). Verify sống
    2026-08-22: nút search không có aria-label/tên accessible nào để chọn theo — nó là nút
    icon-only THỨ 2 trong header (nút đầu là icon help/chat), chọn theo index đã verify ổn
    định. Kết quả search hiện đúng text "Outapp - Quản lý chứng từ" — exact=True để tránh khớp
    nhầm kết quả khác."""
    await page.locator("header button.ant-btn-icon-only").nth(1).click()
    await page.wait_for_timeout(500)
    await page.locator("input:visible").first.fill("chứng từ")
    await page.wait_for_timeout(800)
    await page.get_by_text("Outapp - Quản lý chứng từ", exact=True).first.click()


async def _ensure_logged_in(page):
    """Điều hướng tới CS Tool qua menu/search thật (xem _navigate_to_outapp_ticket()); nếu chưa
    đăng nhập (session hết hạn — xảy ra ~hàng ngày), tự lái qua bấm "Login" + chọn account
    trong picker (hoặc điền email nếu picker không hiện) — verify thật 2026-07-29 các bước này
    tự động được, KHÔNG cần chính chủ. Chỉ còn lại đúng phần thật sự cần user tự thao tác:
    Face/fingerprint/PIN/security key (và "Stay signed in?" nếu hiện).

    QUAN TRỌNG (phát hiện 2026-08-11, giống browser_userquery.py/browser_tpe.py): sau khi user
    thao tác xong bước sinh trắc học, CS Tool CÓ THỂ redirect về URL GỐC thay vì quay lại đúng
    trang đích — poll + tự `goto()` lại trang gốc rồi click/search lại thay vì chỉ chờ 1 lần để
    chịu được cả 2 trường hợp.

    GAP ĐÃ BIẾT (2026-08-22): nhánh retry chưa verify sống được, xem
    browser_userquery.py._ensure_logged_in() cho chi tiết."""
    await page.goto(CS_ROOT_URL, wait_until="domcontentloaded")
    try:
        await _navigate_to_outapp_ticket(page)
        await page.get_by_role("button", name="Tạo Link").wait_for(timeout=5000)
        return  # đã đăng nhập sẵn (storage_state còn hiệu lực)
    except Exception:
        pass

    try:
        await page.get_by_text("Login", exact=False).first.click(timeout=5000)
        await page.wait_for_timeout(1000)
    except Exception:
        pass  # có thể trang đã ở bước khác (session còn dở dang) — không chặn luồng

    try:
        account_tile = page.get_by_text(SSO_EMAIL.split("@")[0], exact=False).first
        await account_tile.wait_for(timeout=6000)
        await account_tile.click()
    except Exception:
        try:
            email_box = page.get_by_placeholder("Email, phone, or Skype")
            await email_box.wait_for(timeout=6000)
            await email_box.fill(SSO_EMAIL)
            await page.get_by_role("button", name="Next").click()
        except Exception:
            pass  # không thấy account picker lẫn email box — để user tự thao tác trong lúc chờ dưới

    deadline_polls = LOGIN_WAIT_TIMEOUT_MS // 20000
    for _ in range(deadline_polls):
        try:
            await _navigate_to_outapp_ticket(page)
            await page.get_by_role("button", name="Tạo Link").wait_for(timeout=20000)
            await _session.save_state()
            return
        except Exception:
            try:
                await page.goto(CS_ROOT_URL, wait_until="domcontentloaded", timeout=10000)
            except Exception:
                pass

    raise BrowserOutAppError(
        "Không thấy màn hình Out-App Ticket sau khi chờ đăng nhập — "
        "kiểm tra lại URL CS Tool / thao tác đăng nhập trong cửa sổ vừa mở."
    )
```

- [ ] **Step 2: Verify**

```bash
.venv/bin/python -m compileall -q apps/ce_workflow_agent
.venv/bin/python -m unittest discover -s apps/ce_workflow_agent -p 'test_*.py'
git diff --check
```

- [ ] **Step 3: Commit**

```bash
git add apps/ce_workflow_agent/browser_outapp.py
git commit -m "Navigate to Out-App Ticket via search modal instead of deep-link goto()"
```

---

## Task 6: Document the change in `CLAUDE.md`

**Files:**
- Modify: `CLAUDE.md:56-58` (the `CS_URL` env doc line)
- Modify: `CLAUDE.md:142` (the "When adding a 6th module" bullet)

**Interfaces:**
- Consumes: nothing new — this documents Tasks 1-5's finished behavior.

- [ ] **Step 1: Reword the `CS_URL` doc line**

Current (`CLAUDE.md:56-58`):

```
CS_URL=...                      # CS Tool ROOT URL, shared by all 5 browser_*.py modules — "browser"
                                 # mode only (defaults to QC). Each module appends its own hardcoded
                                 # feature path on top of this (not env-configurable per feature).
```

Replace with:

```
CS_URL=...                      # CS Tool ROOT URL, shared by all 5 browser_*.py modules — "browser"
                                 # mode only (defaults to QC). Each module goes to this root page
                                 # and clicks through the real CS Tool menu to reach its feature
                                 # (not a hardcoded deep-link goto(), and not env-configurable per
                                 # feature — see _navigate_to_<feature>() in each browser_*.py).
```

- [ ] **Step 2: Add a note near "When adding a 6th module"**

Find this exact bullet in `CLAUDE.md` (currently line 142):

```
- **When adding a 6th module**: use the `automating-antd-apps` personal skill (`~/.claude/skills/automating-antd-apps/`) for the generic Playwright/antd exploration technique (locating antd Select by label instead of its auto-generated `rc_select_N` id, excluding hidden dropdown panels, `exact=True` on ambiguous button text, reading antd Descriptions per-container instead of zipping two lists) — that skill is intentionally generic/reusable and doesn't know about this repo. This section is the repo-specific half: wire the new module in as `browser_<feature>.py` that (1) imports `browser_shared_session` and (2) uses `shared_browser.get_page(name)` to get its own named tab in the shared browser (follow `browser_freeze.py` as your reference for the pattern), add a `REGRESSION_CASES` entry with `"automated": "single"`, add the `POST /features/{slug}/regression/{tc_id}/run` route, and add a "Verify qua browser automation thật (ngày) — ..." paragraph to that feature's `docs/features/*.md` documenting what the live DOM actually showed vs what the doc assumed.
```

Add this new bullet immediately after it:

```
- **Entry navigation goes through the real CS Tool menu, not a deep-link `goto()`** — each
  module's `_ensure_logged_in()` calls a module-local `_navigate_to_<feature>(page)` helper that
  clicks from `CS_ROOT_URL` through the actual sidebar (or, for Out-App Ticket, the global search
  modal — that feature has no sidebar entry) to reach the feature, the way a human operator
  would, instead of `goto()`-ing a hardcoded path. A 6th module's helper needs its own click
  sequence discovered the same way (live Playwright exploration against the real CS Tool root —
  see `docs/superpowers/specs/2026-08-22-menu-navigation-design.md` for how the first 5 were
  found). Verified live 2026-08-22: some CS Tool sidebar groups have header text that is a
  *substring* of one of their own child items (`"Phong toả & Thu hồi"` contains `"Thu hồi"`) —
  every click in a `_navigate_to_<feature>()` helper must use `exact=True`, or a non-exact match
  can hit the group header instead of the intended leaf item and silently fail to navigate
  anywhere. This is the same `automating-antd-apps` skill's `exact=True` guidance referenced
  above, just discovered again at the sidebar-navigation level rather than button-click level.
  Internal `page.goto()` calls elsewhere in a module (mid-action refresh/search, not the initial
  entry point) are unaffected by this pattern — they stay as direct `goto()` calls.
```

- [ ] **Step 3: Verify**

```bash
git diff --check
```

(No `compileall`/`unittest` needed — this is a Markdown-only change.)

- [ ] **Step 4: Commit**

```bash
git add CLAUDE.md
git commit -m "Document menu-click navigation and the exact=True sidebar gotcha"
```
