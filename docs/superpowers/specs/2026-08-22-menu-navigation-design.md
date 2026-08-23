# Navigate to CS Tool features via real menu clicks instead of deep-link goto()

## Problem

The user noticed that running a testcase opens "2 links by pasting a URL" and asked for
navigation to instead go to the CS Tool root (`https://qc-support.zalopay.vn/ce/master/v4`) and
click through the tool's own menu to reach the target feature — the way a real operator would,
rather than `page.goto()`-ing straight to a hardcoded deep-link path.

Today, every one of the 5 browser automation modules
(`browser_outapp.py`/`browser_freeze.py`/`browser_recovery.py`/`browser_userquery.py`/
`browser_tpe.py`) navigates the same way inside its `_ensure_logged_in(page)`:
`page.goto(<FEATURE_DEEP_LINK>)`, where `<FEATURE_DEEP_LINK>` is `CS_ROOT_URL` (the `CS_URL` env
var, default `https://qc-support.zalopay.vn/ce/master/v4`) plus a hardcoded feature path (e.g.
`/apps/ce_user_information`). This is the "paste URL" behavior the user is describing.

## Scope

- **All 5 modules** get the same treatment (user confirmed — for consistency).
- **Only the entry-point navigation** in each module's `_ensure_logged_in()` changes. Internal
  `page.goto()` calls elsewhere in a module (e.g. `browser_userquery.py`'s
  `_query_request_row()` re-navigating to `USER_REQUEST_LIST_URL` mid-action to refresh/search)
  are **out of scope** and stay exactly as they are — the user's complaint is specifically about
  the initial navigation when a tab/session starts, not internal re-navigation during an already
  in-progress action.
- **Freeze Balance and Money Recovery gain a retry-poll loop they don't have today** (see
  "Unifying the retry structure" below) — user confirmed this as part of the change.

## Real click-paths (verified live, 2026-08-22)

Using the shared session's still-valid storage state
(`apps/ce_workflow_agent/.playwright_outapp_state.json`), a throwaway Playwright script drove the
real CS Tool root page and confirmed each path lands on the exact URL the corresponding module
currently deep-links to:

| Feature | Module | Click sequence from root | Confirmed lands on |
|---|---|---|---|
| Thông tin tài khoản | `browser_userquery.py` | Click `"TÀI KHOẢN"` (exact) → click `"Thông tin"` (exact) | `.../apps/ce_user_information` |
| TPE - Thông tin giao dịch | `browser_tpe.py` | Click `"Thông tin giao dịch"` (exact) → click `"TPE - Thông tin giao dịch"` (exact) | `.../ce_loopup/tpe` |
| Phong tỏa số dư | `browser_freeze.py` | Click `"Phong toả & Thu hồi"` (exact) → click `"Đóng băng số dư"` (exact) | `.../apps/freeze_balance_module/ticket-list` |
| Thu hồi tiền | `browser_recovery.py` | Click `"Phong toả & Thu hồi"` (exact) → click `"Thu hồi"` (exact) | `.../apps/cxm_regain_money_module/requests` |
| Quản lý chứng từ | `browser_outapp.py` | Click the 2nd icon-only button in `<header>` (opens the search modal — this one has **no** sidebar entry, only a global search) → fill the visible input with `"chứng từ"` → click the result text `"Outapp - Quản lý chứng từ"` (exact) | `.../apps/out_app_ticket` |
| Yêu cầu (User Query) | `browser_userquery.py` | Click `"TÀI KHOẢN"` (exact) → click `"Yêu cầu"` (exact) | `.../apps/ce_user_request2` |
| Hậu kiểm KYC | `browser_userquery.py` | Click `"Hậu kiểm"` (exact, top-level group — NOT nested under "TÀI KHOẢN") → click `"Hậu Kiểm KYC"` (exact) | `.../apps/ekyc_module/post-check` |
| Hậu kiểm Face Authen | `browser_userquery.py` | Click `"Hậu kiểm"` (exact, same group as above) → click `"Hậu kiểm Face Authen"` (exact) | `.../apps/ekyc_module/post-check-face-authen` |

**All labels above must use `exact=True`.** Discovered live: `"Phong toả & Thu hồi"` is itself a
group whose header text *contains* the substring `"Thu hồi"` — a non-exact `text=Thu hồi` locator
matched the group header first (re-collapsing it) instead of the intended leaf item, and produced
zero navigation. `exact=True` on every click resolved this. This matches the
`automating-antd-apps` personal skill's existing guidance (`~/.claude/skills/automating-antd-apps/`)
about disambiguating with `exact=True` on ambiguous text.

The header's search button has no `aria-label`/accessible name to select by; it's the 2nd of the
`header button.ant-btn-icon-only` elements (1st is a help/chat icon). Selecting by that index was
verified live to reliably open the search modal.

## Design

### Pattern (uniform across all 5 modules)

Each module's `_ensure_logged_in(page)` currently has two phases: (1) a fast path — `goto` the
deep link, wait briefly (~4-5s) for a page-specific marker element, return early if found; (2) if
not found, click "Login" + the SSO account tile, then either wait once for up to 5 minutes
(`browser_freeze.py`/`browser_recovery.py` today) or poll in a loop re-`goto`-ing the deep link
every 20s for up to 5 minutes (`browser_outapp.py`/`browser_userquery.py`/`browser_tpe.py` today,
because their login flow can redirect to the CS Tool root instead of back to the deep link).

