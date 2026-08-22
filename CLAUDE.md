# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this repo is

A small monorepo: `apps/` for deployable applications, `packages/` for shared libraries they import — plain filesystem convention, no workspace tooling (uv/poetry workspaces), since the CLI scripts are stdlib-only and there's a single small app.

1. **`packages/ce_clients/`** — standalone CLI scripts (`testlink_api.py`, `jira_api.py`, `confluence_api.py`, `outapp_ticket_api.py`), Zalopay Customer Experience (CE) team tools to operate TestLink, Jira, Confluence, and (partially — see the TC-01 note below) the Out-App Ticket system from the command line or via Claude Code skills. Also imported as a library by the web app (see "Reused-CLI-as-library pattern" below).
2. **`apps/ce_workflow_agent/`** — a FastAPI web app ("CE Agent") that wraps those same three integrations plus an AI knowledge assistant, giving non-technical QC/CS staff browser access without needing Claude Code.

The skills that drive Claude Code sessions in this repo (`ce-knowledge-base`, `jira-ce`, `testlink-ce`) live at `~/.claude/skills/<name>/` (user-level, outside this repo) — the `.skill` files in `skills-export/` are packaged zip exports, not the live source. The `testlink-ce` skill hardcodes the invocation path `python3 packages/ce_clients/testlink_api.py ...` — if `packages/ce_clients/` ever moves again, that skill file needs updating too, it won't just work via relative imports. The `ce_workflow_agent` web app's CE Knowledge assistant no longer uses a local KB file — it queries Confluence directly (see below); the `ce-knowledge-base` skill above is a separate, unrelated consumption path.

## Commands

There is no frontend build step or lint config. The web app has a focused `unittest`
suite for Quality Time Machine, Teams evidence, and the shared loading UI; live
CS Tool browser automation still requires manual end-to-end verification.

**Run the web app** (always use the project venv, not a global Python — see gotcha below):

```bash
cd /Users/lap15188/Documents/ai-suport
source .venv/bin/activate   # or call .venv/bin/uvicorn directly
.venv/bin/uvicorn app:app --host 0.0.0.0 --port 8800 --app-dir apps/ce_workflow_agent
```

Install web app deps: `pip install -r apps/ce_workflow_agent/requirements.txt`.

**Run a CLI script directly** (no venv needed — stdlib only), from the repo root:

```bash
python3 packages/ce_clients/testlink_api.py <subcommand> [args]   # list-projects, list-plans, create-case, report-result, sync-report, audit-cicd, ...
python3 packages/ce_clients/jira_api.py <subcommand> [args]       # get-issue, search, add-comment, transition, ...
python3 packages/ce_clients/confluence_api.py <subcommand> [args] # search, get-page
```

Each script reads its own `.env` at the repo root via a local `load_env()` (no shared config module) and is fully independent — they can be run standalone or imported.

## Environment (`.env` at repo root, gitignored)

```
TESTLINK_URL=...
TESTLINK_API_KEY=...
JIRA_URL=https://jira.zalopay.vn
JIRA_API_TOKEN=...            # Personal Access Token, Bearer auth — NOT Basic Auth (this is Jira Data Center, not Jira Cloud)
CONFLUENCE_URL=https://confluence.zalopay.vn
CONFLUENCE_API_TOKEN=...      # same Bearer PAT pattern as Jira
WEB_USER=...
WEB_PASSWORD=...
WEB_SECRET_KEY=...            # session cookie signing key, web app only
OUTAPP_TICKET_TEST_USER_ID=...  # fixed test Zalopay userid TC-01 creates tickets against (both modes)
OUTAPP_TICKET_CORE_URL=...      # owl-out-app-ticket-core base URL — "api" mode only
OUTAPP_TICKET_BFF_URL=...       # owl-out-app-ticket (BFF) base URL — "api" mode only, used for check-link
OUTAPP_TICKET_SESSION_TOKEN=... # CS Tool session cookie (user_token) — "api" mode only
CS_URL=...                      # CS Tool ROOT URL, shared by all 5 browser_*.py modules — "browser"
                                 # mode only (defaults to QC). Each module goes to this root page
                                 # and clicks through the real CS Tool menu to reach its feature
                                 # (not a hardcoded deep-link goto(), and not env-configurable per
                                 # feature — see _navigate_to_<feature>() in each browser_*.py).
OUTAPP_TICKET_TEST_ZNS_PHONE=... # SĐT nhận ZNS cho TC-01 — "browser" mode only, defaults to
                                 # "84388838362" (an existing test ticket's phone) if unset
OUTAPP_TICKET_TEST_IMAGE_PATH=... # image file used for every document upload slot in the
                                  # submit-documents step — "browser" mode only, defaults to
                                  # ~/Downloads/bank_test.jpg if unset
OUTAPP_TICKET_SSO_EMAIL=...      # Microsoft SSO email auto-filled/auto-selected from the
                                 # account picker on re-login — "browser" mode only, defaults
                                 # to "trangtt2@vng.com.vn" if unset
```

