# Staleness badge for regression cases

*(Vietnamese version: [2026-08-21-regression-staleness-badge-design.vi.md](2026-08-21-regression-staleness-badge-design.vi.md) — this English version is authoritative if they diverge.)*

## Problem

`REGRESSION_CASES` entries in `apps/ce_workflow_agent/app.py` currently carry no structured
record of when a test case's automation was last confirmed against the real CS Tool. That
information — when it exists at all — lives only as free-text "verify thật (ngày)" comments
scattered inside `browser_*.py` docstrings and `docs/features/*.md` paragraphs (per CLAUDE.md's
own documented convention), not tied to any specific `TC-xx` id in a machine-readable way. An
operator or engineer looking at a regression case's row today has no way to tell, at a glance,
whether the automation behind it was verified last week or eight months ago — the existing
staleness mechanism (`_check_staleness()`) only compares a Main Feature *doc* against its
Confluence source, and has no notion of individual regression cases at all.

## Scope

Add a per-test-case "last verified" date as a new structured field, and a staleness badge in
`feature_detail.html`'s regression tab that warns when a case's automation was last verified
more than 60 days ago. Mechanism only — this project does **not** backfill historical dates for
existing test cases (a data-entry task, not a code task, deliberately kept out of scope per the
user's explicit choice during design); engineers fill in `"verified"` going forward as they
verify each case for real.

## Design

**New field on `REGRESSION_CASES` test-case dicts**: `"verified": "YYYY-MM-DD"` (a plain string,
optional — most entries won't have it until someone verifies that specific case going forward).
Only meaningful on cases that also have an `"automated"` key (`True` or `"single"`) — cases
without one are demo/simulated (`Math.random()` client-side per the existing convention) and
have no real automation to go stale.

**New constant**, alongside the existing `_STALENESS_CACHE_TTL`:

```python
REGRESSION_STALENESS_DAYS = 60
```

**New helper**, computing staleness with no external calls (unlike `_check_staleness()`, which
queries Confluence — this only compares today's date against a stored string, so no caching is
needed):

```python
def _regression_case_staleness(tc):
    verified = tc.get("verified")
    if not tc.get("automated") or not verified:
        return None
    verified_date = date.fromisoformat(verified)
    days_since = (date.today() - verified_date).days
    return {
        "verified": verified,
        "days_since": days_since,
        "stale": days_since > REGRESSION_STALENESS_DAYS,
    }
```

Returns `None` (silently, no badge at all) for: non-automated cases, and automated cases with no
`"verified"` date yet set — matching the explicit choice not to fabricate a warning for cases
that simply haven't been backfilled.

**Wiring**: merge the result into each test case dict inside the existing
`_grouped_regression_cases(slug)` (`app.py`), the same function that already merges `group`/
`group_key` onto each case — no route change needed, since `/features/{slug}`'s GET handler
already calls this function and passes its result to the template.

**Template** (`feature_detail.html`): directly below the existing "Lần chạy gần nhất: ..." line
per test case, add one line, rendered only `{% if tc.staleness %}`:
- Not stale: `Verify thật lần cuối: {{ tc.staleness.verified }}` — muted text, same visual weight
  as "Lần chạy gần nhất".
- Stale (`tc.staleness.stale`): `⚠️ Verify thật lần cuối: {{ tc.staleness.verified }} ({{
  tc.staleness.days_since }} ngày trước) — có thể đã lỗi thời` — same warning color used by the
  existing page-level staleness banner (`var(--danger)` or its established equivalent —
  implementation confirms the exact token during the plan).

## Testing

Unlike every `browser_*.py` change in this repo, `_regression_case_staleness()` is pure Python
with no Playwright/live-browser dependency — fully unit-testable with plain `unittest.TestCase`:
- Non-automated case → `None`.
- Automated case with no `"verified"` → `None`.
- Automated case with a `"verified"` date `<= 60` days ago → `stale: False`.
- Automated case with a `"verified"` date `> 60` days ago → `stale: True`.
- Boundary case: exactly 60 days ago → `stale: False` (uses `>`, not `>=`, per the code above).

Template rendering (the new line appearing/not appearing, and using the right styling) can be
checked the same way this repo already checks other template content: a `unittest.TestCase`
reading the raw template file and asserting on expected string fragments guarded by the
`{% if tc.staleness %}` block existing at all — real end-to-end visual verification (does it
actually look right, does the color match) is left to a quick manual look at the running app,
consistent with this repo's convention that only real-CS-Tool interactions need manual sign-off;
this is pure Jinja/CSS, not browser automation.

## Out of scope

- No backfill of historical `"verified"` dates for existing test cases — explicit user choice.
- No change to `_check_staleness()` or the Main Feature doc-vs-Confluence staleness banner —
  these are two independent mechanisms answering different questions (doc content vs. Confluence
  source; test case automation vs. real CS Tool) and should stay that way.
- No new UI to *set* the `"verified"` date from the browser (e.g. a "mark verified today" button)
  — it's edited the same way every other `REGRESSION_CASES` field is today, by hand in `app.py`.
- No per-slug or per-case configurable threshold — one global `REGRESSION_STALENESS_DAYS`.