The change: replace `goto(<FEATURE_DEEP_LINK>)` with `goto(CS_ROOT_URL)` followed by that module's
click sequence from the table above, in **both** phases (the fast-path try, and inside the
retry loop) — nothing else about the login-handling logic changes (same "Login" click, same SSO
account-tile click, same marker-element wait, same error class/message).

**Unifying the retry structure:** since all 5 modules now uniformly start from `CS_ROOT_URL`
before triggering login, `browser_freeze.py` and `browser_recovery.py` (which today only wait
once for 5 minutes with no retry) get the same poll-loop-with-re-goto-to-root structure the other
3 already have — a defensive unification, since there's no longer a reason to assume freeze/
recovery's post-login redirect behaves differently from the other 3 once they all begin from the
same root page.

### Representative before/after — `browser_userquery.py`

**Before:**
```python
async def _ensure_logged_in(page):
    await page.goto(USER_QUERY_CS_URL, wait_until="load")
    try:
        await page.locator('[id="type"]').wait_for(timeout=4000)
        return
    except Exception:
        pass
    ... click Login, click account tile ...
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
    raise BrowserUserQueryError(...)
```

**After:**
```python
async def _navigate_to_user_query(page):
    """Click qua menu thật từ trang gốc CS Tool tới Thông tin tài khoản — giống cách 1 operator
    thật vào tay, thay vì goto() thẳng deep-link. Verify thật 2026-08-22: "Phong toả & Thu hồi"
    là 1 group mà text chứa cả substring "Thu hồi" của item con — LUÔN dùng exact=True, non-exact
    match trúng nhầm header group (đóng lại group thay vì mở đúng item)."""
    await page.get_by_text("TÀI KHOẢN", exact=True).first.click()
    await page.wait_for_timeout(500)
    await page.get_by_text("Thông tin", exact=True).first.click()


async def _ensure_logged_in(page):
    await page.goto(CS_ROOT_URL, wait_until="load")
    try:
        await _navigate_to_user_query(page)
        await page.locator('[id="type"]').wait_for(timeout=4000)
        return
    except Exception:
        pass
    ... click Login, click account tile (unchanged) ...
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
    raise BrowserUserQueryError(...)
```

The other 4 modules follow the identical shape: a new small `_navigate_to_<feature>(page)`
helper (module-local, not shared — each click sequence is different enough, and this repo's
5 modules already duplicate similar-but-not-identical logic rather than sharing an abstraction)
containing that module's click sequence from the table above, called from both the fast-path
`try` and inside the retry loop, with `goto(CS_ROOT_URL)` replacing `goto(<deep link>)` in both
the initial line and the retry-loop's re-goto line. `browser_freeze.py`/`browser_recovery.py`
additionally gain the poll-loop structure (copied from `browser_tpe.py`'s shape) in place of
their current single 5-minute wait.

### Known verification gap

The click sequences in the table were verified live against the **already-logged-in** case only
(the shared session's SSO cookie is still valid as of 2026-08-22). The **post-login retry branch**
— clicking through the menu again after a fresh SSO login redirects back to root — could not be
verified without deliberately invalidating the current valid session, which would force a real
person to redo the interactive SSO step for no reason other than testing. This is a real,
accepted gap: someone must confirm the retry branch works the next time the SSO session expires
naturally (roughly daily per existing docs) and one of these modules runs. This matches this
repo's existing convention that live browser automation requires manual end-to-end verification
that unit tests cannot substitute for.

### CLAUDE.md update

`CLAUDE.md`'s `.env` documentation for `CS_URL` currently says "Each module appends its own
hardcoded feature path on top of this (not env-configurable per feature)" — after this change
that's no longer quite accurate (modules navigate there via menu clicks, not by appending a path
and `goto()`-ing it), so that line needs rewording. Also update the "The other 4 CSTool modules"
section's implementation notes to mention that entry navigation now goes through the CS Tool's
real menu rather than a deep-link `goto()`, and note the `exact=True` gotcha discovered on
`"Phong toả & Thu hồi"` as a reusable lesson (it belongs next to the existing "When adding a 6th
module" pointer to the `automating-antd-apps` skill, since that's exactly the kind of
antd-navigation gotcha that skill collects).

## Testing

- No existing unit test exercises `_ensure_logged_in()` for any of these 5 modules today (they
  all require a real browser + real CS Tool) — this change doesn't add any new automated test
  gap beyond what already exists, and doesn't need new unit tests of its own.
- `.venv/bin/python -m compileall -q apps/ce_workflow_agent` and the full `unittest` suite must
  stay green (pure syntax/import safety net — they don't exercise this logic).
- Manual verification required for each of the 5 modules per this repo's existing convention:
  run at least one real regression case per feature and confirm (a) the fast path (already
  logged in) correctly reaches the target feature via the new click sequence, and (b) if/when the
  SSO session happens to be expired at the time, the retry branch also completes successfully
  (this second part is the known gap above — best-effort, not blocking).
