# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this repo is

A small monorepo: `apps/` for deployable applications, `packages/` for shared libraries they import — plain filesystem convention, no workspace tooling (uv/poetry workspaces), since the CLI scripts are stdlib-only and there's a single small app.

1. **`packages/ce_clients/`** — standalone CLI scripts (`testlink_api.py`, `jira_api.py`, `confluence_api.py`, `outapp_ticket_api.py`), Zalopay Customer Experience (CE) team tools to operate TestLink, Jira, Confluence, and (partially — see the TC-01 note below) the Out-App Ticket system from the command line or via Claude Code skills. Also imported as a library by the web app (see "Reused-CLI-as-library pattern" below).
2. **`apps/ce_workflow_agent/`** — a FastAPI web app ("CE Agent") that wraps those same three integrations plus an AI knowledge assistant, giving non-technical QC/CS staff browser access without needing Claude Code.

The skills that drive Claude Code sessions in this repo (`ce-knowledge-base`, `jira-ce`, `testlink-ce`) live at `~/.claude/skills/<name>/` (user-level, outside this repo) — the `.skill` files in `skills-export/` are packaged zip exports, not the live source. The `testlink-ce` skill hardcodes the invocation path `python3 packages/ce_clients/testlink_api.py ...` — if `packages/ce_clients/` ever moves again, that skill file needs updating too, it won't just work via relative imports. The `ce_workflow_agent` web app's CE Knowledge assistant no longer uses a local KB file — it queries Confluence directly (see below); the `ce-knowledge-base` skill above is a separate, unrelated consumption path.

## Cấu trúc thư mục `apps/ce_workflow_agent/` (từ 2026-11-12)

Code Python chia thành 3 package; **tên file không đổi**, nên mọi tên module nhắc trong tài liệu này
(`browser_outapp.py`, `service_jira.py`, `regression_core.py`, `llm.py`, ...) nằm ở package tương ứng dưới đây:

| Thư mục | Chứa |
|---|---|
| `app.py` (gốc) | Entry point (`app:app`, ~630 dòng): tạo FastAPI app, session middleware, login/logout, `include_router` các router, re-export tên để test dùng `webapp.<name>` |
| `web_core.py` (gốc) | Jinja `templates`, `render`, `flash`, `require_login`, `NotAuthenticated` |
| `web_shared.py` (gốc) | Helper và hằng dùng chung giữa nhiều router (`*_TC_CONFIG`, `*_TC_OVERRIDE_FIELDS`, `_grouped_regression_cases`, `_require_test_user_id`, `_test_design_file`, ...) |
| `routers/` | Một file một nhóm URL: `features` (trang /features chung: chi tiết, test design, test data, bug, ~550 dòng) cùng các router chạy regression theo module CS Tool `features_outapp`, `features_freeze`, `features_recovery`, `features_user_query`, `features_tpe`, `features_chat`; và `data_test`, `overview`, `qc_report`, `test_plan`, `jira`, `kb`, `notes`, `plans` (TestLink), `quality_time_machine`, `tc_requests`, `test_design`, `tools`. Mỗi file có `router = APIRouter()` |
| `config/` | Dữ liệu tĩnh: `features.py` (MAIN_FEATURES), `regression_cases.py` (REGRESSION_CASES + hàm dựng bước mẫu), `tc_configs.py`, `test_data_guide.py` |
| `app_paths.py` (gốc) | `APP_DIR`, `REPO_ROOT` — module nào cần đường dẫn đều import từ đây, **không** dùng `Path(__file__)` |
| `services/` | `service*.py`, `assistant.py`, `llm.py` — gọi TestLink/Jira/Confluence/gRPC/SQLite, LLM |
| `automation/` | `browser_*.py` (Playwright), `regression_*.py`, `*_fixture.py`, `*_form.py`, `test_fixture.py` (thư viện, không phải test) |
| `tests/` | toàn bộ `test_*.py` |
| `templates/`, `static/`, `docs/`, `proto/`, `grpc_stubs/`, `https/` | giữ nguyên chỗ cũ |

Import dùng dạng `from services import service_jira as jsvc` / `from automation import browser_outapp`
(test vẫn `import app as webapp` rồi patch qua alias của module service). Dữ liệu chạy (`.data/`, `.playwright_*_state.json`,
`_debug_*`) vẫn nằm ở `apps/ce_workflow_agent/` vì `APP_DIR` trỏ về thư mục chứa `app.py`.
Lệnh chạy web app, chạy test và CI **không đổi**.

**Quy tắc khi viết test patch handler:** patch tên *ở module nơi hàm được gọi*, không phải `app`. Ví dụ
`patch.object(feature_routes, "render")` (với `from routers import features as feature_routes`), không phải
`patch.object(webapp, "render")`. Tên định nghĩa trong `web_shared` mà cả `web_shared` lẫn `routers/features.py` cùng dùng
(`_require_test_user_id`, `_test_design_file`) phải patch ở module web_shared **và** ở module router đang gọi nó (ví dụ `routers.features_recovery`). Patch lệch module khiến handler chạy thật
(có thể mở Playwright) — gặp test treo thì kiểm tra đích patch trước.

## Vận hành: smoke, sao lưu, lint (từ 2026-11-12)

- **Smoke CS Tool** (`apps/ce_workflow_agent/smoke_canary.py`): chạy locator canary headless, chỉ đọc, 5 trang CS Tool; lưu lịch sử
  `.data/smoke_history.jsonl` (xem `GET /tools/locator-canary/history`). Exit 0 ok · 1 UI đổi (drift/lỗi) · 2 phiên SSO hết hạn
  (không phải lỗi code). Chạy tay: `packages/ce_clients/smoke_canary.sh`; có plist launchd `vn.zalopay.ce-agent-smoke` (T2–T6 09:00, **chưa cài**).
