# User Query Remaining Entry-Navigation Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Apply the already-approved menu-click navigation pattern (see
`docs/superpowers/specs/2026-08-22-menu-navigation-design.md`) to the 3 remaining cold-start
navigation helpers in `apps/ce_workflow_agent/browser_userquery.py` that were deferred during that
plan's final review.

**Architecture:** No new design — this is the identical pattern already implemented and reviewed
clean for `_ensure_logged_in()` in the same file (and 4 sibling modules): replace
`page.goto(<deep-link>)` with `page.goto(CS_ROOT_URL)` + a new `_navigate_to_<target>(page)`
helper that clicks through the real CS Tool menu, called from both the fast-path check and the
retry-poll loop each function already has. All 3 click sequences were verified live against the
real CS Tool on 2026-08-22 using the same saved SSO session used for the prior plan's verification.

**Tech Stack:** Playwright `async_api` (already in use), Python stdlib only otherwise.

## Global Constraints

- Scope is ONLY the entry-point navigation inside these 3 functions:
  `_ensure_logged_in_request_list`, `_ensure_logged_in_kyc_postcheck`,
  `_ensure_logged_in_face_authen_postcheck`. Do NOT touch `_ensure_logged_in()` /
  `_navigate_to_user_query` (already converted in the prior plan), and do NOT touch any internal
  mid-action `page.goto()` calls inside `search_request_list`/`create_account_request`/
  `review_kyc_post_check`/`review_face_authen_post_check` or any other function in this file.
- Every click added MUST use `exact=True` and an explicit `timeout=5000`.
- Every group-header click MUST be guarded by checking `leaf.is_visible()` first (skip the header
  click + wait if the leaf is already visible) — this is the idempotency fix from the prior
  plan's final-review fix wave, applied from the start this time.
- No new automated tests are needed or expected — none of these functions are unit-testable
  without a real browser, matching the existing untested state of the whole file.
- Every task must end green on:
  - `.venv/bin/python -m compileall -q apps/ce_workflow_agent`
  - `.venv/bin/python -m unittest discover -s apps/ce_workflow_agent -p 'test_*.py'`
  - `git diff --check`
- **Known, accepted gap** (same as the prior plan, must be repeated in the docstrings, not
  silently dropped): click sequences were verified live only for the already-logged-in case. The
  post-login retry branch could not be live-verified without deliberately invalidating a working
  session.
- Repo root for all commands below: `/Users/lap15188/Documents/ai-suport`.

---

## Task 1: Convert all 3 remaining entry-navigation helpers in `browser_userquery.py`

All 3 helpers live in the same file, are small, and are mechanically identical in shape (goto a
deep link → check a marker → login flow → poll loop) — one task covers all 3, since a reviewer
could not plausibly accept the fix for one and reject it for another; splitting further would
just add review overhead for no independent-acceptance benefit.

**Files:**
- Modify: `apps/ce_workflow_agent/browser_userquery.py` (3 functions: `_ensure_logged_in_request_list`
  around line 937, `_ensure_logged_in_kyc_postcheck` around line 1608, plus the comment at line
  1603, and `_ensure_logged_in_face_authen_postcheck` around line 1931)

**Interfaces:**
- Produces (module-local, no other task depends on these): `_navigate_to_request_list(page)`,
  `_navigate_to_kyc_postcheck(page)`, `_navigate_to_face_authen_postcheck(page)`.

- [ ] **Step 1: Replace `_ensure_logged_in_request_list`**

Current code (`apps/ce_workflow_agent/browser_userquery.py:937-978`):

```python
async def _ensure_logged_in_request_list(page):
    """Giống _ensure_logged_in() nhưng cho trang danh sách Yêu cầu (TÀI KHOẢN > Yêu cầu,
    `ce_user_request2`) — KHÁC trang tạo yêu cầu con `ce_user_request2/create-request` (trang đó
    deep-link thẳng không dùng được, xem create_account_request()), trang LIST gốc này đi thẳng
    bằng `goto()` được ngay, không cần qua bước tìm kiếm user trước."""
    await page.goto(USER_REQUEST_LIST_URL, wait_until="load")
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
                await page.goto(USER_REQUEST_LIST_URL, wait_until="load", timeout=10000)
            except Exception:
                pass

    raise BrowserUserQueryError(
        "Không thấy màn hình danh sách Yêu cầu sau khi chờ đăng nhập — kiểm tra lại thao tác "
        "đăng nhập trong cửa sổ vừa mở."
    )
```

Replace with:

```python
async def _navigate_to_request_list(page):
    """Click qua menu thật từ trang gốc CS Tool tới TÀI KHOẢN > Yêu cầu. Verify sống 2026-08-22.
    "Yêu cầu" cũng là substring của 1 mục sidebar top-level KHÁC không liên quan
    ("Yêu cầu từ người dùng") — LUÔN dùng exact=True, xem
    browser_recovery.py._navigate_to_money_recovery() cho ví dụ THẬT gặp bug loại này. Kiểm tra
    leaf đã hiển thị sẵn trước khi bấm group header — group có thể đã mở sẵn từ 1 lần gọi trước
    trong cùng tab/session, bấm lại lúc đó sẽ ĐÓNG group thay vì mở."""
    leaf = page.get_by_text("Yêu cầu", exact=True).first
    if not await leaf.is_visible():
        await page.get_by_text("TÀI KHOẢN", exact=True).first.click(timeout=5000)
        await page.wait_for_timeout(500)
    await leaf.click(timeout=5000)


async def _ensure_logged_in_request_list(page):
    """Giống _ensure_logged_in() nhưng cho trang danh sách Yêu cầu qua menu thật (xem
    _navigate_to_request_list()) — KHÁC trang tạo yêu cầu con `ce_user_request2/create-request`
    (trang đó deep-link thẳng không dùng được, xem create_account_request()).

    GAP ĐÃ BIẾT (2026-08-22): nhánh retry chưa verify sống được, xem
    browser_userquery.py._ensure_logged_in() cho chi tiết."""
    await page.goto(CS_ROOT_URL, wait_until="load")
    try:
        await _navigate_to_request_list(page)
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
            await _navigate_to_request_list(page)
            await page.locator('[id="type"]').wait_for(timeout=20000)
            await _session.save_state()
            return
        except Exception:
            try:
                await page.goto(CS_ROOT_URL, wait_until="load", timeout=10000)
            except Exception:
                pass

    raise BrowserUserQueryError(
        "Không thấy màn hình danh sách Yêu cầu sau khi chờ đăng nhập — kiểm tra lại thao tác "
        "đăng nhập trong cửa sổ vừa mở."
    )
```

- [ ] **Step 2: Fix the stale comment above `KYC_POSTCHECK_SECTIONS`**

Current (`apps/ce_workflow_agent/browser_userquery.py:1603-1604`):

```python
# 2 bảng thật trên trang "Hậu kiểm KYC" (TÀI KHOẢN > Hậu kiểm > Hậu Kiểm KYC), theo đúng thứ tự
# xuất hiện trên trang — verify thật 2026-08-12.
```

Replace with (correcting the wrong menu path — "Hậu kiểm" is its own top-level sidebar group,
verified live 2026-08-22, NOT nested under "TÀI KHOẢN"):

```python
# 2 bảng thật trên trang "Hậu kiểm KYC" (Hậu kiểm > Hậu Kiểm KYC — "Hậu kiểm" là 1 group riêng ở
# top-level sidebar, KHÔNG nằm trong "TÀI KHOẢN", verify sống 2026-08-22), theo đúng thứ tự xuất
# hiện trên trang — verify thật 2026-08-12.
```

- [ ] **Step 3: Replace `_ensure_logged_in_kyc_postcheck`**

Current code (`apps/ce_workflow_agent/browser_userquery.py:1608-1649`):

```python
async def _ensure_logged_in_kyc_postcheck(page):
    """Giống _ensure_logged_in() nhưng cho trang Hậu kiểm KYC (`ekyc_module/post-check`, vào qua
    TÀI KHOẢN > Hậu kiểm > Hậu Kiểm KYC — KHÁC nhóm "Thông tin"/"Yêu cầu" đã tự động hoá trước
    đó). Ready-check: có ít nhất 1 bảng antd Table trên trang (2 bảng thật: "Yêu cầu định danh"
    và "Cập nhật định danh")."""
    await page.goto(KYC_POSTCHECK_URL, wait_until="load")
    try:
        await page.locator(".ant-table").first.wait_for(timeout=4000)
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
            await page.locator(".ant-table").first.wait_for(timeout=20000)
            await _session.save_state()
            return
        except Exception:
            try:
                await page.goto(KYC_POSTCHECK_URL, wait_until="load", timeout=10000)
            except Exception:
                pass

    raise BrowserUserQueryError(
        "Không thấy bảng Hậu kiểm KYC sau khi chờ đăng nhập — kiểm tra lại thao tác đăng nhập "
        "trong cửa sổ vừa mở."
    )
```

Replace with:

```python
async def _navigate_to_kyc_postcheck(page):
    """Click qua menu thật từ trang gốc CS Tool tới Hậu kiểm KYC. Verify sống 2026-08-22: "Hậu
    kiểm" là 1 group RIÊNG ở top-level sidebar (KHÔNG nằm trong "TÀI KHOẢN" như docstring cũ của
    hàm này từng ghi sai) — group này có 3 item con: "Hậu Kiểm KYC", "Hậu kiểm Face Authen", "Hậu
    kiểm RBA" (RBA chưa dùng trong repo này). Kiểm tra leaf đã hiển thị sẵn trước khi bấm group
    header, cùng lý do idempotency đã ghi ở _navigate_to_user_query()."""
    leaf = page.get_by_text("Hậu Kiểm KYC", exact=True).first
    if not await leaf.is_visible():
        await page.get_by_text("Hậu kiểm", exact=True).first.click(timeout=5000)
        await page.wait_for_timeout(500)
    await leaf.click(timeout=5000)


async def _ensure_logged_in_kyc_postcheck(page):
    """Giống _ensure_logged_in() nhưng cho trang Hậu kiểm KYC qua menu thật (xem
    _navigate_to_kyc_postcheck()). Ready-check: có ít nhất 1 bảng antd Table trên trang (2 bảng
    thật: "Yêu cầu định danh" và "Cập nhật định danh").

    GAP ĐÃ BIẾT (2026-08-22): nhánh retry chưa verify sống được, xem
    browser_userquery.py._ensure_logged_in() cho chi tiết."""
    await page.goto(CS_ROOT_URL, wait_until="load")
    try:
        await _navigate_to_kyc_postcheck(page)
        await page.locator(".ant-table").first.wait_for(timeout=4000)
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
            await _navigate_to_kyc_postcheck(page)
            await page.locator(".ant-table").first.wait_for(timeout=20000)
            await _session.save_state()
            return
        except Exception:
            try:
                await page.goto(CS_ROOT_URL, wait_until="load", timeout=10000)
            except Exception:
                pass

    raise BrowserUserQueryError(
        "Không thấy bảng Hậu kiểm KYC sau khi chờ đăng nhập — kiểm tra lại thao tác đăng nhập "
        "trong cửa sổ vừa mở."
    )
```

