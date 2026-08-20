# Locator canary for CS Tool browser automation

*(Vietnamese version: [2026-08-20-locator-canary-design.vi.md](2026-08-20-locator-canary-design.vi.md) — this English version is authoritative if they diverge.)*

## Problem

When CS Tool's UI changes (a button renamed, a field repositioned, a page redesigned),
`browser_*.py` automation starts failing/hanging — but today the only way to discover this is
to wait for someone to run a real regression case and watch it fail. That's expensive: a real
regression run can take minutes, and a failure only tells the engineer "something broke
somewhere in this flow," not "the login button's text changed." This project adds a
lightweight, standalone check — decoupled entirely from real regression pass/fail — that
periodically or on-demand confirms each module's key CS Tool page still shows the anchor
element that module's own code expects to find, and reports drift early to whoever maintains
`browser_*.py`.

Explicitly **not** a self-healing or AI-driven locator-repair tool (rejected earlier in this
project's design discussions): if the canary silently picked a new element when the old one
disappeared, it would mask exactly the kind of real UI-change regression the actual test suite
exists to catch. This tool only reports; it never adapts or fixes anything on its own.

## Scope

One new on-demand check, triggered by a button in the existing web app (`apps/ce_workflow_agent/`),
covering all 5 action modules: `browser_outapp.py`, `browser_userquery.py`, `browser_tpe.py`,
`browser_freeze.py`, `browser_recovery.py`. (`browser_shared_session.py` itself is the shared
browser holder, not an action module with its own CS Tool page — it is not part of this check.)

## Design

**New backend module**: `apps/ce_workflow_agent/service_locator_canary.py`

- Launches its own, **isolated** headless Chromium instance — deliberately **not** via
  `browser_shared_session.py`'s `shared_browser` singleton, so this check never contends for
  the one shared window/tab a real in-flight regression flow (e.g. Out-App Ticket's ①②③) might
  be using. Headless is fine here: nothing about this check needs a human to watch it.
- Reads the existing `.playwright_outapp_state.json` (same file every `browser_*.py` module
  already reads) as `storage_state` for its own throwaway context — read-only, never
  written back.
- One small canary-owned table, one row per action module:

  ```python
  MODULES = [
      {"name": "outapp", "url": browser_outapp.OUTAPP_TICKET_CS_URL,
       "anchor_role": "button", "anchor_name": "Tạo Link"},
      {"name": "userquery", "url": browser_userquery.USER_QUERY_CS_URL,
       "anchor_role": "button", "anchor_name": "Tìm kiếm", "anchor_exact": True},
      {"name": "tpe", "url": browser_tpe.TPE_CS_URL,
       "anchor_role": "button", "anchor_name": "Tìm kiếm", "anchor_exact": True},
      {"name": "freeze", "url": browser_freeze.FREEZE_BALANCE_CS_URL,
       "anchor_role": "button", "anchor_name": "Tạo yêu cầu"},
      {"name": "recovery", "url": browser_recovery.MONEY_RECOVERY_CS_URL,
       "anchor_role": "button", "anchor_name": "Tạo yêu cầu", "anchor_exact": True},
  ]
  ```

  Each row's `url` is imported directly from the real module's own public constant (never
  duplicated as a literal) so the canary can't drift out of sync with a real URL change. Each
  row's `anchor_role`/`anchor_name`/`anchor_exact` mirrors — by inspection, documented in a
  comment pointing at the exact line — whatever element that module's own `_ensure_logged_in()`
  already waits for post-login. These are necessarily small, independent literals (not imported
  from the private `_ensure_logged_in()` functions themselves, which are tightly coupled to each
  module's own page/session state) — if a module's own anchor ever changes, this table needs a
  matching one-line update, same as today's tribal-knowledge risk with any hardcoded selector.

- **Per-module check** (serial, one page, reused across all 5 — no need for 5 separate tabs):
  1. `page.goto(url, wait_until="domcontentloaded")`.
  2. Try to find the row's anchor with a short timeout (~8s — long enough for a real page load,
     short enough that 5 modules complete in well under a minute).
  3. If found: `status = "ok"`.
  4. If not found: check for a login indicator (the same kind of "Login" text / SSO
     account-picker each module's own `_ensure_logged_in()` already checks for). If present:
     `status = "not_logged_in"`. Otherwise: `status = "drift"` (the anchor is genuinely missing —
     this is the signal worth investigating).
  5. Record `{name, url, status, elapsed_ms, detail}` — `detail` is a short human string, e.g.
     "không tìm thấy nút 'Tạo Link'" for drift, or the caught exception message for anything
     unexpected (timeout aside, a real navigation error should also be caught and reported as
     `status = "error"`, not crash the whole run — one module's failure must not abort checking
     the remaining 4).
- Close the browser after all 5 checks — this tool does not persist a long-lived session or
  idle-close timer like `browser_shared_session.py`; it is a quick, ephemeral check-and-report
  cycle, not a standing resource.
- If **all 5** modules come back `not_logged_in`, collapse the per-module rows into one
  top-level message instead of 5 separate warnings: "Chưa đăng nhập trên session đã lưu — chạy
  1 regression case thật trước để làm mới session, rồi thử lại." (A partial mix — some
  `not_logged_in`, some `ok`/`drift` — is unlikely given they all share one login, but if it
  happens, show the per-module rows as-is; don't over-engineer collapsing logic for a case that
  shouldn't occur.)

**New route + template**:
- `GET /tools/locator-canary` (`app.py`) — renders a page with a "Chạy kiểm tra" button, table
  placeholder for 5 rows, no data loaded by default (this is a manual "check now" tool, not a
  dashboard with historical results — no persistence to a file or DB; only the latest run's
  result is ever shown, and only for as long as the page stays open).
- `POST /tools/locator-canary/run` — calls `service_locator_canary.run_all_checks()`, returns
  the 5 (or fewer, if collapsed per above) result rows for the page's JS to render.
- New template `templates/locator_canary.html`, following the existing loading-UI convention
  (`CELoading`, `data-loading-container-id`) and the existing pass/fail badge convention already
  used in `feature_detail.html`'s regression tab (⏳/✅/❌, plus a new ⚠️ for `not_logged_in`).
- New nav entry under the existing "Tools" group in `base.html`'s sidenav (alongside Jira, Test
  Design, Data Test, Notes) — there is no separate admin/engineer role in this app (every route
  shares the same `WEB_USER`/`WEB_PASSWORD` login), so this is visible to anyone logged in, same
  as every other tool.

## Testing

No live CS Tool access from this assistant — same as every other browser-automation change in
this repo, this needs a real run to confirm:

- `service_locator_canary.py`'s per-module classification logic (ok / not_logged_in / drift /
  error, and the all-5-not-logged-in collapse) can be unit-tested with a fake Playwright
  page/locator double (no real browser needed) — this part IS genuinely unit-testable, unlike
  the `browser_*.py` modules' own DOM interaction.
- Manual verification: run the check once against the real CS Tool (logged in) and confirm all
  5 modules report `ok`; then deliberately break one anchor's expected text in the canary's own
  table (not the real module) and confirm that module alone reports `drift` while the other 4
  still report `ok` — proving one bad row doesn't abort the others.
- Manual verification: run the check with an expired/cleared `storage_state` and confirm it
  reports the collapsed "chưa đăng nhập" message rather than 5 individual drift warnings.

## Out of scope

- No auto-fix, no AI-driven locator repair, no effect on any real regression case's pass/fail.
- No scheduling/cron — this is triggered on-demand by a button click, per the user's explicit
  choice during design.
- No historical storage of past runs — only the latest run's result is shown.
- No change to `browser_shared_session.py` or any of the 5 action modules' own code.
