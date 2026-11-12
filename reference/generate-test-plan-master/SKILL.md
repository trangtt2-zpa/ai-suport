---
name: generate-test-plan
description: Generates a QA test plan for a Jira epic and creates it as an unpublished draft page in the user's Confluence personal space, following their "Test Plan - Template" format. Use this whenever the user gives a list of Jira ticket keys for an epic (often written by a PO) plus a Confluence link to the epic's spec/doc (written by PO and dev) and asks to draft, write, or generate a test plan — even if they just say "làm test plan cho epic này" or paste ticket keys without explicitly naming the skill. Also use when the user asks to publish/update a test plan draft on Confluence, or wants the standard test plan sections (scope, risks, entry/exit criteria, regression) filled in for a set of Jira tickets. Do not use this for writing individual test cases from a single ticket (see req-to-testcase) or for general Jira/Confluence browsing unrelated to test planning.
---

# Generate Test Plan Skill

## What this does and why it's structured this way

Given a set of Jira ticket keys for an epic and a link to the epic's Confluence
spec doc, this skill produces a test plan document in the exact structure the
user's team already uses (`Test Plan - Template` on Confluence), and creates it
as a **draft page** in the user's personal Confluence space. It deliberately
does **not** publish the page — the user reviews and hits Publish themselves.
That's the actual approval gate here, not a yes/no question in chat.

The skill splits work between deterministic scripts and your own judgment:
- Fetching Jira/Confluence data and mechanically assembling the final page are
  handled by scripts (`scripts/`) — this is repetitive, credential-sensitive
  work that shouldn't be reinvented or done by hand each time.
- Reading the ticket/epic context and actually writing the QA analysis
  (project overview, feature breakdown, regression candidates, risks) is your
  job, not a script's. A template-filler can't know what could break or what's
  risky about a specific epic — that's the part worth a human trusting an LLM
  for.

## Prerequisites (check these before running the workflow)