`.mcp.json` (also gitignored but was tracked in earlier commits with placeholder tokens — check before assuming it's untracked) configures the Atlassian MCP server used by Claude Code sessions directly; it is separate from the `.env` credentials used by the CLI scripts/web app.

## Architecture

### Reused-CLI-as-library pattern

`apps/ce_workflow_agent/service.py`, `service_jira.py` import the `packages/ce_clients/testlink_api.py`/`jira_api.py` modules directly (`sys.path.insert` to reach `packages/ce_clients/`) and re-expose the same XML-RPC/REST calls as plain functions that return data instead of `print()`-ing and calling `sys.exit()`. Errors are raised as `TestLinkError`/`JiraError` for `app.py` to catch and turn into flash messages. **Never** duplicate TestLink/Jira/Confluence call logic in the web app — always wrap the `packages/ce_clients/` script.

### Two auth patterns — don't mix them up

- **TestLink**: XML-RPC with a `devKey` param on every call (`DEV_KEY = {"devKey": ...}`).
- **Jira & Confluence**: REST with `Authorization: Bearer <PAT>` — these are Data Center instances, not Cloud, so Basic Auth (email+token) does not work.

### TestLink server quirks (workarounds live in `apps/ce_workflow_agent/service.py`)

This specific TestLink server does not behave like the vanilla XML-RPC API in several ways — do not assume the API docs are accurate for this server:

- `tl.deleteBuild` / `tl.updateBuild` / `tl.getTestPlanByID` do not exist on this server (`Fault -32601`). Plan name lookups go through `getProjectTestPlans` + filter by id instead.
- `getTestCasesForTestPlan` silently **ignores** `testsuiteid`/`buildid` filter params and always returns every case in the plan — filtering by suite/build has to happen client-side (`list_case_ids_for_suite()` cross-references `getTestCasesForTestSuite`; build filtering uses the `exec_on_build` field on each case).
- Suite/case list endpoints return **inconsistent shapes** depending on element count: `''` for zero, a flat dict of the single item for one, a dict keyed by id for multiple. Always normalize through `_as_suite_list()` — don't add ad-hoc `isinstance(x, dict)` checks elsewhere.
- The full TestLink project has ~9,000 test suites; recursively walking the whole tree (there's no single-call "get full tree" method) takes ~16 minutes. Suite pickers are intentionally scoped to the `"63 ES Product - Customer Experience"` subtree only (`CE_ROOT_SUITE_PATH` in `service.py`), cached in-process for 6 hours. Don't widen this scope without re-checking the time cost.
- Creating a plan whose name contains the literal substring `[OPF][UO]` (`app.py`'s `/plans/new` handler) silently triggers a bulk side effect: it looks up the `"63 ES Product - Customer Experience"` suite and auto-adds every test case in it to the new plan. This is why the team's plan naming convention is always `[OPF][UO] - Regression - Sprint {X}` — the bracket string is a magic trigger, not just a label.

### CE Knowledge assistant (`assistant.py` orchestrates) — Confluence is the single source

There used to be a local KB markdown tier (`service_kb.py`) read ahead of Confluence, but it was hand-copied from the same Confluence pages — two sources of the same content drifted out of sync, so it was removed. `assistant.gather_context()` now always queries Confluence directly.

- **`service_confluence.py`**: queries use extracted keywords (`extract_keywords()`), not the raw question — sending a full sentence as a CQL phrase returns 0 results. Search is restricted to Confluence spaces `PD`/`DOCS` only; an unscoped search once surfaced an unrelated sensitive page from another space. `search_pages`/`get_page_text` cache results in-process for 2 hours (`_CACHE_TTL`) so repeated/similar questions don't pay a fresh API round-trip each time — Confluence content doesn't change minute-to-minute, so a short staleness window is an acceptable trade for latency.
- `llm.py` shells out to `claude -p` (headless Claude Code CLI) rather than calling the Anthropic API directly, so no `ANTHROPIC_API_KEY` is needed — but each call takes ~10-30s (KB Q&A) to ~1-2min (test checklist generation, longer timeout via `CHECKLIST_TIMEOUT_SECONDS`), only works on a machine with Claude Code logged in, and burns the operator's personal Claude quota rather than API billing.
- The LLM is instructed to self-report which sources it actually used via a hidden `===NGUỒN_ĐÃ_DÙNG===` marker line; `app.py`'s `_title_used()` does a lenient substring match (not exact) to filter the displayed source list, since the model doesn't reliably copy labels verbatim.

### Main Feature docs are static, not AI-generated per request

`MAIN_FEATURES` in `app.py` maps a slug to a curated `.md` file in `apps/ce_workflow_agent/docs/features/` (`outapp_ticket.md`, `freeze_balance.md`, etc.), each following a fixed structure (`# Knowledge` → `## Tổng quan` / `## Kiến trúc & Service liên quan` / `## API Endpoints` / `## Database` → `# Test` → `# Nguồn tài liệu`). `service_docs.py` parses these by top-level `# ` heading into a dict for the template. When asked to write a new one of these, match the existing files' structure/depth rather than inventing a new shape — check `apps/ce_workflow_agent/docs/features/money_recovery.md` as the reference example. Every table block in these files must be one continuous run of `|...|` lines with **no blank line** between the header/separator and the data rows (or between two rows) — a blank line splits it into a second, header-less block that `markdown`'s `tables` extension silently fails to parse, rendering as raw pipe-text instead of an HTML table (happened once in `outapp_ticket.md`/`freeze_balance.md`, fixed by removing the stray blank lines).

**Staleness badge**: `_check_staleness()` in `app.py` (cached 2h per slug, same TTL pattern as `service_confluence.py`) compares each doc's own last-modified date — `max(git log date, filesystem mtime)`, so uncommitted edits still count — against the newest `version.when` of the Confluence pages it cites in "Nguồn tài liệu" (via `service_confluence.get_page_last_modified()`, pageIds extracted by `service_docs.extract_confluence_page_ids()`). If Confluence is newer, `feature_detail.html` shows a warning banner. This is advisory only — it doesn't auto-update the doc, and it can't see `/display/SPACE/Title`-style Confluence links (no pageId to resolve without an extra title-search call, not worth it for a soft warning). Deliberately chosen over an LLM-diff cron job to avoid a second content source that itself needs upkeep, consistent with why the local KB tier was removed from the CE Knowledge assistant (see above).

### Test Design Assistant (`/test-design`)

Fetches a Jira ticket's summary/description, feeds it through the same `assistant.gather_context()` used by CE Knowledge for domain context, then calls `llm.generate_test_checklist()`. Output must follow the team's fixed checklist convention: exactly two **bold** (not heading) labeled sections, `**1/ Feature test**` then a blank line then `**2/ Regression test**` — never use `---` as a separator here, it gets misparsed as a Setext heading underline by some renderers and corrupts the preceding bullet.

After generation, the checklist is only held client-side (a JS variable in `test_design.html`) — "Chỉnh sửa" → "Lưu chỉnh sửa" round-trips the edited text through `/test-design/preview` purely to re-render markdown to HTML, nothing is persisted server-side. The only real write is "Đăng comment lên Jira" (`/test-design/comment`), which posts the current client-side text as a Jira comment via `service_jira.add_comment`.

### Main Feature "Run" button on `/features/{slug}` — mostly a UI demo, except TC-01

`REGRESSION_CASES` in `app.py` feeds a regression case table on the feature detail page, now populated for all 5 CSTool features (`outapp-ticket`, `freeze-balance`, `money-recovery`, `user-query`, `tpe-transaction`). Any case without an `"automated"` key still just simulates a pass/fail result client-side (`Math.random()` in `feature_detail.html`) to demo the UI — no real system is called, nothing is persisted.

`TC-01` (`"automated": True`) is the exception, and it runs in **either of 2 independent modes** the operator picks per-run via a radio toggle in `feature_detail.html` (`mode=api` / `mode=browser`, sent as a form field to all 3 routes below):

- **`api`** — calls `owl-out-app-ticket-core` directly via `service_outapp.py` / `packages/ce_clients/outapp_ticket_api.py` (same "Reused-CLI-as-library" pattern as TestLink/Jira/Confluence). Fast, no window, needs `OUTAPP_TICKET_CORE_URL`/`BFF_URL`/`SESSION_TOKEN`. **Never verified against the live system** — `OUTAPP_STATUS_PENDING`/`OUTAPP_STATUS_DONE` in `app.py` and the response field names in `service_outapp.py` are still best guesses from the Confluence API description. It also doesn't support the document-submit step at all (no browser tab to upload files through) — `/submit-documents` returns a 400 immediately for this mode.
- **`browser`** — drives a real, **visible** Chromium window (`browser_outapp.py`, Playwright `async_api`, `headless=False`) that operates CS Tool exactly like a human tester would. **Fully verified end-to-end against the live QC CS Tool** (2026-07-29), including a complete real run through all 3 buttons in sequence reaching "Hoàn thành" — every selector in `create_ticket()`/`submit_documents()`/`approve_ticket()` was dug out of the real DOM (see the file's own docstring and its detailed function-level comments for what was learned along the way, e.g. the modal needs 4 fields not 2, the hash link only copies via an icon, the approve button is labeled "Chấp thuận" not "Chấp nhận"). Needs `CS_URL` and `playwright install chromium` (one-time, beyond `pip install`).

Browser mode renders **3 buttons**, dispatched server-side in `app.py` by the `mode` field:

- "① Tạo ticket" (`POST .../create`) — creates the ticket by capturing the real response of `POST .../api/ticket/create` (not by re-searching the list afterward — that approach once misread a stale ticket when several same-type tickets existed), then automatically opens the hash link in a **new tab right next to the CS Tool tab** in the same visible window (`_session.submit_page`) — the operator doesn't have to find/click the link themselves.
- "② Submit chứng từ" (`POST .../submit-documents`) — automates the whole document-upload step on that tab: picks "Lịch sử giao dịch ngân hàng", then loops (`_run_document_stages()` in `browser_outapp.py`) uploading the same test image (`OUTAPP_TICKET_TEST_IMAGE_PATH`, defaults to `~/Downloads/bank_test.jpg`) into every `input[type=file]` slot the form currently shows, clicking "Tiếp tục" and verifying against the real `.../api/outapp-ticket/upload-file` network response (`return_code == 1`) each round, until a round finds zero slots. The number of stages and slots per stage is **not hard-coded** — it varies per user depending on real conditions (balance, linked bank, ...), so the code discovers whatever CS Tool actually renders for this ticket rather than assuming a fixed shape (previously assumed a fixed 2-stage flow: 2 bank-verification photos then 2 ID-card sides + 1 selfie — this broke for users whose form needed a different stage/slot count). Capped at `MAX_DOCUMENT_STAGES` (6) as a runaway-loop guard. The request for a whole stage's images only fires when its "Tiếp tục" button is clicked, not per-image right after `set_input_files()` — the code waits for that click before checking responses.
- "③ Kiểm tra & Duyệt" (`.../check-and-approve`) — `approve_ticket()` searches the list by `user_id` (the search box doesn't accept a ticket ID), matches the row by `ticket_id` text, clicks that row's "Xử lý" button (opens a **new tab** with the ticket detail page, not an inline action). Before approving, it reads back `Loại yêu cầu`/`Trạng thái`/the `Chứng từ` section on that detail page and aborts with a clear error if anything looks wrong (wrong request type, ticket not yet at "Chờ xử lý", or no documents found) — see `_read_labeled_value()`'s docstring for the antd form DOM quirk this depends on (label and value live in sibling columns of the same `.ant-form-item-row`, not as direct siblings of the `<label>` itself). It then fills the `#basic_comment` textarea with "Oke" and clicks the real submit button (there's a same-labeled accordion-toggle button too, disambiguated via `button[type=submit]`), confirming the post via the real `POST .../api/ticket/comment` response (`return_code == 1`) — only then does it click "Chấp thuận" and confirm "Đồng ý" on the resulting dialog. Reads the "Trạng thái" field back from the same detail page afterward.

Implementation notes:

- The Playwright context and Chromium browser are a single process-wide singleton in `browser_shared_session.py`'s `shared_browser`, launched lazily and kept open (not closed after each call) so the window and CS Tool login persist across the ①②③ sequence and beyond — only shows a visible window when uvicorn runs on the same machine as whoever is watching. Login session persists across server restarts via `storage_state` saved to `.playwright_outapp_state.json` (gitignored); SSO session itself expires roughly daily regardless (Microsoft account-picker still speeds re-login up — no email/password re-entry needed, just the biometric/PIN/security-key step) — first run (or first run after expiry) needs a manual login in the visible window (waits up to 5 minutes, `_ensure_logged_in()` auto-clicks through "Login" + the account picker for the user). Chromium is launched with `slow_mo=BROWSER_SLOW_MO_MS` (default 300ms, per-operator request) — every Playwright action (click/fill/...) across all 5 modules gets that extra pause so someone watching the visible window can actually follow each step, not just see the end result.
- `REGRESSION_CASES["outapp-ticket"][0]["test_steps"]` entries carry a `"key"` (`"create"`/`"submit"`/`"approve"`) that ties each documented step to whichever button's real result should overwrite its actual/status cells — see `recomputeStatus()`/`setRowsByKey()` in `feature_detail.html`. Steps without a `key` are static reference values from the last real verification run, editable by hand via the per-row dropdown.
- Any `REGRESSION_CASES` entry with an `"automated"` key can also carry `"verified": "YYYY-MM-DD"` — a hand-typed, optional, structured record of when that case's automation was last confirmed against the real CS Tool. This is the **authoritative** source for that fact; the "Verify qua browser automation thật (ngày) — ..." paragraphs in `docs/features/*.md` (see the "When adding a 6th module" bullet below) remain narrative/historical only, not a second source to keep in sync. `_regression_case_staleness()` in `app.py` reads it and shows a warning badge in `feature_detail.html`'s regression tab if it's been over `REGRESSION_STALENESS_DAYS` (60) days — see `docs/superpowers/specs/2026-08-21-regression-staleness-badge-design.md`. No backfill exists for older cases; the field is only ever set going forward as engineers verify a case for real.

### The other 4 CSTool modules — `"automated": "single"` pattern

`freeze-balance`, `money-recovery`, `user-query`, and `tpe-transaction` don't have Out-App Ticket's multi-actor hash-link flow — each is either a single create action (no separate "submit as a different user" step) or a pure read/lookup, so they use a simpler one-button pattern instead of ①②③:

- `"automated": "single"` on a `REGRESSION_CASES` entry renders one **"▶ Run"** button (`runSingleAutomatedCase()` in `feature_detail.html`) that `POST`s to `/features/{slug}/regression/{tc_id}/run` — no `mode` toggle, no api-vs-browser choice, always drives the real visible Chromium window.
- Each module has its own `browser_<feature>.py` (`browser_freeze.py`, `browser_recovery.py`, `browser_userquery.py`, `browser_tpe.py`), same shape as `browser_outapp.py`: a `_Session` singleton, a `_ensure_logged_in()`, one action function (`create_ticket()` / `create_request()` / `search_profile()` / `search_transactions()`) that raises a module-specific `Error` class, and a debug screenshot+HTML dump on any exception or timeout.
- All 5 modules share the same Chromium browser window and context via `browser_shared_session.py`'s `shared_browser` singleton — each gets its own named tab via `get_page(name)` so they can navigate independently without disrupting each other (e.g. module A on a detail page, module B on a list page). Login session persists across all modules and server restarts via `storage_state` saved to `.playwright_outapp_state.json` (gitignored; yes, still named after the first module written — not worth a rename now that 5 modules depend on the exact path). SSO still expires roughly daily; all 5 modules now start entry navigation from the CS Tool root page and click through the real menu/search to reach their feature (see the `_navigate_to_<feature>()` helpers and the dedicated bullet on this below) — `_ensure_logged_in()` polls (`wait_for` + re-`goto` to root in a loop, ~5 min total) rather than waiting once, since a fresh SSO login can land back on the root page mid-poll.
- Every module wraps its action in `asyncio.wait_for(..., timeout=300-360)` — a headed Chromium window that loses OS focus can make a Playwright action hang forever with no exception, which previously took a 40-minute stuck request to diagnose (`browser_outapp.py`'s Trust Thẻ case) before this guard existed.
- On failure, every module's action (wrapped via `browser_trace.traced_action(...)`) also leaves a `_debug_<feature>_trace.zip` next to the existing screenshot/HTML dump — open it with `playwright show-trace apps/ce_workflow_agent/_debug_<feature>_trace.zip` for an action-by-action timeline (network, console, DOM snapshots), useful for exactly the kind of hang described above. Nothing is written on a successful run. See `docs/superpowers/specs/2026-08-20-browser-automation-tracing-design.md`.
- **When adding a 6th module**: use the `automating-antd-apps` personal skill (`~/.claude/skills/automating-antd-apps/`) for the generic Playwright/antd exploration technique (locating antd Select by label instead of its auto-generated `rc_select_N` id, excluding hidden dropdown panels, `exact=True` on ambiguous button text, reading antd Descriptions per-container instead of zipping two lists) — that skill is intentionally generic/reusable and doesn't know about this repo. This section is the repo-specific half: wire the new module in as `browser_<feature>.py` that (1) imports `browser_shared_session` and (2) uses `shared_browser.get_page(name)` to get its own named tab in the shared browser (follow `browser_freeze.py` as your reference for the pattern), add a `REGRESSION_CASES` entry with `"automated": "single"`, add the `POST /features/{slug}/regression/{tc_id}/run` route, and add a "Verify qua browser automation thật (ngày) — ..." paragraph to that feature's `docs/features/*.md` documenting what the live DOM actually showed vs what the doc assumed.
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

### TC Request Queue (`/tc-requests`) — a backlog, not an automation pipeline

`service_tc_requests.py` is a small SQLite-backed CRUD service (same structural pattern as
`service_notes.py`) letting an operator describe a desired new automated regression testcase
directly on the web app. It **only stores and displays requests** — it never generates, wires, or
runs any `browser_<feature>.py` / `REGRESSION_CASES` code, and there is no daemon/cron picking
requests up automatically (this repo/environment has none). A request gets resolved by a human
opening a real Claude Code session, working through the exact same manual process described in
the "When adding a 6th module" section above (with the user reviewing before anything runs
against live CS Tool), and then recording the outcome back onto the request via
`update_status()` (`done` + a `result_note` describing what was added, or `rejected` + a reason).
See `docs/superpowers/specs/2026-08-21-tc-request-queue-design.md` for the full design rationale,
including why a fully autonomous generate-and-run pipeline was explicitly rejected.

## Testing convention

Run the automated suite first:

```bash
.venv/bin/python -m unittest discover -s apps/ce_workflow_agent -p 'test_*.py'
.venv/bin/python -m compileall -q apps/ce_workflow_agent packages/ce_clients
git diff --check
```

For route/UI changes, also start uvicorn, log in with `curl` or a browser, open the
affected route, and check the server log for tracebacks. Browser automation against
the real CS Tool is not covered by unit tests and must be verified in the visible
Chromium window on QC.