- [ ] **Step 4: Replace `_ensure_logged_in_face_authen_postcheck`**

Current code (`apps/ce_workflow_agent/browser_userquery.py:1931-1967`):

```python
async def _ensure_logged_in_face_authen_postcheck(page):
    """Giống _ensure_logged_in_kyc_postcheck() nhưng cho trang Hậu kiểm Face Authen
    (`ekyc_module/post-check-face-authen`, vào qua TÀI KHOẢN > Hậu kiểm > Hậu kiểm Face Authen —
    module RIÊNG, khác hẳn URL/bảng của Hậu Kiểm KYC)."""
    await page.goto(FACE_AUTHEN_POSTCHECK_URL, wait_until="load")
    try:
        await page.locator(".ant-table").first.wait_for(timeout=4000)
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
            await page.locator(".ant-table").first.wait_for(timeout=20000)
            await _session.save_state()
            return
        except Exception:
            try:
                await page.goto(FACE_AUTHEN_POSTCHECK_URL, wait_until="load", timeout=10000)
            except Exception:
                pass

    raise BrowserUserQueryError(
        "Không thấy bảng Hậu kiểm Face Authen sau khi chờ đăng nhập — kiểm tra lại thao tác "
        "đăng nhập trong cửa sổ vừa mở."
    )
```

Replace the block above with:

```python
async def _navigate_to_face_authen_postcheck(page):
    """Click qua menu thật từ trang gốc CS Tool tới Hậu kiểm Face Authen — cùng group "Hậu kiểm"
    (top-level sidebar, KHÔNG nằm trong "TÀI KHOẢN") đã dùng ở _navigate_to_kyc_postcheck(), chỉ
    khác leaf. Verify sống 2026-08-22. Kiểm tra leaf đã hiển thị sẵn trước khi bấm group header,
    cùng lý do idempotency đã ghi ở _navigate_to_user_query()."""
    leaf = page.get_by_text("Hậu kiểm Face Authen", exact=True).first
    if not await leaf.is_visible():
        await page.get_by_text("Hậu kiểm", exact=True).first.click(timeout=5000)
        await page.wait_for_timeout(500)
    await leaf.click(timeout=5000)


async def _ensure_logged_in_face_authen_postcheck(page):
    """Giống _ensure_logged_in_kyc_postcheck() nhưng cho trang Hậu kiểm Face Authen qua menu thật
    (xem _navigate_to_face_authen_postcheck()) — module RIÊNG, khác hẳn URL/bảng của Hậu Kiểm KYC.

    GAP ĐÃ BIẾT (2026-08-22): nhánh retry chưa verify sống được, xem
    browser_userquery.py._ensure_logged_in() cho chi tiết."""
    await page.goto(CS_ROOT_URL, wait_until="load")
    try:
        await _navigate_to_face_authen_postcheck(page)
        await page.locator(".ant-table").first.wait_for(timeout=4000)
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
            await _navigate_to_face_authen_postcheck(page)
            await page.locator(".ant-table").first.wait_for(timeout=20000)
            await _session.save_state()
            return
        except Exception:
            try:
                await page.goto(CS_ROOT_URL, wait_until="load", timeout=10000)
            except Exception:
                pass

    raise BrowserUserQueryError(
        "Không thấy bảng Hậu kiểm Face Authen sau khi chờ đăng nhập — kiểm tra lại thao tác "
        "đăng nhập trong cửa sổ vừa mở."
    )
```

- [ ] **Step 5: Verify**

```bash
.venv/bin/python -m compileall -q apps/ce_workflow_agent
.venv/bin/python -m unittest discover -s apps/ce_workflow_agent -p 'test_*.py'
git diff --check
```

Expected: compileall exits 0, full suite stays green (149 tests currently — this change adds no
automated coverage, none is possible without a real browser), `git diff --check` clean.

- [ ] **Step 6: Commit**

```bash
git add apps/ce_workflow_agent/browser_userquery.py
git commit -m "Navigate to Yêu cầu/Hậu kiểm KYC/Hậu kiểm Face Authen via real menu clicks"
```