0. **Virtual environment + deps.** macOS/Homebrew Python refuses global `pip
   install` with an "externally-managed-environment" error (PEP 668) — don't
   work around it with `--break-system-packages` on a Homebrew install, use a
   venv instead, it's the actually-supported path and avoids touching the
   system Python:
   ```bash
   cd generate-test-plan
   python3 -m venv .venv
   source .venv/bin/activate
   pip install -r scripts/requirements.txt
   ```
   `source .venv/bin/activate` needs to be re-run in every new terminal
   session before using any script here (`python3`/`pip` then resolve to the
   venv's copies, not the system one). If a command in this file suddenly
   reports a missing module again, the venv probably isn't activated in that
   shell.
1. **`.env.local` file** with Jira/Confluence tokens exists at the skill root
   (next to `scripts/` and `references/`), not `.env`. If missing, copy
   `references/env.local.example` to `.env.local` and ask the user to fill in
   `JIRA_TOKEN` / `CONFLUENCE_TOKEN` (Personal Access Tokens — self hosted
   instances, not Atlassian Cloud API tokens). Never print these values back,
   and never commit `.env.local`.
2. **Template cache** at `references/template_storage_cache.html`. This is
   the *real* Confluence storage-format XHTML of the template (with all its
   macros), fetched once via:
   ```bash
   python3 scripts/fetch_and_cache_template.py --page-url "https://confluence.zalopay.vn/display/~trinhltt2/Test+Plan+-+Template"
   ```
   If this file doesn't exist yet, run that command first — don't try to
   rebuild the template from scratch or from the plaintext fallback in
   `references/template_plaintext_fallback.txt` (that file has lost all
   Confluence macros/formatting and exists only so you know what sections and
   table columns to expect; see `references/template_sections.md`).

Both Jira and Confluence here are self-hosted (VPN/internal network only) —
these scripts will fail with connection errors in a sandbox without access to
that network. That's expected; this skill is meant to run somewhere with VPN
access to `*.zalopay.vn`.

## Workflow

1. **Collect input.** You need: a list of Jira issue keys belonging to the
   epic, and the Confluence URL of the epic's spec doc. If the user only
   gives an epic key with no child ticket list, ask them to paste the ticket
   keys — this skill expects an explicit list, not an auto-discovered JQL
   query, so it matches exactly what the PO scoped.

2. **Fetch Jira ticket data:**
   ```bash
   python3 scripts/jira_client.py ABC-101 ABC-102 ABC-103 --out /tmp/issues.json
   ```
   Every ticket in this team is required to have 3 sections in its
   description — Context, Requirement, Acceptance Criteria. `jira_client.py`
   already splits these out for you (via `ticket_sections.py`) into separate
   `context` / `requirement` / `acceptance_criteria` fields on each issue, so
   read those directly instead of re-parsing `description` yourself. If a
   ticket's `sections_parsed` is `false`, that ticket didn't follow the
   3-part structure (or used a formatting style the parser doesn't recognize
   yet) — a warning is printed on stderr; for that ticket, fall back to
   reading the raw `description` field yourself rather than treating
   context/requirement/acceptance_criteria as empty/missing.

   Tickets that fail to fetch entirely (typo'd key, no access) are skipped
   with a warning on stderr rather than aborting the whole run — read that
   output, don't just assume every key resolved.

3. **Fetch the epic's Confluence doc as context:**
   ```bash
   python3 scripts/confluence_client.py resolve "<epic confluence url>"
   python3 scripts/confluence_client.py text <page_id_from_above>
   ```
   Read this text for the epic's actual scope/rationale — it's usually
   richer than what's in the Jira tickets alone, since PO/dev wrote it
   together.

4. **Write `content.json`** matching `references/content_schema.md`. This is
   the core value-add step — read it as a senior QA lead reviewing an epic
   would, not as a form-filler:
   - `project_overview`: `summary` is a short checklist (3-5 bullets, not a
     paragraph) covering what/why/scope. `references` links back to the dev
     tech spec + PO requirement Confluence pages the user actually gave you
     for this epic, so a reader can trace back to source docs — list only
     the links you were actually given, don't invent more to round out a
     pair.
   - `features`: turn each fetched ticket into one or more rows describing
     what will actually be tested (not just copy-pasting the ticket summary).
     Use `requirement` for what the row's `description` should explain, and
     `acceptance_criteria` for what the actual test scenarios need to cover —
     a ticket's AC is usually the most direct source for concrete test
     scenarios, more so than the summary or context. Keep `description` to
     one short sentence (~15-25 words) — save the actual test-case detail
     for `test_design` (D2), don't restate it here.
   - `regression_candidates`: reason about what existing functionality shares
     code/data paths with this epic, using the epic doc + ticket
     components/labels as evidence.
   - `test_design`: one entry per major feature (same grouping as `features`,
     not one per ticket), in the order you want them numbered — each entry
     becomes a D2.1, D2.2, ... heading. For each feature write
     `requirement_overview` and `requirement_analysis` as checklists (lists
     of short bullet strings, not paragraphs) — if a bullet describes a
     sequential flow, use `-->` inline (e.g. "BC log --> Filter rule -->
     napas_transfer_detail") instead of prose. Then design test cases using
     ISTQB black-box techniques (Equivalence Partitioning, Boundary Value
     Analysis, Decision Table, State Transition, Error Guessing) as your
     thinking tool, but when writing them into `happy_case` / `unhappy_case`
     only group by those two buckets — don't surface the technique name in
     the output. Each test case is high-level (one line = one thing to
     verify, not a step-by-step script); `status` stays `"TODO"` since no
     execution has happened yet. See `references/content_schema.md` for the
     exact shape; `fill_template.py` renders this as numbered per-feature
     headings + bullet checklists + two tables (Happy case / Unhappy case,
     columns No/Test Case/Status/Note) under D2, not a single paragraph.
   - `risks` / `assumptions` / `dependencies`: specific to this epic, not
     generic boilerplate — if you can't find a real epic-specific risk, it's
     fine to leave the array empty (the template falls back to "None
     identified") rather than inventing filler.
   - Leave out any key you have no real basis for (e.g. `quality_evaluation`
     before any testing has happened) — omitted keys keep the template's
     original `TBD`/`TODO` placeholder, which is correct; don't guess
     progress data that doesn't exist yet.

5. **Build and create the draft:**
   ```bash
   python3 scripts/create_draft.py --epic-key ABC-100 --epic-title "<epic title>" --content content.json
   ```
   This fills the cached template and creates the page with `status: draft`
   in `CONFLUENCE_DRAFT_SPACE_KEY` (defaults to the personal space from
   `.env.local`). It prints the resulting page URL.

6. **Report back to the user**: give them the draft URL and say plainly that
   it's unpublished — only they can see it until they open it in Confluence
   and hit Publish. Don't imply it's already live.

## Handling the "draft" edge case

Some Confluence Server/Data Center versions reject `status: draft` on page
creation. `scripts/confluence_client.py` already detects this (a 400 response
mentioning "status") and retries without the field — but if that happens, the
page comes back fully published instead of draft. `create_draft.py` will tell
you which case happened (check `result["status"]` in its output); pass that
distinction along to the user honestly instead of always saying "created as
draft."

## Reference files

- `references/template_sections.md` — full section/column map of the
  template, and which sections are analysis (fill them) vs. progress-tracking
  (leave as `TODO`/`TBD`).
- `references/content_schema.md` — exact JSON shape for `content.json`.
- `references/env.local.example` — required `.env.local` variables.
- `references/template_plaintext_fallback.txt` — human-readable section dump,
  for orientation only, not for building pages.