- **Sao lưu `.data/`** (`packages/ce_clients/backup_data.sh`): chép sqlite an toàn ra `~/Documents/ai-suport-backups/`, giữ 14 bản, bỏ qua file
  phiên đăng nhập. plist `vn.zalopay.ce-agent-backup` (hằng ngày 12:30, **chưa cài**). Khôi phục: tắt web app rồi chép lại vào `.data/`.
- **Cửa sổ robot theo cửa sổ web app** (`automation/robot_window.py`, `routers/robot_window.py`, `templates/_robot_window.html`): trước mỗi POST `.../regression/...` trang gửi `screenX/Y, outerWidth/Height` tới `POST /robot-window`; server dùng CDP `Browser.setWindowBounds` thu nhỏ (mặc định 760x520) và đặt cửa sổ Chromium thật vào góc phải-dưới cửa sổ web app (đặt lại cả khi cửa sổ đã mở). **Từ 2026-12-01 mặc định là `BROWSER_WINDOW=max` (cửa sổ robot toàn màn hình)**: cửa sổ thu nhỏ làm CS Tool đổi sang layout mobile, locator (modal KYC, ô tìm kiếm) timeout giả. `BROWSER_WINDOW=webapp` mới bật lại cách thu nhỏ vào góc web app; `=corner` đặt theo màn hình. Đã verify Chromium thật: vào đúng vị trí, sidebar CS Tool không thu gọn.
- **Luồng đầu ngày `ce-daily`** (skill `~/.claude/skills/ce-daily`, script `packages/ce_clients/daily_run.sh`, plist `vn.zalopay.ce-agent-daily` T2–T6 10:00, **chưa cài**): quét chỉ ticket QC PIC = user ở **In Test** (soạn checklist nếu chưa có, chạy tiếp round, verify bug); ticket Ready For Testing do user tự chuyển bằng tay, robot chỉ liệt kê, ghi `docs/daily/YYYY-MM-DD.md` (chờ duyệt / đã làm / kế hoạch / vướng mắc). Robot tự làm: soạn checklist, chạy round + comment round (không transition ticket nào); **chờ user duyệt**: comment checklist lên Jira (đổi `Duyệt checklist` trong `docs/tickets/<KEY>.md` thành ✅), comment Pass, close bug, `ce-ticket-report`. `daily_run.sh` chỉ cấp allowlist công cụ (không xoá, không close bug).
- **Lint**: `ruff check .` (cấu hình `ruff.toml`, chỉ lỗi thật: tên chưa định nghĩa, import thừa, cú pháp); chạy trong CI trước unittest.
- **Skill**: bản sao lưu ở `skills-export/` (xem README trong đó); nguồn thật vẫn là `~/.claude/skills/`.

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
- `/kb` streams: the page itself never calls the LLM; `kb.html`'s JS reads `GET /kb/stream?q=` (Server-Sent Events, read via `fetch` so it can be aborted) — a `sources` event right after the Confluence lookup (~0.5s when cached), `delta` events with raw answer text as `claude -p --output-format stream-json --include-partial-messages` produces it (`llm._stream_claude()`, first text ~14s), then `done` with the rendered HTML and only the pages the model actually used. Text after the sources marker is never streamed (`_visible_answer()` holds back a marker-length tail). All LLM markdown (KB answer, Test Design checklist render/preview) goes through `_render_llm_markdown()` → `llm.normalize_markdown_lists()`, because Python-Markdown (unlike GFM) needs a blank line before a list and the model often writes `"Ý chính:\n- a"` with none.
- The LLM is instructed to self-report which sources it actually used via a hidden `===NGUỒN_ĐÃ_DÙNG===` marker line; `app.py`'s `_title_used()` does a lenient substring match (not exact) to filter the displayed source list, since the model doesn't reliably copy labels verbatim.

### Main Feature docs are static, not AI-generated per request

`MAIN_FEATURES` in `app.py` maps a slug to a curated `.md` file in `apps/ce_workflow_agent/docs/features/` (`outapp_ticket.md`, `freeze_balance.md`, etc.), each following a fixed structure (`# Knowledge` → `## Tổng quan` / `## Kiến trúc & Service liên quan` / `## API Endpoints` / `## Database` → `# Test` → `# Nguồn tài liệu`). `service_docs.py` parses these by top-level `# ` heading into a dict for the template. When asked to write a new one of these, match the existing files' structure/depth rather than inventing a new shape — check `apps/ce_workflow_agent/docs/features/money_recovery.md` as the reference example. Every table block in these files must be one continuous run of `|...|` lines with **no blank line** between the header/separator and the data rows (or between two rows) — a blank line splits it into a second, header-less block that `markdown`'s `tables` extension silently fails to parse, rendering as raw pipe-text instead of an HTML table (happened once in `outapp_ticket.md`/`freeze_balance.md`, fixed by removing the stray blank lines).

