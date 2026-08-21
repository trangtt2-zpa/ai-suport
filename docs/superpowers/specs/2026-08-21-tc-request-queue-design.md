# TC Request Queue — a shared backlog for proposing new automated regression testcases

## Problem

The user asked whether describing a desired new automated testcase on the web app could let
Claude "pick it up in the background" and report results back on the web. A prior discussion in
this session already established that a fully autonomous generate-and-run pipeline is unsafe: the
`claude -p` calls this app already makes (for KB Q&A and test-checklist generation, see
`llm.py`) are single-shot text completions with no Bash/Edit/browser-tool access — they cannot
explore the live CS Tool DOM, iterate over several rounds of selector fixes (as every existing
`browser_*.py` module's docstrings document happening in practice), or get human review before
code touches live CS Tool data belonging to real Zalopay users. Building unsupervised execution
against live CS Tool would repeat exactly the risk the user already rejected when we evaluated and
declined two AI-locator ideas earlier this session (self-healing locators, ZeroStep/Midscene.js) —
a confidently-wrong automated result is worse than no automation at all.

This spec covers a much narrower, safe piece: a shared **request queue** where an operator
describes a desired TC directly on the web app, and a human later opens a real Claude Code
session (with full tool access, and with the user reviewing before anything runs against live CS
Tool) to actually build and verify it — following the exact same manual process already documented
in `CLAUDE.md`'s "When adding a 6th module" section. The web app's only job is to hold the backlog
and let the result be reported back where the operator can see it.

## Non-goals

- **No code generation.** This feature does not write, run, or wire any `browser_<feature>.py` /
  `REGRESSION_CASES` code. That work still happens in a real Claude Code session, by hand, exactly
  as today.
- **No automatic pickup.** There is no daemon, cron, or background worker in this repo or
  environment. "Picked up" means a human opens a Claude Code session and asks it to check the
  queue — nothing runs on its own.
- **No audit trail / status history.** A request holds only its *current* status and result —
  same simplicity level as the existing Notes feature (`service_notes.py`), which overwrites
  `updated_at` in place rather than keeping a change log.

## Data model

New service module `apps/ce_workflow_agent/service_tc_requests.py`, following the same structural
pattern as `service_notes.py`: SQLite-backed, own `.sqlite3` file, same `DB_PATH` /
env-override convention (`CE_NOTES_DB_PATH` → `CE_TC_REQUESTS_DB_PATH`).

Table `tc_requests`:

| Column | Type | Notes |
|---|---|---|
| `id` | INTEGER PK AUTOINCREMENT | |
| `feature` | TEXT | one of `outapp-ticket`/`freeze-balance`/`money-recovery`/`user-query`/`tpe-transaction`/`khac` |
| `title` | TEXT | short label shown in the list view |
| `description` | TEXT | free-text: desired steps + expected result, written by the operator |
| `status` | TEXT | `new` / `in_progress` / `done` / `rejected` |
| `result_note` | TEXT, nullable | filled in when `done` (e.g. "Đã thêm TC-09 vào freeze-balance, xem commit abc123") or `rejected` (reason) |
| `created_at` | TEXT (ISO) | |
| `updated_at` | TEXT (ISO) | overwritten in place, no history kept |

No separate history table — matches the Notes feature's simplicity, and nothing in this spec needs
to answer "who changed what when," only "what is the current state."

## Routes & pages

Mirrors the Notes feature's route shape (`app.py`'s `/notes` + `/notes/save`):

- `GET /tc-requests` — list every request. Supports `?feature=` and `?status=` query-string
  filters (same pattern as Notes' `?q=` search param). Each row shows title, feature, status badge,
  updated date. A "Gửi request mới" form sits at the top of this page: Tiêu đề (short text),
  Mô tả (textarea), Feature (dropdown of the 6 values above).
- `POST /tc-requests/save` — single route handling both create (no `request_id` in the form) and
  update (`request_id` present) — same dual-purpose pattern as `notes_save()`. Create accepts
  title/description/feature; update accepts status/result_note (title/description stay
  read-only once submitted — a request describes what was originally asked for, so editing the
  ask after the fact would be misleading history).
- `GET /tc-requests/{id}` — detail page: full description, current status/result_note, and an
  "Cập nhật" form (status dropdown + result_note textarea) posting to `/tc-requests/save` with
  this request's id.

All routes sit behind the existing shared-login `require_login` dependency, same as every other
route in this app — there is no per-user identity in this app (single `WEB_USER`/`WEB_PASSWORD`),
so the queue is inherently team-shared, matching how the rest of the app already works.

Navigation: add "TC Requests" to `base.html`'s sidebar, directly under "Notes" (same Tools group).

## How a request actually gets resolved

1. Operator submits a request on `/tc-requests` — status starts at `new`.
2. Someone opens a Claude Code session and asks Claude to check `/tc-requests` (or reads the
   SQLite file directly). Claude marks it `in_progress` via the detail page's update form (or,
   equivalently, by calling `service_tc_requests.update_status()` directly through a short Python
   snippet — the web form and direct function calls are two doors to the same update, nothing
   requires the HTTP layer specifically).
3. Claude does the real work exactly as documented in `CLAUDE.md`'s "When adding a 6th module"
   section: explore the live DOM (via a throwaway Playwright script if the SSO session is still
   valid, or after a human does the one-time interactive re-login), write/extend
   `browser_<feature>.py`, add a `REGRESSION_CASES` entry, write unit tests, and get the user's
   review before anything runs against live CS Tool.
4. Once verified, Claude sets status to `done` and fills `result_note` with what was added (TC id,
   commit reference). If the request turns out to be infeasible or a duplicate, status becomes
   `rejected` with the reason in `result_note`.
5. The operator revisits `/tc-requests` (or the specific request's detail page) and sees the
   outcome.

## Testing

Following this repo's existing convention (plain `unittest`, no browser needed for this feature
since it's pure CRUD over SQLite + Jinja rendering):

- `service_tc_requests.py`: unit tests for `create_request()`/`list_requests()`/`update_status()`
  covering validation (empty title/description rejected, invalid `feature`/`status` values
  rejected, filtering by feature/status) — same shape as `test_service_notes.py`.
- Route tests: creating a request via `POST /tc-requests/save` and reading it back via
  `GET /tc-requests`/`GET /tc-requests/{id}`, and updating status/result_note via the same save
  route — same shape as `test_notes_route.py`.
