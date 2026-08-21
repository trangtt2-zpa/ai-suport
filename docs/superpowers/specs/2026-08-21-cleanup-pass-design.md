# Cleanup pass: parked minor findings from this session's 4 plans

*(Vietnamese version: [2026-08-21-cleanup-pass-design.vi.md](2026-08-21-cleanup-pass-design.vi.md) — this English version is authoritative if they diverge.)*

## Problem

Across this session's 4 implementation plans (trace-on-failure, shared-session migration,
locator canary, staleness badge), each final whole-branch review found a handful of Minor
findings that were correctly parked as non-blocking rather than looping the fix cycle further.
Left unaddressed, they accumulate as small rot: duplicated boilerplate, a stale doc comment, a
timing constant that no longer matches its own justification, and a few narrow correctness gaps
in two of the newer tools (locator canary, staleness badge). None of this blocks anything — it's
a deliberate cleanup pass on already-shipped, reviewed work.

Before drafting fixes, each finding was re-verified against the **current** code (not the
snapshot at the time each review ran) — two findings turned out to already be stale:
- The tracing plan's Minor #5 ("CLAUDE.md still describes per-module browser launch") — already
  fixed by the locator-canary plan's own fix wave (commit `d76aefd`).
- The tracing plan's Minor #4 / shared-session plan's Minor #4 ("no `tracing.stop()` on the idle-
  close teardown paths", originally described as "4 teardown paths") — after the shared-session
  migration, only **one** `_close_after_idle()` exists now (in `browser_shared_session.py`), not
  four. The finding is still real, just simpler to fix than originally described.

## Scope

Seven independent fixes, grouped by file area. Each is small enough that none needs its own
sub-project; this one spec covers all seven, and the implementation plan gives each its own
task so any one can be reviewed and reverted independently of the others.

## Design

**1. Consolidate the duplicated `_Session` boilerplate (4 of 5 modules)**

`browser_tpe.py`, `browser_freeze.py`, `browser_recovery.py`, and `browser_userquery.py` each
define an identical 12-line `_Session` class (only the tab name string and docstring differ).
`browser_outapp.py` is deliberately excluded — its `_Session` carries an extra `submit_page`
attribute the other four don't need, so forcing it into a one-size-fits-all factory would be a
worse abstraction than leaving it as-is.

Add to `browser_shared_session.py`:

```python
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

Each of the 4 modules replaces its entire `class _Session: ...` block and `_session = _Session()`
line with `_session = shared_session.make_session("<name>")`. No other code in those 4 files
changes — `_session.context`, `_session.page`, etc. are accessed identically by the rest of each
module (including the `browser_trace.traced_action(...)` call sites already wired in).

**2. Fix the idle-close timing mismatch**

`IDLE_CLOSE_SECONDS = 300` in `browser_shared_session.py`, but every module's own action timeout
is `300-360` seconds (`ACTION_TIMEOUT_S`/`SEARCH_TIMEOUT_S`/`CREATE_TICKET_TIMEOUT_S`/etc., all
`360`). A long-running action can have its browser closed out from under it by the idle timer
before its own 360s budget expires. Bump `IDLE_CLOSE_SECONDS` to `420` — comfortably above every
module's 360s ceiling.

**3. Add `tracing.stop()` symmetry on teardown**

`browser_shared_session.py`'s `_close_after_idle()` closes the browser without ever calling
`context.tracing.stop()` first. Add it (swallowed in the same `try/except` already wrapping
`browser.close()`/`playwright.stop()`) — this was the design doc's own stated intent
("Never call `tracing.stop()` on it except when the context itself is torn down") that the
original plan simply never scheduled a step for.

**4. Fix the stale module count in `browser_trace.py`'s docstring**

Its docstring still says tracing exists because "browser_outapp.py/browser_userquery.py dùng
CHUNG 1 BrowserContext" — true when written, stale now that all 5 modules share it. Update to
reflect all 5, and add one sentence noting the known limitation the shared-session migration's
own final review flagged: chunking mitigates but doesn't eliminate a real collision if two
requests hit the shared context concurrently (a saved trace could contain the wrong action's
events) — this never affects action correctness, only trace fidelity.

**5. Document the `"verified"` field and the trace artifacts in `CLAUDE.md`**

Two additions, both purely documentation:
- Near the `"automated": "single"` pattern description: document `"verified": "YYYY-MM-DD"` as
  the authoritative, machine-readable record of when a regression case was last confirmed
  against the real CS Tool — and that the `docs/features/*.md` "Verify qua browser automation
  thật (ngày)" paragraphs remain narrative/historical, not a second source of truth to keep in
  sync (consistent with this repo's stated preference for single sources of truth).
- A short note that `browser_*.py` failures now leave a `_debug_<feature>_trace.zip` next to the
  existing screenshot/HTML dump, openable via `playwright show-trace <path>`.

**6. Locator canary: 3 small fixes**

- **Timeout vs. real error, currently conflated**: `_classify_module()`'s `except Exception: pass`
  around the anchor `wait_for()` swallows every exception, not just a timeout, before falling
  through to the login-check/`drift` logic. A non-timeout failure (e.g. the page crashed) should
  report `status: "error"`, not `"drift"`. Fix: catch `playwright.async_api.TimeoutError`
  specifically for the "keep going" path; let any other exception be caught by a wrapping
  `except Exception as e` that returns `status: "error"`.
- **Dead button state**: `id="locator-canary-run-btn"` is never referenced by any JS. Wire it up
  to disable while a check is running and re-enable in the `finally` block — prevents an operator
  double-clicking and starting two overlapping checks.
- **Unescaped interpolation hygiene**: the results table renders `r.url`/`r.detail` directly into
  `innerHTML`. Not a real vulnerability today (fixed `MODULES` table, no user input reaches this
  route), but add a small HTML-escape helper before interpolating, as defense-in-depth against a
  future Playwright exception message that happens to contain markup.

**7. Staleness badge: normalize the displayed date**

`_regression_case_staleness()` currently returns the raw `"verified"` string verbatim. Python's
`date.fromisoformat()` accepts some non-canonical-but-valid forms (e.g. `"20260801"` without
dashes) that would then render un-normalized in the UI. Return `verified_date.isoformat()`
instead of the raw string, so the displayed date is always the canonical `YYYY-MM-DD` form
regardless of how it was typed.

## Explicitly not doing

- **Raw `alert()` in `locator_canary.html`**: flagged as low-priority polish in the final review,
  which itself noted there's no existing drop-in replacement (`CEDialog` is a `<dialog>`
  open/close helper, not an error-banner component) — fixing this well would mean designing new
  UI, out of scope for a cleanup pass.
- **Future-dated `"verified"` yielding negative `days_since`**: the final review explicitly
  classified this as benign (a typo'd future year is the safe-direction failure mode) and flagged
  it only for completeness, not as something needing a fix.

## Testing

- Task 1 (the `make_session` factory): existing tests for the 4 affected modules' behavior are
  unaffected (no public interface changes) — the full suite passing is the correctness signal;
  no new unit test is needed for a pure refactor with no new branching logic.
- Task 2 (`IDLE_CLOSE_SECONDS`): a constant value change, not independently testable beyond the
  full suite still passing.
- Task 3 (`tracing.stop()` on teardown): same — no unit test exercises real Playwright teardown
  in this repo's convention; full suite passing is sufficient.
- Task 4-5 (docstring/CLAUDE.md wording): no test — these are prose changes.
- Task 6 (locator canary fixes): the timeout-vs-error distinction is genuinely unit-testable with
  the existing fake-Playwright-double pattern (`test_browser_locator_canary.py`) — add a case
  where the fake locator's `wait_for()` raises a non-timeout exception and assert `status ==
  "error"`. The button-disable and HTML-escape fixes are template/JS changes, checked the same
  way this repo already checks other template content (string-assertion tests).
- Task 7 (staleness date normalization): unit-testable — add a case where `"verified"` is a
  non-canonical-but-valid ISO string and assert the returned `"verified"` is the canonical form.