**Test Design tab** (`📐 Test Design`; tab order is Knowledge, Test Process, Test Design (hidden when the feature has no test design file), `🔁 Automation Test` — the old "Update Data" tab now lives inside Automation Test as a collapsed "⚙️ Dữ liệu test" `<details id="datatest-section">`, and `?tab=datatest` links open Automation Test with it expanded (`open_test_data`) (formerly "Regression test"; route/tab key is still `regression`), `?tab=testdesign`): renders
`apps/ce_workflow_agent/docs/features/test_design/<same file name as the feature doc>.md` via
`service_docs.load_test_design()` — the full use case / scenario / testcase design for that feature
(kept out of the main feature doc because the testcase tables are ~95 rows × 12 columns). These
files are the **source of truth** for the test design; the "CS Tool – Test Design 5 tính năng" Claude
Doc is only where the user reviews/comments, and any tab finalized or edited there must be synced
back into the matching file. `load_test_design()` escapes raw `<` before markdown rendering because
testcase data deliberately contains strings like `<script>alert(1)</script>` and the template uses
`|safe`. Features without a file show "Chưa có test design cho tính năng này". The web tab (view and editor) hides everything before `## Nghi lỗi phát hiện khi khảo sát` and the `## Phân tích nghiệp vụ` section (`service_test_design.web_hidden_indexes()` / `web_markdown()`); the file keeps them and the editor sends those blocks back untouched (`web_hidden` flag), so saving never drops them. Above the toolbar the tab shows stat cards/bars (use case, scenario, testcase, suspected bugs, open questions, and for TC-FB/TC-MR "Đã tự động" = approved ∩ handlers) computed per request by `service_test_design.design_stats()` (tables found by `##` section, not column names — files differ) via `app._test_design_stats()`. The tab is editable
in place ("✏️ Chỉnh sửa" → every table cell becomes an input, prose sections become markdown
textareas, "💾 Lưu"): `GET /features/{slug}/test-design.json` / `POST .../test-design/save` via
`service_test_design.py`, which splits the file into heading / prose / table blocks so
`serialize(parse(text)) == text` byte-for-byte (a unit test enforces this on every real file). Save
only lets cell values, row add/delete and prose change — headings, block order, table headers and
column count are rejected (400) — refuses with 409 if the file's sha256 changed since the editor
loaded, and copies the previous version to `.data/test_design_history/<file>/<timestamp>-<user>.md`
before an atomic replace. Cells are sanitized (`|` → `/`, newlines → space) so tables can't break. Files still on the
pre-review v1 format carry a "Bản v1 – chưa rà soát" note at the top; v2 rules: every "Dữ liệu &
tiền điều kiện" cell spelled out in full (no codes like D-FB-01), Automation / Duyệt columns, and no
permission/RBAC testcases (deferred to a separate phase).

**Staleness badge**: `_check_staleness()` in `app.py` (cached 2h per slug, same TTL pattern as `service_confluence.py`) compares each doc's own last-modified date — `max(git log date, filesystem mtime)`, so uncommitted edits still count — against the newest `version.when` of the Confluence pages it cites in "Nguồn tài liệu" (via `service_confluence.get_page_last_modified()`, pageIds extracted by `service_docs.extract_confluence_page_ids()`). If Confluence is newer, `feature_detail.html` shows a warning banner. This is advisory only — it doesn't auto-update the doc, and it can't see `/display/SPACE/Title`-style Confluence links (no pageId to resolve without an extra title-search call, not worth it for a soft warning). Deliberately chosen over an LLM-diff cron job to avoid a second content source that itself needs upkeep, consistent with why the local KB tier was removed from the CE Knowledge assistant (see above).

**Keep the doc in sync whenever `REGRESSION_CASES` changes** — but the two sections serve different audiences, so update them differently, not identically:

- **`## Checklist regression — ...`** (under `# Regression test`): the TC-tied summary. Reference TC ids directly here (e.g. "TC-07 và TC-09: ..."), grouped by business area, so it stays a map from `REGRESSION_CASES` to what's actually automated.
- **`## Quy trình test/check qua CXM Tool`** (under `# Test`, the "🧪 Test Process" tab): a **manual testing walkthrough for someone who has never used this CS Tool screen**, independent of which TCs are automated — do **not** reference TC ids here. Structure it as lettered sections (`### A. <action>`, `### B. ...`) each with plain numbered steps (`1. Click X`, `2. Verify Y`), covering every testable action in the feature (including the ones with no automation yet) — match `user_query.md`'s current shape as the reference example. No dated bug-hunting chronology in either section — that belongs in code comments/docstrings (e.g. `browser_userquery.py`), not operator-facing docs.

Both sections are operator-facing summaries of the feature's testable surface; letting either drift from reality (as happened with `user_query.md` describing a shared-UserID TC-17/18/19 design well after it changed, and separately with a confusing duplicate-lettered Test Process mixing TC ids into what should be a plain manual guide) defeats their purpose.

### Overview page (`/overview`) — default landing page

