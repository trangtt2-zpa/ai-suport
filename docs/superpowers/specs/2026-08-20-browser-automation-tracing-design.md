# Playwright trace-on-failure for CS Tool browser automation

*(Vietnamese version: [2026-08-20-browser-automation-tracing-design.vi.md](2026-08-20-browser-automation-tracing-design.vi.md) — this English version is authoritative if they diverge.)*

## Problem

When a `browser_*.py` automated action hangs or errors mid-run, the only
diagnostic artifact today is a single screenshot + HTML dump
(`_debug_<feature>.png`/`.html`, one static snapshot at the moment of
failure). CLAUDE.md itself records a case (`browser_outapp.py`'s Trust Thẻ
flow) where a focus-loss hang took ~40 minutes to diagnose because a static
screenshot doesn't show *which action* was stuck or what happened leading up
to it. Playwright's built-in trace viewer (action-by-action timeline,
network, console, DOM snapshots per step) would have made that immediate —
this project wires it in.

## Scope

Add trace capture to the main action function of all 6 automated modules,
saved to disk **only when that action raises** (timeout or any other
exception) — matching the existing "only dump debug artifacts on failure"
policy, so successful runs never write extra files.

Modules and their action function(s):

- `browser_tpe.py` — `search_transactions()`
- `browser_freeze.py` — `create_ticket()`
- `browser_recovery.py` — `create_request()` (and `approve_until_success()`
  once that lands, out of scope here)
- `browser_userquery.py` — `search_profile()`, plus its other automated
  actions (`create_account_request()`, `toggle_mmf_lock()`,
  `review_kyc_post_check()`, `create_and_process_user_request()`)
- `browser_outapp.py` — `create_ticket()`, `submit_documents()`,
  `approve_ticket()` — three separate chunks, not one trace spanning all
  three buttons

## Why chunked tracing, not start/stop per action

`browser_outapp.py` and `browser_userquery.py` share one `BrowserContext`
via `browser_shared_session.py` (separate tabs, same context). Playwright
only allows one full `tracing.start()`/`stop()` pair live on a context at a
time — if two modules (or two concurrent operator requests) each tried to
`start()`/`stop()` around their own action, they'd stomp on each other.

Playwright's supported mechanism for exactly this — multiple independent,
nameable trace segments on a context that stays continuously traced — is
`tracing.start_chunk(name=...)` / `tracing.stop_chunk(path=...)`. This
project uses chunking uniformly for all 6 modules (including the 3 that
don't share a context today), so the mechanism doesn't have to change when
those modules are migrated to the shared session later (separate,
already-deferred sub-project).

## Design

**New shared helper module**: `apps/ce_workflow_agent/browser_trace.py`

```python
async def start_chunk(context, name):
    await context.tracing.start_chunk(name=name)

async def save_chunk_on_failure(context, path):
    await context.tracing.stop_chunk(path=path)

async def discard_chunk(context):
    await context.tracing.stop_chunk()  # path=None -> discarded
```

Deliberately its own module, independent of `browser_shared_session.py` —
the 3 modules with a private `_Session` need the same two calls without
depending on the shared-session refactor.

**Per-session setup** (each `_Session.ensure_ready()` /
`_SharedBrowser._ensure_ready()`): after creating the `BrowserContext`, call
`context.tracing.start(screenshots=True, snapshots=True, sources=True)`
exactly once. Never call `tracing.stop()` on it except when the context
itself is torn down (idle-close), for symmetry — chunks are what get saved
or discarded per action.

**Per-action wiring** (every function listed above): wrap the existing
try/except that already does screenshot+HTML dump:

1. Before running the action: `await start_chunk(context, name="<feature>-<action>")`.
2. On success: `await discard_chunk(context)` — no file written.
3. In the existing timeout/exception branches (same branches that already
   call the screenshot+HTML dump): `await save_chunk_on_failure(context, path=debug_dir / "_debug_<feature>_trace.zip")`.

File naming mirrors the existing `_debug_<feature>.png`/`.html` pattern —
one fixed filename per module (or per outapp-ticket action:
`_debug_outapp_create_trace.zip`, `_debug_outapp_submit_trace.zip`,
`_debug_outapp_approve_trace.zip`), overwritten on each failure. No
timestamped history, no retention/cleanup logic needed.

**Viewing a trace**: `playwright show-trace apps/ce_workflow_agent/_debug_<feature>_trace.zip`
(installed alongside `playwright install chromium`, no upload to any
external service — consistent with keeping CS Tool data off third-party
infrastructure, per the earlier AI-locator-tooling discussion).

## Error handling

If `start_chunk`/`stop_chunk` itself throws (tracing subsystem error), catch
and ignore inside the helper — tracing is a diagnostic nicety, never a
reason to fail or mask the real action's result. The existing
screenshot/HTML dump stays as-is as a fallback that doesn't depend on
tracing working.

## Testing

No live CS Tool access from this assistant, so — same as every other
browser-automation change in this repo — this needs a real run to confirm:

- Confirm `start_chunk`/`stop_chunk` behave as expected against the
  installed Playwright version (check `apps/ce_workflow_agent/requirements.txt`
  pins a version new enough to support chunked tracing).
- Trigger one real failure (e.g. a deliberately wrong selector or a forced
  timeout) per module and confirm the trace file is written and opens
  correctly in `playwright show-trace`.
- Confirm a successful run leaves no `_trace.zip` file behind.

`python -m compileall` and the existing `unittest` suite cover syntax/import
correctness only — they don't exercise real browser behavior, consistent
with this repo's existing testing convention.

## Out of scope

- No change to `browser_shared_session.py`'s module-migration status
  (separate sub-project, already deferred).
- No locator canary/smoke-check, no staleness badge — separate sub-projects.
- No trace capture on success, no timestamped trace history/retention policy
  (per the choices made during brainstorming).
