# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this repo is

A small monorepo: `apps/` for deployable applications, `packages/` for shared libraries they import — plain filesystem convention, no workspace tooling (uv/poetry workspaces), since the CLI scripts are stdlib-only and there's a single small app.

1. **`packages/ce_clients/`** — 3 standalone CLI scripts (`testlink_api.py`, `jira_api.py`, `confluence_api.py`), Zalopay Customer Experience (CE) team tools to operate TestLink, Jira, and Confluence from the command line or via Claude Code skills. Also imported as a library by the web app (see "Reused-CLI-as-library pattern" below).
2. **`apps/ce_workflow_agent/`** — a FastAPI web app ("CE Agent") that wraps those same three integrations plus an AI knowledge assistant, giving non-technical QC/CS staff browser access without needing Claude Code.

The skills that drive Claude Code sessions in this repo (`ce-knowledge-base`, `jira-ce`, `testlink-ce`) live at `~/.claude/skills/<name>/` (user-level, outside this repo) — the `.skill` files in `skills-export/` are packaged zip exports, not the live source. The `testlink-ce` skill hardcodes the invocation path `python3 packages/ce_clients/testlink_api.py ...` — if `packages/ce_clients/` ever moves again, that skill file needs updating too, it won't just work via relative imports. The `ce_workflow_agent` web app's CE Knowledge assistant no longer uses a local KB file — it queries Confluence directly (see below); the `ce-knowledge-base` skill above is a separate, unrelated consumption path.

## Commands

There is no build step, lint config, or test suite in this repo — verification is done by running the app and hitting routes with `curl` (see "Testing convention" below).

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

`MAIN_FEATURES` in `app.py` maps a slug to a curated `.md` file in `apps/ce_workflow_agent/docs/features/` (`outapp_ticket.md`, `freeze_balance.md`, etc.), each following a fixed structure (`# Knowledge` → `## Tổng quan` / `## Kiến trúc & Service liên quan` / `## API Endpoints` / `## Database` → `# Test` → `# Nguồn tài liệu`). `service_docs.py` parses these by top-level `# ` heading into a dict for the template. When asked to write a new one of these, match the existing files' structure/depth rather than inventing a new shape — check `apps/ce_workflow_agent/docs/features/money_recovery.md` as the reference example.

### Test Design Assistant (`/test-design`)

Fetches a Jira ticket's summary/description, feeds it through the same `assistant.gather_context()` used by CE Knowledge for domain context, then calls `llm.generate_test_checklist()`. Output must follow the team's fixed checklist convention: exactly two **bold** (not heading) labeled sections, `**1/ Feature test**` then a blank line then `**2/ Regression test**` — never use `---` as a separator here, it gets misparsed as a Setext heading underline by some renderers and corrupts the preceding bullet.

After generation, the checklist is only held client-side (a JS variable in `test_design.html`) — "Chỉnh sửa" → "Lưu chỉnh sửa" round-trips the edited text through `/test-design/preview` purely to re-render markdown to HTML, nothing is persisted server-side. The only real write is "Đăng comment lên Jira" (`/test-design/comment`), which posts the current client-side text as a Jira comment via `service_jira.add_comment`.

### Main Feature "Run" button on `/features/{slug}` is a UI demo, not real automation

`REGRESSION_CASES` in `app.py` (currently only populated for `outapp-ticket`) feeds a regression case table on the feature detail page. Its "Run" button only simulates a pass/fail result client-side to demo the UI — it doesn't call TestLink, doesn't execute anything, and doesn't persist a result. Don't mistake it for a real test-execution integration when extending this page.

## Testing convention

Since there's no automated test suite, changes to `apps/ce_workflow_agent/` are verified by: start uvicorn in the background (`nohup ... &`, `disown`), `curl` a login to get a session cookie, then `curl` the affected route(s) and `grep` for expected content, then check the server log for tracebacks. A "connection refused" on the very first curl right after starting uvicorn is a known flaky timing issue, not a real failure — just retry once.