"🏠 Tổng quan" (top of the sidebar, logo target, default after login; TestLink stays at `/`).
Every number is recomputed per request from local sources only — testcase/`BUG-x-n` counts from
`docs/features/test_design/*.md` (`service_overview.py`), automated count = cases with a Run
button via `_grouped_regression_cases()` (`_automated_case_count()`), run stats from
`service_regression_runs` — never hard-code numbers here. Runs are recorded in `regression_runs.sqlite3` for TC-FB/TC-MR (`_run_test_design_case`) and, since 2026-10-06, for every Thông tin tài khoản / Thông tin giao dịch Run via `_recorded_run()` (also feeds each legacy case's "Lần chạy gần nhất"); Quản lý chứng từ's ①②③ routes are recorded too (`step_label`/`final`): ③ always records the run, ① and ② only record when they FAIL, so a half-finished run never shows PASS. See
`docs/superpowers/specs/2026-10-05-overview-dashboard-design.md`.

### Test Design Assistant (`/test-design`)

Shown in the sidebar/page title as **"Design Checklist"** (renamed so it isn't confused with the
per-feature `📐 Test Design` tab); the route, template and code names still say `test-design`.

Fetches a Jira ticket's summary/description, feeds it through the same `assistant.gather_context()` used by CE Knowledge for domain context, then calls `llm.generate_test_checklist()`. Output must follow the team's fixed checklist convention: exactly two **bold** (not heading) labeled sections, `**1/ Feature test**` then a blank line then `**2/ Regression test**` — never use `---` as a separator here, it gets misparsed as a Setext heading underline by some renderers and corrupts the preceding bullet.

Writing style is also fixed in `TEST_DESIGN_SYSTEM_PROMPT` (`llm.py`): when the ticket is about a **specific CS Tool feature** (a screen, filter, button, form or CS/OP workflow) the model writes each case as a short **E2E flow** (action on the screen → what the user sees, e.g. "Chọn Nguồn = Call, bấm Tìm kiếm → danh sách chỉ còn ticket nguồn Call"); for tickets with no concrete CS Tool feature (BE/API/config/job) it writes ordinary AC-based cases. Either way each case is one short, plain bullet, with no long explanations and duplicate cases merged. Keep this in sync with the prompt if either changes.

After generation, the checklist is only held client-side (a JS variable in `test_design.html`) — "Chỉnh sửa" → "Lưu chỉnh sửa" round-trips the edited text through `/test-design/preview` purely to re-render markdown to HTML, nothing is persisted server-side. The only real write is "Đăng comment lên Jira" (`/test-design/comment`), which posts the current client-side text as a Jira comment via `service_jira.add_comment`.

### Main Feature "Run" button on `/features/{slug}` — mostly a UI demo, except TC-01

`REGRESSION_CASES` in `app.py` feeds a regression case table on the feature detail page, now populated for all 5 CSTool features (`outapp-ticket`, `freeze-balance`, `money-recovery`, `user-query`, `tpe-transaction`). Any case without an `"automated"` key still just simulates a pass/fail result client-side (`Math.random()` in `feature_detail.html`) to demo the UI — no real system is called, nothing is persisted.

`TC-01` (`"automated": True`) is the exception, and it runs in **either of 2 independent modes** the operator picks per-run via a radio toggle in `feature_detail.html` (`mode=api` / `mode=browser`, sent as a form field to all 3 routes below):

- **`api`** — calls `owl-out-app-ticket-core` directly via `service_outapp.py` / `packages/ce_clients/outapp_ticket_api.py` (same "Reused-CLI-as-library" pattern as TestLink/Jira/Confluence). Fast, no window, needs `OUTAPP_TICKET_CORE_URL`/`BFF_URL`/`SESSION_TOKEN`. **Never verified against the live system** — `OUTAPP_STATUS_PENDING`/`OUTAPP_STATUS_DONE` in `app.py` and the response field names in `service_outapp.py` are still best guesses from the Confluence API description. It also doesn't support the document-submit step at all (no browser tab to upload files through) — `/submit-documents` returns a 400 immediately for this mode.
- **`browser`** — drives a real, **visible** Chromium window (`browser_outapp.py`, Playwright `async_api`, `headless=False`) that operates CS Tool exactly like a human tester would. **Fully verified end-to-end against the live QC CS Tool** (2026-07-29), including a complete real run through all 3 buttons in sequence reaching "Hoàn thành" — every selector in `create_ticket()`/`submit_documents()`/`approve_ticket()` was dug out of the real DOM (see the file's own docstring and its detailed function-level comments for what was learned along the way, e.g. the modal needs 4 fields not 2, the hash link only copies via an icon, the approve button is labeled "Chấp thuận" not "Chấp nhận"). Needs `CS_URL` and `playwright install chromium` (one-time, beyond `pip install`).

Browser mode renders **3 buttons**, dispatched server-side in `app.py` by the `mode` field:

- "① Tạo ticket" (`POST .../create`) — creates the ticket by capturing the real response of `POST .../api/ticket/create` (not by re-searching the list afterward — that approach once misread a stale ticket when several same-type tickets existed), then automatically opens the hash link in a **new tab right next to the CS Tool tab** in the same visible window (`_session.submit_page`) — the operator doesn't have to find/click the link themselves.
- "② Submit chứng từ" (`POST .../submit-documents`) — automates the whole document-upload step on that tab: picks "Lịch sử giao dịch ngân hàng", then loops (`_run_document_stages()` in `browser_outapp.py`) uploading the same test image (`OUTAPP_TICKET_TEST_IMAGE_PATH`, defaults to `~/Downloads/bank_test.jpg`) into every `input[type=file]` slot the form currently shows, clicking "Tiếp tục" and verifying against the real `.../api/outapp-ticket/upload-file` network response (`return_code == 1`) each round, until a round finds zero slots. The number of stages and slots per stage is **not hard-coded** — it varies per user depending on real conditions (balance, linked bank, ...), so the code discovers whatever CS Tool actually renders for this ticket rather than assuming a fixed shape (previously assumed a fixed 2-stage flow: 2 bank-verification photos then 2 ID-card sides + 1 selfie — this broke for users whose form needed a different stage/slot count). Capped at `MAX_DOCUMENT_STAGES` (6) as a runaway-loop guard. The request for a whole stage's images only fires when its "Tiếp tục" button is clicked, not per-image right after `set_input_files()` — the code waits for that click before checking responses.
- "③ Duyệt" (`.../check-and-approve`) — `approve_ticket()` searches the list by `user_id` (the search box doesn't accept a ticket ID), matches the row by `ticket_id` text, clicks that row's "Xử lý" button (opens a **new tab** with the ticket detail page, not an inline action). Before approving, it reads back `Loại yêu cầu`/`Trạng thái`/the `Chứng từ` section on that detail page and aborts with a clear error if anything looks wrong (wrong request type, ticket not yet at "Chờ xử lý", or no documents found) — see `_read_labeled_value()`'s docstring for the antd form DOM quirk this depends on (label and value live in sibling columns of the same `.ant-form-item-row`, not as direct siblings of the `<label>` itself). It then fills the `#basic_comment` textarea with "Oke" and clicks the real submit button (there's a same-labeled accordion-toggle button too, disambiguated via `button[type=submit]`), confirming the post via the real `POST .../api/ticket/comment` response (`return_code == 1`) — only then does it click "Chấp thuận" and confirm "Đồng ý" on the resulting dialog. Reads the "Trạng thái" field back from the same detail page afterward.

Implementation notes:

- The Playwright context and Chromium browser are a single process-wide singleton in `browser_shared_session.py`'s `shared_browser`, launched lazily and kept open (not closed after each call) so the window and CS Tool login persist across the ①②③ sequence and beyond — only shows a visible window when uvicorn runs on the same machine as whoever is watching. Login session persists across server restarts via `storage_state` saved to `.playwright_outapp_state.json` (gitignored); SSO session itself expires roughly daily regardless (Microsoft account-picker still speeds re-login up — no email/password re-entry needed, just the biometric/PIN/security-key step) — first run (or first run after expiry) needs a manual login in the visible window (waits up to 5 minutes, `_ensure_logged_in()` auto-clicks through "Login" + the account picker for the user). Chromium is launched with `slow_mo=BROWSER_SLOW_MO_MS` (default 300ms, per-operator request) — every Playwright action (click/fill/...) across all 5 modules gets that extra pause so someone watching the visible window can actually follow each step, not just see the end result.
- **User mới theo từng case cho mỗi lần chạy ①** (`outapp_fixture.py`, từ 2026-10-12): trước khi tạo ticket (cả `api` lẫn `browser`), `_outapp_regression_create_impl()` tạo 1 user QC mới theo `OUTAPP_TC_CONFIG[tc]["user_profile"]` rồi tạo ticket cho user đó thay vì `OUTAPP_TICKET_TEST_USER_ID`. Profile mặc định: gRPC RegisterByPhone + Set KYC + Set NFC (`ekyc`) + link 4 thẻ bank ảo (`bank_count`; `OUTAPP_FRESH_USER_BANKS` mặc định VIETIN/MB/TCB/SCB; bank link lỗi bị bỏ qua và thử bank CARD kế tiếp — VCB_CARD hay lỗi link-status) + nạp 300.000đ (`amount`; `OUTAPP_FRESH_USER_AMOUNT`). Ghi đè theo case: TC-13 `bank_count` 4 (>3 bank), TC-14 `bank_count` 2 (<=3), TC-15 đã eKYC + không bank + ví 2.000đ (low balance), TC-16 chưa eKYC + ví 2.000đ; TC-04 vẫn tự khoá/mở khoá user mới; link bank cần `ekyc` True. Map `_OUTAPP_TICKET_USERS` (ticket_id → user_id, in-process) để ②③ dùng đúng user; không có thì rơi về user dùng chung. `OUTAPP_FRESH_USER=0` tắt tính năng. Đã verify sống 2026-10-12 cho TC-14/15/16 (①②③ PASS); mỗi lần chạy ① để lại 1 user rác trên QC. **Xác minh chính chủ (TC-01/12/14/15/16, cờ `reuse_user`) tạo user 1 LẦN theo hồ sơ rồi tái dùng** (`outapp_fixture.get_or_create_user`, pool ở `.data/outapp_user_pool.json`, khoá = ekyc/bank_count/amount; muốn tạo lại thì xoá khoá trong file); case khác (TC-02/03/04/07, `user_profile` = đã eKYC + 1 bank + ví 300.000đ) vẫn tạo user mới mỗi lần ①, TC-13 dùng user dùng chung. **TC-05 (Thanh lý về Bank)**: user = KYC + NFC + 1 bank + ví 300.000đ (reuse, top-up 300.000đ each run). On 2026-10-12 ③ "Chấp thuận" failed with `OTE_LIQUIDATE_BALANCE_FAIL` ("Liquidate balance fail") for every user tried — a backend bug the dev fixed afterwards (operator confirmed 2026-10-13); earlier guesses about user age/eKYC name were wrong. After the fix ①②③ PASS and the ticket is Hoàn thành after the 10s settle. ②: Có → ảnh Bank + Thiết bị → ảnh giấy tờ → "Thanh lý về ngân hàng" → chọn ngân hàng Bản Việt → STK + tên chủ TK (ô tick "tên khác" bắt nộp thêm giấy khai sinh/VNEID — không dùng). Tip: when the Out-App Ticket API returns `403 un_authenticate user` while CS Tool pages still load, the CS session is stale — drop the `qc_user_token`/`JSESSIONID`/`XSRF-TOKEN` cookies from `.playwright_outapp_state.json`, restart the server and re-login (Face/PIN) in the opened window. **TC-08 (Thanh lý về Ví mới)** ③ also runs `browser_outapp.approve_liquidation_recovery()`: after "Chấp thuận" the ticket is "Chờ thanh lý số dư" with a "Ticket thu hồi" link (`cxm_regain_money_module/request/<id>`); the robot opens it, clicks "Xử lý" → Ghi chú "Oke" → Approve twice (Trưởng phòng Vận hành, Kế toán trưởng), waits for "Thu hồi tiền thành công" and then for the Thanh lý ticket to become "Hoàn thành" (verified live 2026-10-13, PASS). **TC-12 có ③ là TỪ CHỐI** (`final_action: reject`, `browser_outapp.reject_ticket`): từ chối với lý do "cung cấp sai thông tin CMND/CCCD/Hộ chiếu của chủ tài khoản" (dropdown antd virtual list — phải cuộn mới thấy; lý do này nằm cuối danh sách) rồi verify có ĐÚNG 1 ticket mới "Tạo mới" cùng user/loại/nguồn/SĐT ZNS với ticket vừa bị từ chối (so qua JSON pageable-search); verify sống 2026-10-12 PASS, mỗi lần chạy để lại 1 ticket "Tạo mới" chưa nộp. Map ticket→user lưu ở `.data/outapp_ticket_users.json` (sống qua restart), nhưng tab nộp chứng từ chỉ sống trong 1 lần chạy server — chạy ①②③ liền nhau, không restart giữa chừng.
- `REGRESSION_CASES["outapp-ticket"][0]["test_steps"]` entries carry a `"key"` (`"create"`/`"submit"`/`"approve"`) that ties each documented step to whichever button's real result should overwrite its actual/status cells — see `recomputeStatus()`/`setRowsByKey()` in `feature_detail.html`. Steps without a `key` are static reference values from the last real verification run, editable by hand via the per-row dropdown.
- Any `REGRESSION_CASES` entry with an `"automated"` key can also carry `"verified": "YYYY-MM-DD"` — a hand-typed, optional, structured record of when that case's automation was last confirmed against the real CS Tool. This is the **authoritative** source for that fact; the "Verify qua browser automation thật (ngày) — ..." paragraphs in `docs/features/*.md` (see the "When adding a 6th module" bullet below) remain narrative/historical only, not a second source to keep in sync. `_regression_case_staleness()` in `app.py` reads it and shows a warning badge in `feature_detail.html`'s regression tab if it's been over `REGRESSION_STALENESS_DAYS` (60) days — see `docs/superpowers/specs/2026-08-21-regression-staleness-badge-design.md`. No backfill exists for older cases; the field is only ever set going forward as engineers verify a case for real.

### The other 4 CSTool modules — `"automated": "single"` pattern

`freeze-balance`, `money-recovery`, `user-query`, and `tpe-transaction` don't have Out-App Ticket's multi-actor hash-link flow — each is either a single create action (no separate "submit as a different user" step) or a pure read/lookup, so they use a simpler one-button pattern instead of ①②③:

- `"automated": "single"` on a `REGRESSION_CASES` entry renders one **"▶ Run"** button (`runSingleAutomatedCase()` in `feature_detail.html`) that `POST`s to `/features/{slug}/regression/{tc_id}/run` — no `mode` toggle, no api-vs-browser choice, always drives the real visible Chromium window.
- Each module has its own `browser_<feature>.py` (`browser_freeze.py`, `browser_recovery.py`, `browser_userquery.py`, `browser_tpe.py`), same shape as `browser_outapp.py`: a `_Session` singleton, a `_ensure_logged_in()`, one action function (`create_ticket()` / `create_request()` / `search_profile()` / `search_transactions()`) that raises a module-specific `Error` class, and a debug screenshot+HTML dump on any exception or timeout.
- All 5 modules share the same Chromium browser window and context via `browser_shared_session.py`'s `shared_browser` singleton — each gets its own named tab via `get_page(name)` so they can navigate independently without disrupting each other (e.g. module A on a detail page, module B on a list page). Login session persists across all modules and server restarts via `storage_state` saved to `.playwright_outapp_state.json` (gitignored; yes, still named after the first module written — not worth a rename now that 5 modules depend on the exact path). SSO still expires roughly daily; all 5 modules now start entry navigation from the CS Tool root page and click through the real menu/search to reach their feature (see the `_navigate_to_<feature>()` helpers and the dedicated bullet on this below) — `_ensure_logged_in()` polls (`wait_for` + re-`goto` to root in a loop, ~5 min total) rather than waiting once, since a fresh SSO login can land back on the root page mid-poll.
- Every module wraps its action in `asyncio.wait_for(..., timeout=300-360)` — a headed Chromium window that loses OS focus can make a Playwright action hang forever with no exception, which previously took a 40-minute stuck request to diagnose (`browser_outapp.py`'s Trust Thẻ case) before this guard existed.
- On failure, every module's action (wrapped via `browser_trace.traced_action(...)`) also leaves a `_debug_<feature>_trace.zip` next to the existing screenshot/HTML dump — open it with `playwright show-trace apps/ce_workflow_agent/_debug_<feature>_trace.zip` for an action-by-action timeline (network, console, DOM snapshots), useful for exactly the kind of hang described above. Nothing is written on a successful run. See `docs/superpowers/specs/2026-08-20-browser-automation-tracing-design.md`.
- **Phong toả số dư (TC-FB) and Thu hồi tiền (TC-MR) have regression cases generated from their test design files** (`service_test_design.approved_testcases` on `docs/features/test_design/freeze_balance.md` / `money_recovery.md` — case text is never copied into code). Shared core: `regression_core.py` (handler registry, `Ctx`, `run_case`, one run lock across all TC-FB/TC-MR cases — the still-visible legacy TC-01..05 (Phong toả) / TC-02,17,03,04 (Thu hồi) run outside it, refuses non-QC `CS_URL`) + `test_fixture.py` (creates/funds its own QC test users, evidence files; never `OUTAPP_TICKET_TEST_USER_ID`). Per feature: `regression_freeze.py` + `freeze_form.py` + `freeze_fixture.py`, and `regression_recovery.py` + `recovery_form.py`. `app.py` wires both through `TEST_DESIGN_REGRESSION` (`_test_design_regression_cases`, `_run_test_design_case`); each run is stored in `.data/regression_runs.sqlite3` ("Lần chạy gần nhất" on tab Automation Test). An "Đã duyệt" case without a handler shows "Chưa tự động hoá"; an old TC-xx is hidden once every case replacing it has a handler (`FREEZE_LEGACY_REPLACED_BY` / `RECOVERY_LEGACY_REPLACED_BY`). No CS Tool feature tab (all 5) has per-group Run buttons: each runnable case has a checkbox, toolbar "▶ Run đã chọn" + "Chọn tất cả" (`case_select` in `feature_detail.html`; Quản lý chứng từ cases run their full ①②③ via `outappRunAll`); per-case ▶ Run and "Run tất cả" stay. See `docs/superpowers/specs/2026-10-04-freeze-regression-from-test-design-design.md` and `2026-10-05-money-recovery-regression-from-test-design-design.md`.
- **"🐞 Xác nhận lỗi" → Jira Bug**: every real-automation case (`automated` `True`/`"single"`, not the `Math.random()` demo ones) shows the button only when its status pill is Fail **and** `classifyFailure()` (JS, `// <failure-classifier>` block, tested via Node in `test_failure_classifier.py`) reads the robot's Actual text as a likely product bug (a `❌ ... (mong đợi: X)` line) or an unrecognised failure — "Lỗi automation"/timeout/network and "Chuẩn bị dữ liệu thất bại" failures get a "⚙️ ... · chạy lại" label and no button (hooked in `setStatusPill()` → `updateBugButton()`; a global `[hidden] { display: none !important; }` in `style.css` keeps hidden `.btn`s hidden). The QE edits a prefilled summary/description (Jira wiki, `{`/`[` escaped by `_wiki()`) and confirms; `POST /features/{slug}/regression/{tc_id}/report-bug` calls `service_jira.report_bug()` → Bug linked **Relates** to `REGRESSION_BUG_STORY` (default `PCPOP-163623`), Epic `REGRESSION_BUG_EPIC` (`PCPOP-163332`), no assignee. Created bugs are stored in `.data/regression_bugs.sqlite3` (`service_regression_bugs.py`); on page load `GET .../regression/bug-status` reads each case's latest bug status from Jira (`service_jira.issue_statuses()`), and a Fail case gets "🐞 Tạo bug mới" only once that bug is Resolved/Closed — an open bug just shows its link (server re-checks: 409 if open, 503 if status can't be read). This writes to real Jira — never click it in automated checks. See `docs/superpowers/specs/2026-10-06-regression-fail-to-jira-bug-design.md`.
- **Yêu cầu KYC page** (user-query TC-21..TC-30, group "Yêu cầu", `browser_ekyc_request.py`, own tab `ekyc`, wired via `EKYC_REGRESSION_CASES` / `EKYC_TC_RUNNERS` in `app.py`; read-only — never approve/reject eKYC). Verified live 2026-10-06: the filter form only commits a value on blur (`_blur()` after every select/type), and each search fires the list API `ekycv3/upgradeaccount2level3` twice (`getUpdate` false/true, one per table) — always read the `getUpdate:false` response, taking the first one to arrive once caused fake "0 results" findings. Default date range is fixed `DEFAULT_RANGE` 08/06–06/08/2026 (1213 records), overridable.
- **TPE time range** (verified live 2026-10-06): the "Thời gian" RangePicker only appears after picking an info type that has it (not TransID/AppTransID) and defaults to the last month; `browser_tpe._set_date_range()` types dd/mm/yyyy straight into both inputs (no calendar clicking). TC-01/03/05/09/10/11 default to `TPE_DEFAULT_DATE_FROM`/`TO` = 01/07/2026–31/07/2026 where QC test data lives, overridable per TC via `date_from`/`date_to` fields (`_tpe_date_fields()`); TC-06 keeps its single `date`. TC-06's `verify_row` checks Mã giao dịch only — the RefTransId column renders a "Detail" link, the value is checked in `detail_verify`.
- **Chatbot TC-01** (`browser_chatbot.py`, route `/features/chatbot/regression/TC-01/run`, recorded via `_recorded_run`) is the only in-app case with real automation — it drives the **end-user Zalopay web on QC** (`CHATBOT_URL`, default `https://socialdev.zalopay.vn/spa/v2/`), not CS Tool: Tài khoản → Hỗ trợ → Trò chuyện ngay → Lịch sử yêu cầu → first transaction → Form Submit Ticket → Xem chi tiết, checking UI plus the real APIs. It runs in its **own context** of the shared browser (`shared_browser.get_isolated_page("chatbot", ...)`, mobile 430×900, `storage_state` in `.playwright_chatbot_state.json`, gitignored): login is Zalo OAuth by **QR scan** (session ~7 days; on expiry the window shows the QR and waits 5 min). Verified live 2026-10-07: Chromium must launch with `LOCAL_NETWORK_ACCESS_FLAG` (`browser_shared_session.py`) or Chrome blocks every `qc-support` chat API from the public `socialdev` origin; every page load re-runs OAuth and the callback page intermittently shows "Đã có lỗi xảy ra" (`_open_home()` retries); the dev `#eruda` overlay blocks clicks (hidden via init script); ticket form values are **truncated at `:` or `-`** server-side (suspected bug), so the robot's text avoids both. The form also gets 2 copies of `CHATBOT_TEST_IMAGE_PATH` (default `OUTAPP_TICKET_TEST_IMAGE_PATH` → `~/Downloads/bank_test.jpg`; the input is single-file, so one `set_input_files` per image); as of 2026-10-07 the images are **not saved** (`upload-image` returns empty `data`, ticket stores `images=["null","null"]`, thumbnails broken), so TC-01 currently FAILs at the detail step by design. Each run creates 1 real QC ticket. See `docs/superpowers/specs/2026-10-07-chatbot-ticket-flow-automation-design.md`. **Chatbot TC-02** (`run_keys_flow`, route `/features/chatbot/regression/TC-02/run`, automated `"single"`) reads the 9 key scenarios live from CS Tool "Chatbot Config" (`POST /ce/internal/chat-assistant/config`, via the Quản lý chứng từ CS session) and chats each key, comparing `config/message` messages (type/order/`content`) with the key's active responses; keys not in the customer list `GET /customer/chat-assistant/config/keys` (44/162; e.g. Khuyen mai, Tính năng mới, Tài khoản, Kiểm tra giao dịch) can't be typed (no suggestion) so they're checked via API only (marked ⚠️); bot suggestion lists are paged 3/page (the `1/2` pager, `›` is the LAST sibling). After a reply with clickable items it clicks 1 (first transaction for TRANSACTION_LIST; first suggestion for SUGGESTION, compared with that key's own scenario — go back to suggestion page 1 first), and the "Đánh giá chất lượng trò chuyện" bottom sheet (appears ~30s after the last chat message; `POST /customer/surveys/submit`) is handled by `_rate_chat`: 5th star, tick the first 2 checkboxes (click the ancestor label), "Gửi đánh giá". Order: the 5 typable keys with the rating step after "Đặt vé máy bay" (the 4 non-typable keys — Khuyen mai, Tính năng mới, Tài khoản, Kiểm tra giao dịch — were dropped from TC-02 on request). Verified live 2026-10-12: all PASS. **Chatbot TC-04** (`run_inapp_flow`, same route with `TC-04`) types `Honda Citi` slowly and **selects the typeahead suggestion** (Enter goes through Toro search and never surfaces the key; the bot sometimes answers "Hệ thống đang có lỗi"/403 transiently → `_step_ask_key` retries up to 4 times), clicks `Submit in-app`, fills the form `danh-gia-noi-dung-ho-tro-89cb5e` and checks the ticket detail. Verified 2026-10-12: the server DOES store "test multi choices" — in `formData` (`test_multi_choices_f03`, value like `<br/>&nbsp + option 2`), not in `moreInfo` (which only has the other fields); the earlier "not stored" FAIL was the robot reading only `moreInfo`, so the detail step now checks `formData` for the multi value; text avoids `-`/`:` for the same truncation reason as TC-01. **Livechat TC-01** (`run_livechat_flow`, route `/features/livechat/regression/TC-01/run`, same Zalopay-web session as Chatbot): types `Honda Citi`, clicks the `GO CHAT` reply, verifies the chat shows "Cuộc hội thoại với nhân viên hỗ trợ đã mở" and `POST /customer/chat-assistant/live/queue/enter` returns `returnCode=1` (`data.idx` = queue position; `live/ongoing/enter` `status:"new"` = waiting for agent). Verified live 2026-10-13. A user left inside a live conversation gets NO bot greeting (every Chatbot case would fail at `open_chat`), so the flow ends the conversation ("Kết thúc hội thoại" → "Xác nhận", `live/ongoing/leave`) at its end and `_step_open_chat` also closes a leftover one. After queueing it also chats with the agent: "Giao dịch gần đây" → picks the first "Chuyển tiền tới" (deducted) transaction (`POST live/conversation/messages`), sends "Tại sao giao dịch bị trừ tiền, cần hỗ trợ (QE test)", waits 10s, then ends the conversation. If no agent is online the user just sits in the queue (chat shows "Bạn đang ở đầu hàng chờ" + "Thoát khỏi hàng chờ"): that is also PASS — the flow stops there (chat steps marked "Bỏ qua"), leaves the queue and `_step_open_chat` also leaves a leftover queue. Each run enters the real QC Livechat queue.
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

## TestAZ: tiết kiệm token

`mcp__testaz__get_test_case` luôn trả về cả case (actors, step, test data), thường 10-20k token và không có tham số lọc dòng/trường/thời gian. Vì vậy:

- Chỉ gọi khi cần sửa nội dung hoặc đọc step/check của đúng case đó. Để biết tiêu đề, trạng thái, số revision hay case nào cần xử lý, dùng `search_test_cases` / `list_test_cases` (chỉ trả dòng tóm tắt), và `jq` trên file kết quả khi nó được lưu ra file.
- Mỗi case đọc đúng một lần mỗi lượt sửa; ghi xong thì dựa vào kết quả `replace_test_case_content`, không đọc lại trừ khi cần kiểm tra lỗi mã hoá.
- Việc chỉ đọc hàng loạt (quét objective, lọc cờ lỗi) giao cho subagent với `model: "haiku"` và yêu cầu báo mỗi case một dòng; agent ghi dùng Sonnet.
- Không chạy lại cả node (`test_case_node`) chỉ để rà soát khi chỉ cần vài case: dùng `test_case_selection`.
