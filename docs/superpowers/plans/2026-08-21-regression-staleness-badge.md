# Regression Staleness Badge Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add a per-regression-case "last verified" date and a staleness badge in `feature_detail.html`'s regression tab, warning when a case's automation hasn't been verified against the real CS Tool in over 60 days.

**Architecture:** A new optional `"verified"` field on `REGRESSION_CASES` test-case dicts, a pure-Python helper that classifies staleness with no external calls, wired into the existing `_grouped_regression_cases(slug)` function (which already merges other computed fields onto each case), rendered as one new muted/warning line in the template.

**Tech Stack:** Python stdlib (`datetime.date`), Jinja2, `unittest.TestCase` (no async, no Playwright — this is pure logic and template content, this repo's most directly unit-testable kind of change).

**Spec:** `docs/superpowers/specs/2026-08-21-regression-staleness-badge-design.md` (English, authoritative) / `.vi.md` (Vietnamese).

## Global Constraints

- `"verified"` is an optional, manually-maintained `"YYYY-MM-DD"` string field on `REGRESSION_CASES` test-case dicts — no backfill of historical dates in this plan.
- Staleness is `None` (no badge at all) unless a case has BOTH a truthy `"automated"` key AND a `"verified"` date.
- Threshold: `REGRESSION_STALENESS_DAYS = 60` — strictly greater-than, so exactly 60 days is not stale.
- No external calls (no Confluence, no git log) — this is intentionally simpler than `_check_staleness()`, which the doc-vs-Confluence banner already handles; the two mechanisms stay independent.
- `_grouped_regression_cases(slug)` has two code paths (an early-return for 6 of 8 slugs, and a grouped/sorted path for `user-query`/`outapp-ticket`) — staleness must be merged onto every case in **both** paths, not just the grouped one.

---

### Task 1: `_regression_case_staleness()` helper + unit tests

**Files:**
- Modify: `apps/ce_workflow_agent/app.py` (add constant + function near `_STALENESS_CACHE_TTL`, `apps/ce_workflow_agent/app.py:4135`)
- Test: `apps/ce_workflow_agent/test_regression_staleness.py` (new file)

**Interfaces:**
- Produces (used by Task 2): `REGRESSION_STALENESS_DAYS` (int constant, value `60`); `def _regression_case_staleness(tc: dict) -> dict | None`, returning `None` or `{"verified": str, "days_since": int, "stale": bool}`.

- [ ] **Step 1: Write the failing tests**

Create `apps/ce_workflow_agent/test_regression_staleness.py`:

```python
import os
import sys
import unittest
from datetime import date, timedelta
from pathlib import Path

APP_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(APP_DIR))
os.environ.setdefault("WEB_PASSWORD", "test-password")
os.environ.setdefault("WEB_SECRET_KEY", "test-secret-key")

import app as webapp  # noqa: E402


class RegressionCaseStalenessTest(unittest.TestCase):
    def test_none_when_not_automated(self):
        tc = {"id": "TC-01", "verified": (date.today() - timedelta(days=10)).isoformat()}
        self.assertIsNone(webapp._regression_case_staleness(tc))

    def test_none_when_automated_but_no_verified_date(self):
        tc = {"id": "TC-01", "automated": True}
        self.assertIsNone(webapp._regression_case_staleness(tc))

    def test_not_stale_when_verified_recently(self):
        verified = (date.today() - timedelta(days=10)).isoformat()
        tc = {"id": "TC-01", "automated": True, "verified": verified}
        result = webapp._regression_case_staleness(tc)
        self.assertEqual(result["verified"], verified)
        self.assertEqual(result["days_since"], 10)
        self.assertFalse(result["stale"])

    def test_stale_when_verified_over_60_days_ago(self):
        verified = (date.today() - timedelta(days=61)).isoformat()
        tc = {"id": "TC-01", "automated": "single", "verified": verified}
        result = webapp._regression_case_staleness(tc)
        self.assertEqual(result["days_since"], 61)
        self.assertTrue(result["stale"])

    def test_not_stale_at_exactly_60_days(self):
        verified = (date.today() - timedelta(days=60)).isoformat()
        tc = {"id": "TC-01", "automated": True, "verified": verified}
        result = webapp._regression_case_staleness(tc)
        self.assertEqual(result["days_since"], 60)
        self.assertFalse(result["stale"])


if __name__ == "__main__":
    unittest.main()
```

- [ ] **Step 2: Run tests to verify they fail**

```bash
cd apps/ce_workflow_agent && ../../.venv/bin/python -m unittest test_regression_staleness -v
```

Expected: FAIL — `AttributeError: module 'app' has no attribute '_regression_case_staleness'`.

- [ ] **Step 3: Write the implementation**

In `apps/ce_workflow_agent/app.py`, find:

```python
from datetime import datetime, timezone
```

Replace with:

```python
from datetime import date, datetime, timezone
```

Then find:

```python
_STALENESS_CACHE_TTL = 2 * 3600
_staleness_cache = {}  # slug -> (timestamp, result dict hoặc None)
```

Replace with:

```python
_STALENESS_CACHE_TTL = 2 * 3600
_staleness_cache = {}  # slug -> (timestamp, result dict hoặc None)

# Staleness riêng cho từng regression case — KHÁC _check_staleness() ở trên (so doc .md với
# Confluence): đây chỉ so ngày hôm nay với 1 field "verified" khai tay trên chính case đó, không
# gọi API ngoài nên không cần cache. "verified" là optional, tự điền tay khi verify thật (xem
# spec docs/superpowers/specs/2026-08-21-regression-staleness-badge-design.md) — không backfill
# ngày lịch sử, case nào chưa có ngày thì không hiện badge gì cả (không báo giả).
REGRESSION_STALENESS_DAYS = 60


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

- [ ] **Step 4: Run tests to verify they pass**

```bash
cd apps/ce_workflow_agent && ../../.venv/bin/python -m unittest test_regression_staleness -v
```

Expected: all 5 tests PASS.

- [ ] **Step 5: Compile-check, run full suite, and commit**

```bash
.venv/bin/python -m compileall -q apps/ce_workflow_agent
.venv/bin/python -m unittest discover -s apps/ce_workflow_agent -p 'test_*.py'
git add apps/ce_workflow_agent/app.py apps/ce_workflow_agent/test_regression_staleness.py
git commit -m "Add _regression_case_staleness() helper with unit tests"
```

---

### Task 2: Wire staleness into `_grouped_regression_cases()`

**Files:**
- Modify: `apps/ce_workflow_agent/app.py:4230-4251` (`_grouped_regression_cases`)
- Test: `apps/ce_workflow_agent/test_regression_staleness.py` (extend the file from Task 1)

**Interfaces:**
- Consumes: `_regression_case_staleness(tc)` (Task 1).
- Produces: every dict returned by `_grouped_regression_cases(slug)` now has a `"staleness"` key (Task 3 template reads `tc.staleness`).

- [ ] **Step 1: Write the failing tests**

Append to `apps/ce_workflow_agent/test_regression_staleness.py` (before the `if __name__ == "__main__":` line):

```python
class GroupedRegressionCasesStalenessTest(unittest.TestCase):
    def test_early_return_path_merges_staleness(self):
        """Most slugs (not user-query/outapp-ticket) hit the early `return cases` branch —
        staleness must be merged there too, not only in the grouped/sorted branch below."""
        verified = (date.today() - timedelta(days=5)).isoformat()
        fixture = {
            "definitely-not-a-real-slug": [
                {"id": "TC-01", "automated": True, "verified": verified},
                {"id": "TC-02"},
            ]
        }
        with unittest.mock.patch.dict(webapp.REGRESSION_CASES, fixture, clear=True):
            result = webapp._grouped_regression_cases("definitely-not-a-real-slug")
        self.assertEqual(len(result), 2)
        self.assertEqual(result[0]["staleness"]["verified"], verified)
        self.assertIsNone(result[1]["staleness"])

    def test_grouped_path_also_merges_staleness(self):
        """outapp-ticket goes through the group-sorting branch — confirm every real case
        returned there also carries a `staleness` key (value may be None), proving the merge
        happens in both code paths, not just the early-return one."""
        for tc in webapp._grouped_regression_cases("outapp-ticket"):
            self.assertIn("staleness", tc)
```

Add `import unittest.mock` at the top of the file alongside the other imports (or `from unittest import mock` — either works; use `import unittest.mock` for consistency with the plain `import unittest` already there).

- [ ] **Step 2: Run tests to verify they fail**

```bash
cd apps/ce_workflow_agent && ../../.venv/bin/python -m unittest test_regression_staleness -v
```

Expected: the 2 new tests FAIL (`KeyError: 'staleness'` or similar) — the existing 5 from Task 1 still pass.

- [ ] **Step 3: Write the implementation**

In `apps/ce_workflow_agent/app.py`, find:

```python
def _grouped_regression_cases(slug: str) -> list:
    cases = REGRESSION_CASES.get(slug, [])
    if slug == "user-query":
        tc_groups, group_order, group_keys = USER_QUERY_TC_GROUPS, USER_QUERY_GROUP_ORDER, USER_QUERY_GROUP_KEYS
    elif slug == "outapp-ticket":
        tc_groups = {tc_id: cfg["request_type_label"] for tc_id, cfg in OUTAPP_TC_CONFIG.items()}
        group_order, group_keys = OUTAPP_TICKET_GROUP_ORDER, OUTAPP_TICKET_GROUP_KEYS
    else:
        return cases

    def _sort_key(indexed_tc):
        original_index, tc = indexed_tc
        group = tc_groups.get(tc["id"])
        group_rank = group_order.index(group) if group in group_order else len(group_order)
        return (group_rank, original_index)

    ordered = sorted(enumerate(cases), key=_sort_key)
    result = []
    for _, tc in ordered:
        group = tc_groups.get(tc["id"])
        result.append({**tc, "group": group, "group_key": group_keys.get(group)})
    return result
```

Replace with:

```python
def _grouped_regression_cases(slug: str) -> list:
    cases = REGRESSION_CASES.get(slug, [])
    if slug == "user-query":
        tc_groups, group_order, group_keys = USER_QUERY_TC_GROUPS, USER_QUERY_GROUP_ORDER, USER_QUERY_GROUP_KEYS
    elif slug == "outapp-ticket":
        tc_groups = {tc_id: cfg["request_type_label"] for tc_id, cfg in OUTAPP_TC_CONFIG.items()}
        group_order, group_keys = OUTAPP_TICKET_GROUP_ORDER, OUTAPP_TICKET_GROUP_KEYS
    else:
        return [{**tc, "staleness": _regression_case_staleness(tc)} for tc in cases]

    def _sort_key(indexed_tc):
        original_index, tc = indexed_tc
        group = tc_groups.get(tc["id"])
        group_rank = group_order.index(group) if group in group_order else len(group_order)
        return (group_rank, original_index)

    ordered = sorted(enumerate(cases), key=_sort_key)
    result = []
    for _, tc in ordered:
        group = tc_groups.get(tc["id"])
        result.append({
            **tc, "group": group, "group_key": group_keys.get(group),
            "staleness": _regression_case_staleness(tc),
        })
    return result
```

- [ ] **Step 4: Run tests to verify they pass**

```bash
cd apps/ce_workflow_agent && ../../.venv/bin/python -m unittest test_regression_staleness -v
```

Expected: all 7 tests PASS.

- [ ] **Step 5: Compile-check, run full suite, and commit**

```bash
.venv/bin/python -m compileall -q apps/ce_workflow_agent
.venv/bin/python -m unittest discover -s apps/ce_workflow_agent -p 'test_*.py'
git add apps/ce_workflow_agent/app.py apps/ce_workflow_agent/test_regression_staleness.py
git commit -m "Wire staleness into _grouped_regression_cases() for both code paths"
```

---

### Task 3: Render the badge in `feature_detail.html`

**Files:**
- Modify: `apps/ce_workflow_agent/templates/feature_detail.html:271`
- Test: `apps/ce_workflow_agent/test_regression_staleness.py` (extend the file from Tasks 1-2)

**Interfaces:**
- Consumes: `tc.staleness` (dict or `None`/absent per Task 2) inside the existing `{% for tc in ... %}` loop this line already lives in.

- [ ] **Step 1: Write the failing test**

Append to `apps/ce_workflow_agent/test_regression_staleness.py` (before `if __name__ == "__main__":`):

```python
class FeatureDetailStalenessTemplateTest(unittest.TestCase):
    def test_template_renders_staleness_line_conditionally(self):
        template = (APP_DIR / "templates" / "feature_detail.html").read_text(encoding="utf-8")
        self.assertIn("{% if tc.staleness %}", template)
        self.assertIn("tc.staleness.verified", template)
        self.assertIn("tc.staleness.stale", template)
        self.assertIn("tc.staleness.days_since", template)
        self.assertIn("var(--warn)", template)


if __name__ == "__main__":
    unittest.main()
```

- [ ] **Step 2: Run test to verify it fails**

```bash
cd apps/ce_workflow_agent && ../../.venv/bin/python -m unittest test_regression_staleness -v
```

Expected: the new test FAILS — none of those strings exist in the template yet.

- [ ] **Step 3: Add the template line**

In `apps/ce_workflow_agent/templates/feature_detail.html`, find:

```html
    <div class="muted" style="font-size:11px; margin-top:4px; text-align:right">Lần chạy gần nhất: <span id="tc-lastrun-{{ tc.id }}">Chưa chạy lần nào</span></div>
```

Replace with:

```html
    <div class="muted" style="font-size:11px; margin-top:4px; text-align:right">Lần chạy gần nhất: <span id="tc-lastrun-{{ tc.id }}">Chưa chạy lần nào</span></div>
    {% if tc.staleness %}
    <div id="tc-staleness-{{ tc.id }}" class="{% if not tc.staleness.stale %}muted{% endif %}" style="font-size:11px; margin-top:2px; text-align:right{% if tc.staleness.stale %}; color:var(--warn){% endif %}">{% if tc.staleness.stale %}⚠️ {% endif %}Verify thật lần cuối: {{ tc.staleness.verified }}{% if tc.staleness.stale %} ({{ tc.staleness.days_since }} ngày trước) — có thể đã lỗi thời{% endif %}</div>
    {% endif %}
```

- [ ] **Step 4: Run test to verify it passes**

```bash
cd apps/ce_workflow_agent && ../../.venv/bin/python -m unittest test_regression_staleness -v
```

Expected: all 8 tests PASS.

- [ ] **Step 5: Compile-check, run full suite, and commit**

```bash
.venv/bin/python -m compileall -q apps/ce_workflow_agent
.venv/bin/python -m unittest discover -s apps/ce_workflow_agent -p 'test_*.py'
git diff --check
git add apps/ce_workflow_agent/templates/feature_detail.html apps/ce_workflow_agent/test_regression_staleness.py
git commit -m "Render staleness badge line in feature_detail.html's regression tab"
```

- [ ] **Step 6: Manual verification (recommended, not strictly required)**

Unlike this session's other plans, this change has no live-CS-Tool dependency — it's pure Python + Jinja/CSS. Still, a quick visual check is worth doing: start the web app (`.venv/bin/uvicorn app:app --host 0.0.0.0 --port 8800 --app-dir apps/ce_workflow_agent`), temporarily set `"verified": "2020-01-01"` on one real `REGRESSION_CASES` entry that already has `"automated"` set, open that feature's page, confirm the ⚠️ warning line renders correctly styled below "Lần chạy gần nhất", then revert the temporary edit (this plan does not add or keep any real `"verified"` dates — that's deliberately left for engineers to fill in going forward).

## Self-Review Notes (completed during planning)

- **Spec coverage**: new `"verified"` field convention (documented via code comment in Task 1, not enforced by code — matches spec's "no new UI to set it" and "edited by hand" choices), `REGRESSION_STALENESS_DAYS = 60` constant (Task 1), pure-Python no-external-calls helper (Task 1), wiring into both `_grouped_regression_cases()` code paths (Task 2 — this corrects an ambiguity in the spec, which only mentioned "the function that already merges group/group_key" without flagging that 6 of 8 slugs skip that merge entirely via an early return; the plan's Task 2 explicitly fixes both paths), template badge only when `tc.staleness` truthy (Task 3) — all covered.
- **Placeholder scan**: no TBD/TODO; every step shows literal code.
- **Type consistency**: `_regression_case_staleness(tc)`'s return shape (`{"verified", "days_since", "stale"}` or `None`) defined in Task 1 is consumed identically by Task 2's wiring and Task 3's template (`tc.staleness.verified`/`.stale`/`.days_since`) — field names verified consistent across all 3 tasks.
- **Correction vs. spec**: spec's illustrative CSS var guess (`var(--danger)`) was corrected to the actual convention used by the existing staleness banner (`var(--warn)`/`--warn-soft`), confirmed by reading `feature_detail.html`'s real staleness-banner markup.
