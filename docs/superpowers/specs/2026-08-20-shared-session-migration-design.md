# Migrate browser_tpe.py / browser_freeze.py / browser_recovery.py to the shared browser session

*(Vietnamese version: [2026-08-20-shared-session-migration-design.vi.md](2026-08-20-shared-session-migration-design.vi.md) — this English version is authoritative if they diverge.)*

## Problem

`browser_shared_session.py` (`apps/ce_workflow_agent/`) provides one shared Chromium
`BrowserContext` that multiple `browser_*.py` modules can use simultaneously via
`get_page(name)` — each module gets its own named tab in the same window instead of
launching a separate Chromium process. `browser_outapp.py` and `browser_userquery.py`
already migrated to this pattern (commits `3ab10a2`/`c9970be`). Three modules have not:
`browser_tpe.py`, `browser_freeze.py`, `browser_recovery.py` — each still launches its own
private `playwright`/`browser`/`context`/`page` via its own `_Session` class, with
near-identical boilerplate (`ensure_ready`, `save_state`, `schedule_idle_close`,
`_close_after_idle`) duplicated three times. If an operator runs a flow that touches one of
these 3 modules alongside `browser_outapp.py`/`browser_userquery.py` in the same session
(not documented as happening today, but the whole point of the shared-session migration was
to prevent exactly this class of "2 Chromium windows for 1 test case" surprise), the
un-migrated module opens a second window.

## Scope

Migrate all 3 remaining modules to the same shared-session pattern already proven correct
in `browser_outapp.py`/`browser_userquery.py`. No behavior change to any module's actual
browser actions (`search_transactions`, `create_ticket`, `create_request`) — only how the
browser/context/page are obtained and torn down.

## Design

**Per-module `_Session` class**, identical shape in all 3 files (mirroring
`browser_outapp.py`'s `_Session` exactly):

```python
class _Session:
    def __init__(self):
        self.page = None

    async def ensure_ready(self):
        self.page = await shared_session.shared_browser.get_page("<tab-name>")

    @property
    def context(self):
        return shared_session.shared_browser.context

    async def save_state(self):
        await shared_session.shared_browser.save_state()

    def schedule_idle_close(self):
        shared_session.shared_browser.schedule_idle_close()
```

Tab names (matching the existing `"outapp"`/`"userquery"` convention — short, feature-based,
lowercase): `"tpe"`, `"freeze"`, `"recovery"`.

**Removed from each of the 3 files** (now redundant — handled once, centrally, by
`browser_shared_session.py`):
- `STATE_PATH` module constant and its use in `save_state`/`ensure_ready`.
- `IDLE_CLOSE_SECONDS` module constant.
- `_close_after_idle()` method and the `idle_close_task`/`_cancel_idle_close` bookkeeping.
- The `await self.context.tracing.start(screenshots=True, snapshots=True, sources=True)` line
  each of these 3 files' `ensure_ready()` currently has (added by the prior trace-on-failure
  plan, Task 2). **This must be removed, not just left alongside the new `ensure_ready`** —
  `browser_shared_session.py`'s own `_ensure_ready()` already calls `tracing.start()` exactly
  once for the shared context; if any of these 3 modules also called it, Playwright raises
  ("tracing has already been started") the moment two modules run in the same process after
  the shared context exists. This is the sharpest risk in this migration: it will not show up
  in `compileall` or the unit suite (no test exercises real Playwright), only in a live run —
  exactly the class of bug Task 7 of the tracing plan hit and fixed (a missing `context`
  property, not this exact issue, but the same "only a live run catches it" lesson applies).

**Removed import**: `from playwright.async_api import async_playwright` (no longer used
directly by these 3 files).

**Added import**: `import browser_shared_session as shared_session`.

**Unchanged in each file**: `_ensure_logged_in()`, the module's one business-logic action
function (`search_transactions()` / `create_ticket()` / `create_request()`), all helper
functions (`_select_by_index()`, `_select_by_text()`, etc.), and the `browser_trace.traced_action(_session.context, ...)` wiring already added by the tracing plan — it keeps working
unchanged since `_session.context` still resolves to a valid `BrowserContext`, just the shared
one now instead of a private one.

## Testing

No live CS Tool access from this assistant — same as every other browser-automation change in
this repo, this needs a real run to confirm. Specifically:

- `compileall` and the existing `unittest` suite only catch syntax errors; they do not exercise
  real Playwright browser calls, so they **cannot** catch a double `tracing.start()` call or a
  missing `context` property (the exact 2 risks named above).
- Manual verification per module: run each of the 3 modules' one action once via the web UI in
  the visible Chromium window, confirm it succeeds and reuses the shared window (no second
  Chromium window opens) rather than launching its own.
- Additionally: run at least 2 of these modules back-to-back (or one of the 3 alongside
  `browser_outapp.py`/`browser_userquery.py`) in the same server process to confirm the second
  one to run does NOT hit "tracing has already been started" — this is the one failure mode
  that specifically requires two modules to have run in the same process to surface, so a
  single-module test alone would not catch it.

## Out of scope

- No change to any module's business logic, selectors, or error messages.
- No change to `browser_shared_session.py` itself.
- No change to the trace-on-failure wiring already present in these 3 files (from the prior
  plan) beyond removing the now-redundant `tracing.start()` call from each `ensure_ready()`.
- Locator canary/smoke-check and staleness badge for regression cases remain separate,
  deferred sub-projects (per the earlier discussion that produced this list of 4
  improvements).
