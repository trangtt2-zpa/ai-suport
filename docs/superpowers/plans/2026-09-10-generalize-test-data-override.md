# Generalize Test-Data Override Mechanism (TPE pilot) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Extend the persisted, Run-honoring test-data override mechanism that currently only
exists for `user-query` so `tpe-transaction` gets the same mechanism, with the underlying
machinery generalized by `slug` so future features can be added by config alone.

**Architecture:** Add a `TPE_TC_OVERRIDE_FIELDS` config (same shape as the existing
`USER_QUERY_TC_OVERRIDE_FIELDS`) and a `TC_OVERRIDE_FIELDS_BY_SLUG` dispatch dict. Change
`_resolve_override_values()` and `_with_current_test_data()` to take an explicit `slug` parameter
instead of hardcoding `"user-query"`. Merge the two hardcoded
`/features/user-query/test-data-override/save|reset` routes into one parametrized
`/features/{slug}/test-data-override/save|reset` pair. Wire
`tpe_transaction_regression_run()` to read resolved override values. Generalize
`feature_detail()`'s override-row-building block and `feature_detail.html`'s Jinja conditions
(`slug == 'user-query'` → `slug in tc_override_slugs`) and JS fetch URLs (hardcoded path → the
template's existing `SLUG` variable).

**Tech Stack:** FastAPI, Jinja2, vanilla JS, `unittest`, SQLite (via `service_test_data_override.py`,
unchanged).

## Global Constraints

- Follow the "Reused-CLI-as-library" and "single source of truth" conventions already in place —
  `service_test_data_override.py` needs ZERO changes (verified: every function already takes
  `feature_slug` as an explicit parameter, no hardcoded `"user-query"` anywhere in that file).
- `_resolve_override_values` and `_with_current_test_data` must never mutate `REGRESSION_CASES`
  (module-level, shared across every request) — always build and return a new dict/list, exactly
  like the current `user-query`-only versions already do.
- The old `/features/user-query/test-data-override/save` and `/reset` routes are REMOVED (not
  kept in parallel) — replaced by the parametrized `/features/{slug}/...` pair. The JS and any
  tests referencing the old hardcoded URLs must be updated in the same task that removes them.
- Every existing `user-query` override test must still pass after generalization — this is a
  refactor of shared machinery, not a rewrite; user-query behavior must not regress.
- `tpe-transaction`'s override fields are `user_id` for TC-01 only, and `search_value` for
  TC-02/03/04/05/06/09 — never `info_type` (that field is fixed per-TC by design, it identifies
  *which* TC this is, not something an operator should be able to change).
- Do not touch `outapp-ticket`, `freeze-balance`, or `money-recovery` — those stay on the
  `_TESTDATA_RESOLVERS_BY_SLUG` (read-only, live-value-display) mechanism, unchanged, and keep
  using "Test Data Factory" for their Update Data tab content.
- Spec reference: `docs/superpowers/specs/2026-09-10-generalize-test-data-override-design.md`.
  Note one correction versus that spec: the code path that needs to gain override support for
  non-grouped slugs (`tpe-transaction`, `freeze-balance`, `money-recovery`) is the `else:` branch
  of `_grouped_regression_cases()` (`app.py` ~line 5280), not an `elif` inside the grouped-path
  loop as the spec sketched — the grouped-path loop is only reached for `user-query` and
  `outapp-ticket`. This plan's tasks reflect the corrected location; treat this plan's exact
  file/line references as authoritative where they differ from the spec's illustrative sketch.

---

## File Structure

All changes land in 3 existing files — no new source files:

- `apps/ce_workflow_agent/app.py` — config, generalized helpers, generalized routes, TPE run
  route wiring, `feature_detail()` context building.
- `apps/ce_workflow_agent/templates/feature_detail.html` — Jinja conditions + JS fetch URLs.
- `apps/ce_workflow_agent/test_user_query_test_data_override_route.py` — updated in place for the
  new generalized signatures/route names (still covers `user-query`; this file is not renamed,
  since it started as user-query-specific and most of its tests stay scoped to user-query).

One new test file:

- `apps/ce_workflow_agent/test_tpe_test_data_override_route.py` — mirrors the structure of
  `test_user_query_test_data_override_route.py`, scoped to `tpe-transaction`.

---

### Task 1: Add `TPE_TC_OVERRIDE_FIELDS` config and `TC_OVERRIDE_FIELDS_BY_SLUG` dispatch dict

**Files:**
- Modify: `apps/ce_workflow_agent/app.py:1672` (insert new config after
  `USER_QUERY_TC_OVERRIDE_FIELDS` and before the existing `_resolve_override_values` def at
  line 1675)
- Modify: `apps/ce_workflow_agent/app.py` — `REGRESSION_CASES["tpe-transaction"]` entries for
  TC-02, TC-03, TC-04, TC-05, TC-06, TC-09 (lines ~4726-4886): add `"key": "search_value"` to
  each TC's primary value `test_data` entry (the entries currently have no `"key"` at all except
  TC-02's separate "UserId (để đối chiếu)" entry, which already has `"key": "user_id"` and stays
  untouched).
- Test: `apps/ce_workflow_agent/test_tpe_test_data_override_route.py` (new file)

**Interfaces:**
- Produces: `TPE_TC_OVERRIDE_FIELDS: dict[str, list[dict]]` (same shape as
  `USER_QUERY_TC_OVERRIDE_FIELDS` — each entry `{"key": str, "label": str, "default": Callable[[], Any]}`).
- Produces: `TC_OVERRIDE_FIELDS_BY_SLUG: dict[str, dict]` mapping `"user-query"` →
  `USER_QUERY_TC_OVERRIDE_FIELDS` and `"tpe-transaction"` → `TPE_TC_OVERRIDE_FIELDS`. Later tasks
  read this dict instead of hardcoding `"user-query"`.

- [ ] **Step 1: Write the failing test for the config shape**

Create `apps/ce_workflow_agent/test_tpe_test_data_override_route.py`:

```python
import os
import sys
import unittest
from pathlib import Path

APP_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(APP_DIR))
os.environ.setdefault("WEB_PASSWORD", "test-password")
os.environ.setdefault("OUTAPP_TICKET_TEST_USER_ID", "250505000000976")
os.environ.setdefault("WEB_SECRET_KEY", "test-secret-key")

import app as webapp  # noqa: E402


class TpeOverrideConfigTest(unittest.TestCase):
    def test_tc01_has_only_user_id_field(self):
        fields = webapp.TPE_TC_OVERRIDE_FIELDS["TC-01"]
        self.assertEqual({f["key"] for f in fields}, {"user_id"})

    def test_search_tcs_have_only_search_value_field(self):
        for tc_id in ["TC-02", "TC-03", "TC-04", "TC-05", "TC-06", "TC-09"]:
            fields = webapp.TPE_TC_OVERRIDE_FIELDS[tc_id]
            self.assertEqual(
                {f["key"] for f in fields}, {"search_value"}, f"unexpected fields for {tc_id}",
            )

    def test_no_info_type_field_anywhere(self):
        for tc_id, fields in webapp.TPE_TC_OVERRIDE_FIELDS.items():
            keys = {f["key"] for f in fields}
            self.assertNotIn("info_type", keys, f"{tc_id} must not expose info_type as overridable")

    def test_tc07_tc08_have_no_schema_entry(self):
        self.assertNotIn("TC-07", webapp.TPE_TC_OVERRIDE_FIELDS)
        self.assertNotIn("TC-08", webapp.TPE_TC_OVERRIDE_FIELDS)

    def test_defaults_match_tpe_tc_config_search_values(self):
        for tc_id in ["TC-02", "TC-03", "TC-04", "TC-05", "TC-06", "TC-09"]:
            field = webapp.TPE_TC_OVERRIDE_FIELDS[tc_id][0]
            self.assertEqual(field["default"](), webapp.TPE_TC_CONFIG[tc_id]["search_value"])


class OverrideFieldsBySlugDispatchTest(unittest.TestCase):
    def test_dispatch_dict_has_both_slugs(self):
        self.assertIs(webapp.TC_OVERRIDE_FIELDS_BY_SLUG["user-query"], webapp.USER_QUERY_TC_OVERRIDE_FIELDS)
        self.assertIs(webapp.TC_OVERRIDE_FIELDS_BY_SLUG["tpe-transaction"], webapp.TPE_TC_OVERRIDE_FIELDS)

    def test_other_slugs_not_present(self):
        for slug in ["outapp-ticket", "freeze-balance", "money-recovery"]:
            self.assertNotIn(slug, webapp.TC_OVERRIDE_FIELDS_BY_SLUG)


class TpeRegressionCasesHaveSearchValueKeyTest(unittest.TestCase):
    def test_search_tcs_test_data_carries_search_value_key(self):
        cases = {tc["id"]: tc for tc in webapp.REGRESSION_CASES["tpe-transaction"]}
        for tc_id in ["TC-02", "TC-03", "TC-04", "TC-05", "TC-06", "TC-09"]:
            keys = {e.get("key") for e in cases[tc_id]["test_data"] if e.get("key")}
            self.assertIn("search_value", keys, f"{tc_id} test_data missing key=search_value")

    def test_tc02_still_has_user_id_reference_field(self):
        cases = {tc["id"]: tc for tc in webapp.REGRESSION_CASES["tpe-transaction"]}
        keys = {e.get("key") for e in cases["TC-02"]["test_data"] if e.get("key")}
        self.assertIn("user_id", keys)


if __name__ == "__main__":
    unittest.main()
```

- [ ] **Step 2: Run test to verify it fails**

Run: `.venv/bin/python -m unittest apps.ce_workflow_agent.test_tpe_test_data_override_route -v`
(run from repo root; or `cd apps/ce_workflow_agent && ../../.venv/bin/python -m unittest test_tpe_test_data_override_route -v`)
Expected: FAIL with `AttributeError: module 'app' has no attribute 'TPE_TC_OVERRIDE_FIELDS'` (and
similar for `TC_OVERRIDE_FIELDS_BY_SLUG`), and the `search_value` key assertions fail too since
`REGRESSION_CASES` doesn't have those keys yet.

- [ ] **Step 3: Add the config to app.py**

Insert immediately after `USER_QUERY_TC_OVERRIDE_FIELDS`'s closing `}` (app.py:1672), before the
existing `def _resolve_override_values(tc_id: str) -> dict:` at line 1675:

```python

# Field schema mirroring USER_QUERY_TC_OVERRIDE_FIELDS above, for tpe-transaction (pilot feature
# for generalizing the override-and-run mechanism beyond user-query — see
# docs/superpowers/specs/2026-09-10-generalize-test-data-override-design.md). "info_type" ("Loại
# thông tin") is deliberately NOT overridable here — it's fixed per TC by design (it's what makes
# TC-02 test TransID search vs TC-05 testing Phone number search), not operator-editable data.
TPE_TC_OVERRIDE_FIELDS = {
    "TC-01": [
        {"key": "user_id", "label": "UserId", "default": lambda: _require_test_user_id()},
    ],
    "TC-02": [
        {"key": "search_value", "label": "TransID",
         "default": lambda: TPE_TC_CONFIG["TC-02"]["search_value"]},
    ],
    "TC-03": [
        {"key": "search_value", "label": "AppUser",
         "default": lambda: TPE_TC_CONFIG["TC-03"]["search_value"]},
    ],
    "TC-04": [
        {"key": "search_value", "label": "AppTransID",
         "default": lambda: TPE_TC_CONFIG["TC-04"]["search_value"]},
    ],
    "TC-05": [
        {"key": "search_value", "label": "Phone number",
         "default": lambda: TPE_TC_CONFIG["TC-05"]["search_value"]},
    ],
    "TC-06": [
        {"key": "search_value", "label": "RefTransID",
         "default": lambda: TPE_TC_CONFIG["TC-06"]["search_value"]},
    ],
    "TC-09": [
        {"key": "search_value", "label": "Description",
         "default": lambda: TPE_TC_CONFIG["TC-09"]["search_value"]},
    ],
}
```

`TPE_TC_CONFIG` is defined later in the file (line 1704), but that's fine — these are `lambda`s,
evaluated lazily at call time, not at module-load time, so the forward reference resolves fine
(same pattern the existing `USER_QUERY_TC_OVERRIDE_FIELDS` already uses for `USER_QUERY_TC_CONFIG`,
also defined after it).

Now add the dispatch dict. It needs both `USER_QUERY_TC_OVERRIDE_FIELDS` and the new
`TPE_TC_OVERRIDE_FIELDS` in scope, so place it right after `TPE_TC_CONFIG`'s closing `}`
(app.py:1712), before the `TEST_DATA_GUIDE` comment block that currently follows:

```python

TC_OVERRIDE_FIELDS_BY_SLUG = {
    "user-query": USER_QUERY_TC_OVERRIDE_FIELDS,
    "tpe-transaction": TPE_TC_OVERRIDE_FIELDS,
}
```

- [ ] **Step 4: Add `"key": "search_value"` to the 6 TPE regression-case test_data entries**

In `REGRESSION_CASES["tpe-transaction"]`, edit each TC's primary value entry (the first item in
its `test_data` list) to add `"key": "search_value"`:

TC-02 (app.py ~line 4727):
```python
                {"label": "TransID", "value": "260730000001405 (lấy từ cột \"Mã giao dịch\" của TC-01)", "key": "search_value"},
```

TC-05 (app.py ~line 4764):
```python
                {"label": "Phone number", "value": "0332154460", "key": "search_value"},
```

TC-04 (app.py ~line 4798):
```python
                {"label": "AppTransID", "value": "260818_123020_1787025705980 (lấy từ cột \"Mã đơn hàng\" của TC-05)", "key": "search_value"},
```

TC-09 (app.py ~line 4824):
```python
                {"label": "Description", "value": "Rút sổ kỳ hạn (lấy từ cột \"Ghi chú\" của TC-05)", "key": "search_value"},
```

TC-03 (app.py ~line 4848):
```python
                {"label": "AppUser", "value": "demo (lấy từ cột \"App User\" của TC-04)", "key": "search_value"},
```

TC-06 (app.py ~line 4883):
```python
                {"label": "RefTransID", "value": "260907000000662 (lấy từ cột \"RefTransID\" của TC-05)", "key": "search_value"},
```

Only the `"label"`/`"value"` text stays exactly as-is — only the trailing `, "key": "search_value"`
is added to each dict literal. TC-01 is untouched (its `test_data` already has `"key": "user_id"`
and `"key": "info_type"` from the pre-existing resolver mechanism — Task 3 covers how those two
mechanisms compose).

- [ ] **Step 5: Run test to verify it passes**

Run: `.venv/bin/python -m unittest apps.ce_workflow_agent.test_tpe_test_data_override_route -v`
Expected: PASS (all tests in the new file green).

- [ ] **Step 6: Run the full existing suite to confirm no regressions**

Run: `.venv/bin/python -m unittest discover -s apps/ce_workflow_agent -p 'test_*.py'`
Expected: PASS — adding a new module-level dict and a `"key"` field to existing test_data dicts
must not change any existing test's outcome (nothing yet reads `TPE_TC_OVERRIDE_FIELDS` or the
new keys except the new test file).

- [ ] **Step 7: Commit**

```bash
git add apps/ce_workflow_agent/app.py apps/ce_workflow_agent/test_tpe_test_data_override_route.py
git commit -m "feat: add TPE_TC_OVERRIDE_FIELDS config for tpe-transaction override pilot"
```

---

### Task 2: Generalize `_resolve_override_values()` to take an explicit `slug`

**Files:**
- Modify: `apps/ce_workflow_agent/app.py:1675-1684` (`_resolve_override_values` definition)
- Modify: `apps/ce_workflow_agent/app.py` — all 9 call sites inside `user_query_regression_run()`
  (lines 6608, 6648, 6681, 6720, 6745, 6778, 6789, 6853, 6932)
- Modify: `apps/ce_workflow_agent/test_user_query_test_data_override_route.py` — update calls to
  match the new 2-arg signature

**Interfaces:**
- Consumes: `TC_OVERRIDE_FIELDS_BY_SLUG` from Task 1.
- Produces: `_resolve_override_values(slug: str, tc_id: str) -> dict` (was `(tc_id: str) -> dict`).
  Task 3 and Task 5 call this generalized signature.

- [ ] **Step 1: Update the existing test file's calls to the new signature (still expected to fail)**

In `apps/ce_workflow_agent/test_user_query_test_data_override_route.py`, update every
`webapp._resolve_override_values("TC-NN")` call to `webapp._resolve_override_values("user-query", "TC-NN")`:

```python
    def test_returns_defaults_when_nothing_overridden(self):
        with patch.object(webapp.tdovsvc, "get_current_value", side_effect=lambda _f, _t, _k, default: default):
            values = webapp._resolve_override_values("user-query", "TC-02")
        self.assertEqual(values["user_id"], "250505000000976")
        self.assertEqual(values["search_value"], "040300018544")

    def test_returns_override_when_present(self):
        def fake_get_current_value(_feature, tc_id, field_key, default):
            if tc_id == "TC-02" and field_key == "search_value":
                return "099999999999"
            return default

        with patch.object(webapp.tdovsvc, "get_current_value", side_effect=fake_get_current_value):
            values = webapp._resolve_override_values("user-query", "TC-02")
        self.assertEqual(values["search_value"], "099999999999")
        self.assertEqual(values["user_id"], "250505000000976")

    def test_tc03_has_only_search_value_field_not_user_id(self):
        with patch.object(webapp.tdovsvc, "get_current_value", side_effect=lambda _f, _t, _k, default: default):
            values = webapp._resolve_override_values("user-query", "TC-03")
        self.assertEqual(set(values.keys()), {"search_value"})
        self.assertEqual(values["search_value"], "999999999999999")

    def test_tc12_has_only_file_path_field(self):
        with patch.object(webapp.tdovsvc, "get_current_value", side_effect=lambda _f, _t, _k, default: default):
            values = webapp._resolve_override_values("user-query", "TC-12")
        self.assertEqual(set(values.keys()), {"file_path"})

    def test_unknown_tc_returns_empty_dict(self):
        self.assertEqual(webapp._resolve_override_values("user-query", "TC-99"), {})
```

Also add 2 new tests confirming slug isolation (a tpe-transaction TC-id string collision with a
user-query TC-id must not leak fields across slugs):

```python
    def test_slug_isolation_tpe_tc02_not_confused_with_user_query_tc02(self):
        with patch.object(webapp.tdovsvc, "get_current_value", side_effect=lambda _f, _t, _k, default: default):
            uq_values = webapp._resolve_override_values("user-query", "TC-02")
            tpe_values = webapp._resolve_override_values("tpe-transaction", "TC-02")
        self.assertEqual(set(uq_values.keys()), {"user_id", "search_value"})
        self.assertEqual(set(tpe_values.keys()), {"search_value"})

    def test_unknown_slug_returns_empty_dict(self):
        self.assertEqual(webapp._resolve_override_values("no-such-slug", "TC-02"), {})
```

- [ ] **Step 2: Run test to verify it fails**

Run: `.venv/bin/python -m unittest apps.ce_workflow_agent.test_user_query_test_data_override_route -v`
Expected: FAIL — `TypeError: _resolve_override_values() takes 1 positional argument but 2 were given`.

- [ ] **Step 3: Generalize `_resolve_override_values`**

Replace app.py:1675-1684:

```python
def _resolve_override_values(tc_id: str) -> dict:
    """Current value (override if saved, else default) for every overridable field of `tc_id`.
    Single source both the Run route and the Data Test tab / Regression tab display resolve
    through, so none of them can drift from what the others show/use."""
    return {
        field["key"]: tdovsvc.get_current_value(
            "user-query", tc_id, field["key"], field["default"](),
        )
        for field in USER_QUERY_TC_OVERRIDE_FIELDS.get(tc_id, [])
    }
```

with:

```python
def _resolve_override_values(slug: str, tc_id: str) -> dict:
    """Current value (override if saved, else default) for every overridable field of `tc_id`
    under `slug`. Single source both the Run route and the Data Test tab / Regression tab display
    resolve through, so none of them can drift from what the others show/use. `slug` must be a
    key in TC_OVERRIDE_FIELDS_BY_SLUG (defined below, after TPE_TC_CONFIG) — an unknown slug or
    tc_id simply yields no overridable fields, same as today's unknown-tc_id behavior."""
    return {
        field["key"]: tdovsvc.get_current_value(
            slug, tc_id, field["key"], field["default"](),
        )
        for field in TC_OVERRIDE_FIELDS_BY_SLUG.get(slug, {}).get(tc_id, [])
    }
```

Note `TC_OVERRIDE_FIELDS_BY_SLUG` is defined further down in the file (after `TPE_TC_CONFIG`,
per Task 1 Step 3) — same forward-reference pattern already at play for `USER_QUERY_TC_CONFIG`,
safe because the dict is only read inside the function body, not at module-load time.

- [ ] **Step 4: Update all 9 call sites inside `user_query_regression_run()`**

All 9 occurrences follow the exact literal pattern `_resolve_override_values("TC-` — replace
every one with `_resolve_override_values("user-query", "TC-` (use a project-wide find/replace of
that literal string; it is unique to these 9 call sites plus the function definition itself,
which uses a different literal `_resolve_override_values(slug: str, tc_id: str)` and won't match).

The 9 lines (all inside `user_query_regression_run`, app.py:6603-6940ish) before/after:

```python
        values = _resolve_override_values("TC-07")
```
→
```python
        values = _resolve_override_values("user-query", "TC-07")
```

(and identically for `"TC-08"`, `"TC-09"`, `"TC-10"` (inline as
`_resolve_override_values("TC-10")["user_id"]`), `"TC-11"` (inline as
`_resolve_override_values("TC-11")["user_id"]`), `"TC-12"` (inline as
`_resolve_override_values("TC-12")["file_path"]`), `"TC-13"` (inline as
`_resolve_override_values("TC-13")["file_path"]`), `"TC-20"` (inline as
`_resolve_override_values("TC-20")["user_id"]`), and the generic `values = _resolve_override_values(tc_id)`
at line 6932 — that last one takes the *variable* `tc_id`, not a literal, so it needs a distinct
edit: `values = _resolve_override_values("user-query", tc_id)`).

- [ ] **Step 5: Run test to verify it passes**

Run: `.venv/bin/python -m unittest apps.ce_workflow_agent.test_user_query_test_data_override_route -v`
Expected: PASS.

- [ ] **Step 6: Run the full suite**

Run: `.venv/bin/python -m unittest discover -s apps/ce_workflow_agent -p 'test_*.py'`
Expected: PASS — `user_query_regression_run()`'s behavior for every TC is unchanged (same slug,
same values), only the explicit parameter changed.

- [ ] **Step 7: Commit**

```bash
git add apps/ce_workflow_agent/app.py apps/ce_workflow_agent/test_user_query_test_data_override_route.py
git commit -m "refactor: generalize _resolve_override_values to take an explicit slug"
```

---

### Task 3: Generalize `_with_current_test_data()` and `_grouped_regression_cases()` composition

**Files:**
- Modify: `apps/ce_workflow_agent/app.py:5224-5246` (`_with_current_test_data`)
- Modify: `apps/ce_workflow_agent/app.py:5272-5305` (`_grouped_regression_cases`)
- Modify: `apps/ce_workflow_agent/test_user_query_test_data_override_route.py` — update the 3
  `_grouped_regression_cases` tests already present (they call it with no slug-signature change
  needed, since `_grouped_regression_cases(slug)` itself is unchanged — only add new
  tpe-transaction-scoped tests to the new test file)
- Test: `apps/ce_workflow_agent/test_tpe_test_data_override_route.py` (extend)

**Interfaces:**
- Consumes: `TC_OVERRIDE_FIELDS_BY_SLUG` (Task 1), `_TESTDATA_RESOLVERS_BY_SLUG` (pre-existing,
  app.py:2232).
- Produces: `_with_current_test_data(slug: str, tc: dict, overrides: dict) -> dict` (was
  `(tc: dict, overrides: dict) -> dict`).

**Why resolvers run BEFORE overrides (composition order matters):** `tpe-transaction`'s existing
`_TPE_TESTDATA_RESOLVERS` (app.py:2228-2231) resolves BOTH `"user_id"` and `"info_type"` keys —
`"user_id"` is used on TC-01 (which becomes override-controlled by this task) AND, separately, on
TC-02's *informational* "UserId (để đối chiếu)" field (display-only, never fed into the actual
search — verified in `browser_tpe.py`'s `search_transactions()`: `user_id` there is a
verification/fallback param, not the searched value when `search_value` is explicitly passed).
If overrides ran first and resolvers ran second, the resolver would blindly overwrite TC-01's
just-applied override with the live default, silently discarding it. Running resolvers first,
then overrides, means: resolvers set the live/display value for every resolver-covered key
first, then overrides (which only ever touch keys present in that slug's
`TC_OVERRIDE_FIELDS_BY_SLUG` entry — for TC-01 that's `{"user_id"}` only) win for the keys they
own, while TC-02's `"user_id"` (not an override-covered key for TC-02) keeps showing the
resolver's live value untouched, and TC-01's `"info_type"` (also not override-covered) likewise
keeps the resolver's live value.

- [ ] **Step 1: Write the failing tests**

Append to `apps/ce_workflow_agent/test_tpe_test_data_override_route.py`:

```python
class TpeRegressionTabTestDataReflectsOverrideTest(unittest.TestCase):
    def test_tc02_test_data_shows_overridden_search_value(self):
        with patch.object(
            webapp.tdovsvc, "list_overrides",
            return_value={("TC-02", "search_value"): "099999999999"},
        ):
            cases = webapp._grouped_regression_cases("tpe-transaction")
        tc02 = next(tc for tc in cases if tc["id"] == "TC-02")
        search_value_entry = next(e for e in tc02["test_data"] if e.get("key") == "search_value")
        self.assertEqual(search_value_entry["value"], "099999999999")

    def test_tc02_test_data_shows_default_when_no_override(self):
        with patch.object(webapp.tdovsvc, "list_overrides", return_value={}):
            cases = webapp._grouped_regression_cases("tpe-transaction")
        tc02 = next(tc for tc in cases if tc["id"] == "TC-02")
        search_value_entry = next(e for e in tc02["test_data"] if e.get("key") == "search_value")
        self.assertEqual(search_value_entry["value"], "260730000001405")

    def test_tc01_user_id_override_not_clobbered_by_resolver(self):
        with patch.object(
            webapp.tdovsvc, "list_overrides",
            return_value={("TC-01", "user_id"): "999999999999999"},
        ):
            cases = webapp._grouped_regression_cases("tpe-transaction")
        tc01 = next(tc for tc in cases if tc["id"] == "TC-01")
        user_id_entry = next(e for e in tc01["test_data"] if e.get("key") == "user_id")
        self.assertEqual(user_id_entry["value"], "999999999999999")

    def test_tc01_info_type_still_resolved_live_not_overridden(self):
        with patch.object(webapp.tdovsvc, "list_overrides", return_value={}):
            cases = webapp._grouped_regression_cases("tpe-transaction")
        tc01 = next(tc for tc in cases if tc["id"] == "TC-01")
        info_type_entry = next(e for e in tc01["test_data"] if e.get("key") == "info_type")
        self.assertEqual(info_type_entry["value"], webapp.btpesvc.DEFAULT_INFO_TYPE)

    def test_tc02_user_id_reference_field_still_resolved_live(self):
        with patch.object(webapp.tdovsvc, "list_overrides", return_value={}):
            cases = webapp._grouped_regression_cases("tpe-transaction")
        tc02 = next(tc for tc in cases if tc["id"] == "TC-02")
        user_id_entry = next(e for e in tc02["test_data"] if e.get("key") == "user_id")
        self.assertEqual(user_id_entry["value"], "250505000000976")

    def test_original_regression_cases_test_data_never_mutated(self):
        def tc02_search_value_entry():
            tc02_source = next(
                tc for tc in webapp.REGRESSION_CASES["tpe-transaction"] if tc["id"] == "TC-02"
            )
            return next(e for e in tc02_source["test_data"] if e.get("key") == "search_value")

        original_value = tc02_search_value_entry()["value"]
        with patch.object(
            webapp.tdovsvc, "list_overrides",
            return_value={("TC-02", "search_value"): "099999999999"},
        ):
            webapp._grouped_regression_cases("tpe-transaction")
        still_original_value = tc02_search_value_entry()["value"]
        self.assertEqual(still_original_value, original_value)
        self.assertNotEqual(still_original_value, "099999999999")
```

- [ ] **Step 2: Run test to verify it fails**

Run: `.venv/bin/python -m unittest apps.ce_workflow_agent.test_tpe_test_data_override_route -v`
Expected: FAIL — `_grouped_regression_cases("tpe-transaction")` currently only applies the
read-only resolver mechanism, so override values are never reflected (the
`test_tc02_test_data_shows_overridden_search_value` and `test_tc01_user_id_override_not_clobbered_by_resolver`
assertions fail).

- [ ] **Step 3: Generalize `_with_current_test_data`**

Replace app.py:5224-5246:

```python
def _with_current_test_data(tc: dict, overrides: dict) -> dict:
    """Returns a NEW tc dict whose test_data entries reflect the current override-or-default
    value for every field the Data Test tab can edit — never mutates the original REGRESSION_CASES
    entry, since that's shared, module-level state read by every request."""
    fields = USER_QUERY_TC_OVERRIDE_FIELDS.get(tc["id"])
    if not fields:
        return tc
    default_by_key = {f["key"]: f["default"] for f in fields}
    new_test_data = []
    for entry in tc["test_data"]:
        entry = dict(entry)
        key = entry.get("key")
        if key and key in default_by_key:
            override_key = (tc["id"], key)
            if override_key in overrides:
                entry["value"] = overrides[override_key]
            else:
                try:
                    entry["value"] = default_by_key[key]()
                except HTTPException:
                    entry["value"] = "(chưa cấu hình OUTAPP_TICKET_TEST_USER_ID)"
        new_test_data.append(entry)
    return {**tc, "test_data": new_test_data}
```

with:

```python
def _with_current_test_data(slug: str, tc: dict, overrides: dict) -> dict:
    """Returns a NEW tc dict whose test_data entries reflect the current override-or-default
    value for every field the Data Test tab can edit under `slug` — never mutates the original
    REGRESSION_CASES entry, since that's shared, module-level state read by every request."""
    fields = TC_OVERRIDE_FIELDS_BY_SLUG.get(slug, {}).get(tc["id"])
    if not fields:
        return tc
    default_by_key = {f["key"]: f["default"] for f in fields}
    new_test_data = []
    for entry in tc["test_data"]:
        entry = dict(entry)
        key = entry.get("key")
        if key and key in default_by_key:
            override_key = (tc["id"], key)
            if override_key in overrides:
                entry["value"] = overrides[override_key]
            else:
                try:
                    entry["value"] = default_by_key[key]()
                except HTTPException:
                    entry["value"] = "(chưa cấu hình OUTAPP_TICKET_TEST_USER_ID)"
        new_test_data.append(entry)
    return {**tc, "test_data": new_test_data}
```

- [ ] **Step 4: Update the grouped-path call site in `_grouped_regression_cases`**

At app.py:5296-5297, change:

```python
        if slug == "user-query":
            tc = _with_current_test_data(tc, overrides)
```

to:

```python
        if slug == "user-query":
            tc = _with_current_test_data(slug, tc, overrides)
```

(This branch is only reached for `slug == "user-query"` — `tpe-transaction` never enters this
grouped-path loop, it returns earlier from the `else:` branch handled in the next step. This
call site is generalized here purely so `_with_current_test_data` has one consistent 3-arg call
convention everywhere, with no behavior change for user-query.)

- [ ] **Step 5: Add override composition to the else-branch (this is where tpe-transaction's
  override display actually gets wired in)**

At app.py:5280-5284, change:

```python
    else:
        resolvers = _TESTDATA_RESOLVERS_BY_SLUG.get(slug)
        if resolvers:
            cases = [_with_real_test_data_values(tc, resolvers) for tc in cases]
        return [{**tc, "staleness": _regression_case_staleness(tc)} for tc in cases]
```

to:

```python
    else:
        resolvers = _TESTDATA_RESOLVERS_BY_SLUG.get(slug)
        if resolvers:
            cases = [_with_real_test_data_values(tc, resolvers) for tc in cases]
        if slug in TC_OVERRIDE_FIELDS_BY_SLUG:
            # Resolvers run first, overrides second — overrides only ever touch keys that
            # slug's TC_OVERRIDE_FIELDS_BY_SLUG entry owns (e.g. tpe-transaction's TC-01
            # "user_id"), so running them after resolvers lets an override win for its own
            # key without clobbering resolver-only display keys like TC-01's "info_type" or
            # TC-02's informational "user_id" (see docstring note at _with_current_test_data
            # call sites above for why the reverse order would silently discard overrides).
            overrides = tdovsvc.list_overrides(slug)
            cases = [_with_current_test_data(slug, tc, overrides) for tc in cases]
        return [{**tc, "staleness": _regression_case_staleness(tc)} for tc in cases]
```

- [ ] **Step 6: Run test to verify it passes**

Run: `.venv/bin/python -m unittest apps.ce_workflow_agent.test_tpe_test_data_override_route -v`
Expected: PASS.

- [ ] **Step 7: Run the full suite**

Run: `.venv/bin/python -m unittest discover -s apps/ce_workflow_agent -p 'test_*.py'`
Expected: PASS — user-query's existing
`RegressionTabTestDataReflectsOverrideTest` tests (in `test_user_query_test_data_override_route.py`)
must still pass unchanged, and `freeze-balance`/`money-recovery`/`outapp-ticket` (none of which
are in `TC_OVERRIDE_FIELDS_BY_SLUG`) must show byte-identical behavior to before this task (the
new `if slug in TC_OVERRIDE_FIELDS_BY_SLUG:` branch is simply never entered for them).

- [ ] **Step 8: Commit**

```bash
git add apps/ce_workflow_agent/app.py apps/ce_workflow_agent/test_tpe_test_data_override_route.py
git commit -m "feat: wire persisted overrides into tpe-transaction's regression tab display"
```

---

### Task 4: Parametrize the save/reset routes by slug

**Files:**
- Modify: `apps/ce_workflow_agent/app.py:5910-5938` (the two hardcoded user-query routes)
- Modify: `apps/ce_workflow_agent/test_user_query_test_data_override_route.py` — update the 4
  `SaveResetOverrideRouteTest` tests to call the new generalized function names/signatures
- Test: `apps/ce_workflow_agent/test_tpe_test_data_override_route.py` (extend)

**Interfaces:**
- Consumes: `TC_OVERRIDE_FIELDS_BY_SLUG` (Task 1).
- Produces: FastAPI routes `POST /features/{slug}/test-data-override/save` and
  `POST /features/{slug}/test-data-override/reset`, backed by functions
  `test_data_override_save(slug, tc_id, field_key, value, user)` and
  `test_data_override_reset(slug, tc_id, field_key, user)` (replacing
  `user_query_test_data_override_save`/`user_query_test_data_override_reset`, which are deleted).

- [ ] **Step 1: Write the failing tests**

In `apps/ce_workflow_agent/test_user_query_test_data_override_route.py`, replace the
`SaveResetOverrideRouteTest` class body's 4 test methods (keep the class, keep
`test_datatest_tab_template_has_override_block_and_routes` as-is for now — Task 6 updates the
template-text assertions):

```python
class SaveResetOverrideRouteTest(unittest.IsolatedAsyncioTestCase):
    async def test_save_route_persists_and_returns_current_value(self):
        with patch.object(webapp.tdovsvc, "set_override") as set_override:
            response = await webapp.test_data_override_save(
                "user-query", tc_id="TC-02", field_key="search_value", value="099999999999", user="qe",
            )
        set_override.assert_called_once_with(
            "user-query", "TC-02", "search_value", "099999999999", "qe",
        )
        self.assertEqual(response["value"], "099999999999")

    async def test_save_route_rejects_field_not_in_schema(self):
        with self.assertRaises(webapp.HTTPException):
            await webapp.test_data_override_save(
                "user-query", tc_id="TC-02", field_key="not_a_real_field", value="x", user="qe",
            )

    async def test_save_route_propagates_service_error_as_400(self):
        with patch.object(
            webapp.tdovsvc, "set_override",
            side_effect=webapp.tdovsvc.TestDataOverrideError("Giá trị không được để trống"),
        ):
            with self.assertRaises(webapp.HTTPException) as ctx:
                await webapp.test_data_override_save(
                    "user-query", tc_id="TC-02", field_key="search_value", value="   ", user="qe",
                )
        self.assertEqual(ctx.exception.status_code, 400)

    async def test_reset_route_resets_and_returns_default(self):
        with patch.object(webapp.tdovsvc, "reset_to_default") as reset_to_default, \
             patch.object(webapp, "_require_test_user_id", return_value="250505000000976"):
            response = await webapp.test_data_override_reset(
                "user-query", tc_id="TC-02", field_key="search_value", user="qe",
            )
        reset_to_default.assert_called_once_with("user-query", "TC-02", "search_value")
        self.assertEqual(response["value"], "040300018544")
```

(These no longer need a fake `request` object — the old functions took `request: Request` as an
unused parameter; the generalized functions drop it, since nothing in either body ever read it.)

Append to `apps/ce_workflow_agent/test_tpe_test_data_override_route.py`:

```python
class TpeSaveResetOverrideRouteTest(unittest.IsolatedAsyncioTestCase):
    async def test_save_route_persists_for_tpe_slug(self):
        with patch.object(webapp.tdovsvc, "set_override") as set_override:
            response = await webapp.test_data_override_save(
                "tpe-transaction", tc_id="TC-02", field_key="search_value", value="099999999999", user="qe",
            )
        set_override.assert_called_once_with(
            "tpe-transaction", "TC-02", "search_value", "099999999999", "qe",
        )
        self.assertEqual(response["value"], "099999999999")

    async def test_save_route_rejects_field_not_in_tpe_schema(self):
        with self.assertRaises(webapp.HTTPException):
            await webapp.test_data_override_save(
                "tpe-transaction", tc_id="TC-02", field_key="not_a_real_field", value="x", user="qe",
            )

    async def test_save_route_rejects_unknown_slug(self):
        with self.assertRaises(webapp.HTTPException):
            await webapp.test_data_override_save(
                "no-such-slug", tc_id="TC-02", field_key="search_value", value="x", user="qe",
            )

    async def test_reset_route_resets_for_tpe_slug(self):
        with patch.object(webapp.tdovsvc, "reset_to_default") as reset_to_default:
            response = await webapp.test_data_override_reset(
                "tpe-transaction", tc_id="TC-02", field_key="search_value", user="qe",
            )
        reset_to_default.assert_called_once_with("tpe-transaction", "TC-02", "search_value")
        self.assertEqual(response["value"], "260730000001405")
```

- [ ] **Step 2: Run test to verify it fails**

Run:
```bash
.venv/bin/python -m unittest apps.ce_workflow_agent.test_user_query_test_data_override_route -v
.venv/bin/python -m unittest apps.ce_workflow_agent.test_tpe_test_data_override_route -v
```
Expected: FAIL — `AttributeError: module 'app' has no attribute 'test_data_override_save'`.

- [ ] **Step 3: Replace the two hardcoded routes with parametrized ones**

Replace app.py:5910-5938:

```python
@app.post("/features/user-query/test-data-override/save")
async def user_query_test_data_override_save(
    request: Request, tc_id: str = Form(...), field_key: str = Form(...),
    value: str = Form(...), user: str = Depends(require_login),
):
    fields = USER_QUERY_TC_OVERRIDE_FIELDS.get(tc_id, [])
    if field_key not in {f["key"] for f in fields}:
        raise HTTPException(status_code=400, detail=f"Field '{field_key}' không hợp lệ cho {tc_id}.")
    try:
        tdovsvc.set_override("user-query", tc_id, field_key, value, user)
    except tdovsvc.TestDataOverrideError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return {"value": tdovsvc.get_current_value("user-query", tc_id, field_key, value)}


@app.post("/features/user-query/test-data-override/reset")
async def user_query_test_data_override_reset(
    request: Request, tc_id: str = Form(...), field_key: str = Form(...),
    user: str = Depends(require_login),
):
    fields = USER_QUERY_TC_OVERRIDE_FIELDS.get(tc_id, [])
    field = next((f for f in fields if f["key"] == field_key), None)
    if field is None:
        raise HTTPException(status_code=400, detail=f"Field '{field_key}' không hợp lệ cho {tc_id}.")
    try:
        tdovsvc.reset_to_default("user-query", tc_id, field_key)
    except tdovsvc.TestDataOverrideError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return {"value": field["default"]()}
```

with:

```python
@app.post("/features/{slug}/test-data-override/save")
async def test_data_override_save(
    slug: str, tc_id: str = Form(...), field_key: str = Form(...),
    value: str = Form(...), user: str = Depends(require_login),
):
    fields = TC_OVERRIDE_FIELDS_BY_SLUG.get(slug, {}).get(tc_id, [])
    if field_key not in {f["key"] for f in fields}:
        raise HTTPException(status_code=400, detail=f"Field '{field_key}' không hợp lệ cho {tc_id}.")
    try:
        tdovsvc.set_override(slug, tc_id, field_key, value, user)
    except tdovsvc.TestDataOverrideError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return {"value": tdovsvc.get_current_value(slug, tc_id, field_key, value)}


@app.post("/features/{slug}/test-data-override/reset")
async def test_data_override_reset(
    slug: str, tc_id: str = Form(...), field_key: str = Form(...),
    user: str = Depends(require_login),
):
    fields = TC_OVERRIDE_FIELDS_BY_SLUG.get(slug, {}).get(tc_id, [])
    field = next((f for f in fields if f["key"] == field_key), None)
    if field is None:
        raise HTTPException(status_code=400, detail=f"Field '{field_key}' không hợp lệ cho {tc_id}.")
    try:
        tdovsvc.reset_to_default(slug, tc_id, field_key)
    except tdovsvc.TestDataOverrideError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return {"value": field["default"]()}
```

Note `fields.get(tc_id, [])` on an unknown `slug` naturally falls back to `{}.get(tc_id, [])` →
`[]`, so `field_key not in {f["key"] for f in fields}` → `field_key not in set()` → `True` →
raises 400 for any unknown slug too, without a separate explicit check.

- [ ] **Step 4: Run tests to verify they pass**

Run:
```bash
.venv/bin/python -m unittest apps.ce_workflow_agent.test_user_query_test_data_override_route -v
.venv/bin/python -m unittest apps.ce_workflow_agent.test_tpe_test_data_override_route -v
```
Expected: PASS.

- [ ] **Step 5: Run the full suite**

Run: `.venv/bin/python -m unittest discover -s apps/ce_workflow_agent -p 'test_*.py'`
Expected: PASS. (Task 6 still needs to update the template's hardcoded fetch URLs — until then,
the live JS in the browser still points at the now-deleted `/features/user-query/...` routes, so
don't treat "app still starts" as proof the UI works; that's verified manually after Task 6.)

- [ ] **Step 6: Commit**

```bash
git add apps/ce_workflow_agent/app.py apps/ce_workflow_agent/test_user_query_test_data_override_route.py apps/ce_workflow_agent/test_tpe_test_data_override_route.py
git commit -m "refactor: parametrize test-data-override save/reset routes by slug"
```

---

### Task 5: Wire `tpe_transaction_regression_run()` to use resolved override values

**Files:**
- Modify: `apps/ce_workflow_agent/app.py:6976-6992` (`tpe_transaction_regression_run`)
- Test: `apps/ce_workflow_agent/test_tpe_test_data_override_route.py` (extend)

**Interfaces:**
- Consumes: `_resolve_override_values("tpe-transaction", tc_id)` (Task 2).

- [ ] **Step 1: Write the failing test**

Append to `apps/ce_workflow_agent/test_tpe_test_data_override_route.py`:

```python
class TpeRegressionRunUsesOverrideTest(unittest.IsolatedAsyncioTestCase):
    async def test_tc02_run_uses_overridden_search_value(self):
        async def fake_search_transactions(user_id, info_type=None, search_value=None):
            self.assertEqual(search_value, "099999999999")
            return {"total_rows": 1, "headers": [], "first_row": []}

        def fake_get_current_value(_feature, tc_id, field_key, default):
            if tc_id == "TC-02" and field_key == "search_value":
                return "099999999999"
            return default

        with patch.object(webapp.btpesvc, "search_transactions", side_effect=fake_search_transactions), \
             patch.object(webapp.tdovsvc, "get_current_value", side_effect=fake_get_current_value):
            await webapp.tpe_transaction_regression_run("TC-02", user="qe")

    async def test_tc02_run_falls_back_to_default_when_no_override(self):
        async def fake_search_transactions(user_id, info_type=None, search_value=None):
            self.assertEqual(search_value, "260730000001405")
            return {"total_rows": 1, "headers": [], "first_row": []}

        with patch.object(webapp.btpesvc, "search_transactions", side_effect=fake_search_transactions), \
             patch.object(webapp.tdovsvc, "get_current_value", side_effect=lambda _f, _t, _k, default: default):
            await webapp.tpe_transaction_regression_run("TC-02", user="qe")

    async def test_tc01_run_uses_overridden_user_id(self):
        async def fake_search_transactions(user_id, info_type=None, search_value=None):
            self.assertEqual(user_id, "999999999999999")
            return {"total_rows": 1, "headers": [], "first_row": []}

        def fake_get_current_value(_feature, tc_id, field_key, default):
            if tc_id == "TC-01" and field_key == "user_id":
                return "999999999999999"
            return default

        with patch.object(webapp.btpesvc, "search_transactions", side_effect=fake_search_transactions), \
             patch.object(webapp.tdovsvc, "get_current_value", side_effect=fake_get_current_value):
            await webapp.tpe_transaction_regression_run("TC-01", user="qe")
```

- [ ] **Step 2: Run test to verify it fails**

Run: `.venv/bin/python -m unittest apps.ce_workflow_agent.test_tpe_test_data_override_route -v`
Expected: FAIL — the route currently reads straight from `TPE_TC_CONFIG[tc_id]["search_value"]`
(`"260730000001405"` for TC-02), never from an override, so
`test_tc02_run_uses_overridden_search_value`'s assertion inside `fake_search_transactions` fails.

- [ ] **Step 3: Wire the route to resolved override values**

Replace app.py:6976-6984:

```python
@app.post("/features/tpe-transaction/regression/{tc_id}/run")
async def tpe_transaction_regression_run(tc_id: str, user: str = Depends(require_login)):
    cfg = TPE_TC_CONFIG.get(tc_id)
    if cfg is None:
        raise HTTPException(status_code=404, detail=f"Không có cấu hình automation cho {tc_id}")
    test_user_id = _require_test_user_id()
    try:
        result = await btpesvc.search_transactions(test_user_id, info_type=cfg["info_type"],
                                                     search_value=cfg["search_value"])
```

with:

```python
@app.post("/features/tpe-transaction/regression/{tc_id}/run")
async def tpe_transaction_regression_run(tc_id: str, user: str = Depends(require_login)):
    cfg = TPE_TC_CONFIG.get(tc_id)
    if cfg is None:
        raise HTTPException(status_code=404, detail=f"Không có cấu hình automation cho {tc_id}")
    values = _resolve_override_values("tpe-transaction", tc_id)
    # TC-01's search_value falls back to user_id inside search_transactions() when None is
    # passed — cfg["search_value"] is None for TC-01 by design (see TPE_TC_CONFIG), so
    # values.get("search_value", cfg["search_value"]) naturally yields None there, unaffected
    # by the override (TC-01 has no "search_value" override field, only "user_id" — Task 1).
    test_user_id = values.get("user_id") or _require_test_user_id()
    search_value = values.get("search_value", cfg["search_value"])
    try:
        result = await btpesvc.search_transactions(test_user_id, info_type=cfg["info_type"],
                                                     search_value=search_value)
```

- [ ] **Step 4: Run test to verify it passes**

Run: `.venv/bin/python -m unittest apps.ce_workflow_agent.test_tpe_test_data_override_route -v`
Expected: PASS.

- [ ] **Step 5: Run the full suite**

Run: `.venv/bin/python -m unittest discover -s apps/ce_workflow_agent -p 'test_*.py'`
Expected: PASS — this route change only affects `tpe-transaction`.

- [ ] **Step 6: Commit**

```bash
git add apps/ce_workflow_agent/app.py apps/ce_workflow_agent/test_tpe_test_data_override_route.py
git commit -m "feat: honor persisted overrides when running tpe-transaction regression cases"
```

---

### Task 6: Generalize `feature_detail()`'s override-row-building block

**Files:**
- Modify: `apps/ce_workflow_agent/app.py:5322-5406` (`feature_detail`)
- Test: `apps/ce_workflow_agent/test_tpe_test_data_override_route.py` (extend)

**Interfaces:**
- Consumes: `TC_OVERRIDE_FIELDS_BY_SLUG` (Task 1).
- Produces: `_build_test_data_override_rows(slug: str) -> list[dict]` — a new extracted helper
  (was an inline block inside `feature_detail()` scoped to `slug == "user-query"`); called for
  any `slug in TC_OVERRIDE_FIELDS_BY_SLUG`. Also produces `tc_override_slugs` in the render
  context — Task 7 reads it in the template.

- [ ] **Step 1: Write the failing test**

Append to `apps/ce_workflow_agent/test_tpe_test_data_override_route.py`:

```python
class BuildTestDataOverrideRowsTest(unittest.TestCase):
    def test_tpe_rows_built_for_every_configured_tc(self):
        with patch.object(webapp.tdovsvc, "list_overrides", return_value={}), \
             patch.object(webapp.tdovsvc, "list_history", return_value=[]):
            rows = webapp._build_test_data_override_rows("tpe-transaction")
        tc_ids = {row["tc_id"] for row in rows}
        self.assertEqual(tc_ids, set(webapp.TPE_TC_OVERRIDE_FIELDS.keys()))

    def test_tpe_row_uses_regression_case_summary_as_label(self):
        with patch.object(webapp.tdovsvc, "list_overrides", return_value={}), \
             patch.object(webapp.tdovsvc, "list_history", return_value=[]):
            rows = webapp._build_test_data_override_rows("tpe-transaction")
        tc02_row = next(r for r in rows if r["tc_id"] == "TC-02" and r["field_key"] == "search_value")
        expected_summary = next(
            tc["summary"] for tc in webapp.REGRESSION_CASES["tpe-transaction"] if tc["id"] == "TC-02"
        )
        self.assertEqual(tc02_row["tc_label"], expected_summary)

    def test_tpe_row_reflects_override(self):
        with patch.object(
            webapp.tdovsvc, "list_overrides",
            return_value={("TC-02", "search_value"): "099999999999"},
        ), patch.object(webapp.tdovsvc, "list_history", return_value=[]):
            rows = webapp._build_test_data_override_rows("tpe-transaction")
        tc02_row = next(r for r in rows if r["tc_id"] == "TC-02" and r["field_key"] == "search_value")
        self.assertEqual(tc02_row["current_value"], "099999999999")
        self.assertTrue(tc02_row["is_overridden"])

    def test_slug_not_in_dispatch_returns_empty_list(self):
        self.assertEqual(webapp._build_test_data_override_rows("freeze-balance"), [])

    def test_user_query_rows_unchanged_after_extraction(self):
        with patch.object(webapp.tdovsvc, "list_overrides", return_value={}), \
             patch.object(webapp.tdovsvc, "list_history", return_value=[]):
            rows = webapp._build_test_data_override_rows("user-query")
        tc_ids = {row["tc_id"] for row in rows}
        self.assertEqual(tc_ids, set(webapp.USER_QUERY_TC_OVERRIDE_FIELDS.keys()))
```

- [ ] **Step 2: Run test to verify it fails**

Run: `.venv/bin/python -m unittest apps.ce_workflow_agent.test_tpe_test_data_override_route -v`
Expected: FAIL — `AttributeError: module 'app' has no attribute '_build_test_data_override_rows'`.

- [ ] **Step 3: Extract the helper and generalize it**

At app.py:5363-5391, replace:

```python
        test_data_override_rows = []
        if slug == "user-query":
            current_overrides = tdovsvc.list_overrides("user-query")
            # Nhãn cho dropdown "Testcase" ở tab Data Test — tái dùng summary đã có trong
            # REGRESSION_CASES thay vì viết lại, để không lệch với tên hiển thị ở tab Regression.
            tc_labels = {tc["id"]: tc["summary"] for tc in REGRESSION_CASES["user-query"]}
            for tc_id, fields in USER_QUERY_TC_OVERRIDE_FIELDS.items():
                for field in fields:
                    override_key = (tc_id, field["key"])
                    is_overridden = override_key in current_overrides
                    try:
                        # Wrapped in try/except (not skipped when overridden) so "default_value"
                        # always holds the REAL code-level default, never the override itself —
                        # needed now that the history dropdown below shows an explicit "(mặc
                        # định)" option sourced from this field.
                        default_value = field["default"]()
                    except HTTPException:
                        default_value = "(chưa cấu hình OUTAPP_TICKET_TEST_USER_ID)"
                    current_value = current_overrides.get(override_key, default_value)
                    history = [
                        value for value in tdovsvc.list_history("user-query", tc_id, field["key"])
                        if value != default_value
                    ]
                    test_data_override_rows.append({
                        "tc_id": tc_id, "tc_label": tc_labels.get(tc_id, tc_id),
                        "field_key": field["key"], "label": field["label"],
                        "current_value": current_value, "default_value": default_value,
                        "is_overridden": is_overridden, "history": history,
                    })
```

with:

```python
        test_data_override_rows = _build_test_data_override_rows(slug)
```

Then add the extracted, generalized helper function right before `feature_detail()`'s definition
(i.e. immediately above the `async def feature_detail(...)` line, app.py:5322):

```python
def _build_test_data_override_rows(slug: str) -> list:
    """Row data for the Update Data tab's override panel (Data Test tab) for `slug` — one row
    per overridable field of every TC in TC_OVERRIDE_FIELDS_BY_SLUG[slug]. Returns [] for a slug
    with no override schema (e.g. freeze-balance), same as today's behavior for every non-
    user-query slug before this feature existed."""
    fields_by_tc = TC_OVERRIDE_FIELDS_BY_SLUG.get(slug)
    if not fields_by_tc:
        return []
    current_overrides = tdovsvc.list_overrides(slug)
    # Nhãn cho dropdown "Testcase" ở tab Data Test — tái dùng summary đã có trong
    # REGRESSION_CASES thay vì viết lại, để không lệch với tên hiển thị ở tab Regression.
    tc_labels = {tc["id"]: tc["summary"] for tc in REGRESSION_CASES.get(slug, [])}
    rows = []
    for tc_id, fields in fields_by_tc.items():
        for field in fields:
            override_key = (tc_id, field["key"])
            is_overridden = override_key in current_overrides
            try:
                # Wrapped in try/except (not skipped when overridden) so "default_value" always
                # holds the REAL code-level default, never the override itself — needed since
                # the history dropdown shows an explicit "(mặc định)" option sourced from this
                # field.
                default_value = field["default"]()
            except HTTPException:
                default_value = "(chưa cấu hình OUTAPP_TICKET_TEST_USER_ID)"
            current_value = current_overrides.get(override_key, default_value)
            history = [
                value for value in tdovsvc.list_history(slug, tc_id, field["key"])
                if value != default_value
            ]
            rows.append({
                "tc_id": tc_id, "tc_label": tc_labels.get(tc_id, tc_id),
                "field_key": field["key"], "label": field["label"],
                "current_value": current_value, "default_value": default_value,
                "is_overridden": is_overridden, "history": history,
            })
    return rows
```

Also change the `if slug == "user-query":` guard wrapping this whole block (app.py:5364, the
line right after `test_data_override_rows = []` which is now just
`test_data_override_rows = _build_test_data_override_rows(slug)` unconditionally — the helper
itself already returns `[]` for a slug with no schema, so the outer `if` is no longer needed).
Remove the `if slug == "user-query":` line and dedent — `test_data_override_rows = _build_test_data_override_rows(slug)`
becomes a plain top-level statement in `feature_detail()`, not nested under a conditional.

- [ ] **Step 4: Add `tc_override_slugs` to both `render()` calls in `feature_detail()`**

At app.py:5392-5406 (the `return render(...)` inside the `if doc_path:` block), add
`tc_override_slugs=set(TC_OVERRIDE_FIELDS_BY_SLUG),` to the kwargs:

```python
        return render(request, "feature_detail.html", section="kb", slug=slug, feature=feature,
                      curated=True, knowledge_html=knowledge_html, test_html=test_html,
                      regression_html=regression_html, sources_html=sources_html,
                      regression_cases=grouped_regression_cases,
                      regression_groups=_distinct_regression_groups(grouped_regression_cases),
                      test_data_guide=test_data_guide,
                      test_data_factory=test_data_factory,
                      test_data_packs=test_data_packs,
                      test_data_override_rows=test_data_override_rows,
                      tc_override_slugs=set(TC_OVERRIDE_FIELDS_BY_SLUG),
                      grpc_created_user_id=(
                          request.session.get("user_query_grpc_user_id") if slug == "user-query" else None
                      ),
                      selected_test_data_pack=selected_test_data_pack,
                      initial_tab=initial_tab,
                      staleness=staleness)
```

The second `render(...)` call at app.py:5424-5429 (the non-`curated` fallback path, reached only
when `feature.get("doc_path")` is falsy) also needs `tc_override_slugs=set(TC_OVERRIDE_FIELDS_BY_SLUG),`
added, since the template reads that variable unconditionally (Task 7) and Jinja renders an
undefined variable as empty/falsy rather than erroring, but passing it explicitly keeps both
paths consistent and avoids relying on that Jinja leniency:

```python
    return render(request, "feature_detail.html", section="kb", slug=slug,
                  feature=feature, curated=False, sections=sections_html,
                  test_data_factory=test_data_factory,
                  test_data_packs=test_data_packs,
                  selected_test_data_pack=selected_test_data_pack,
                  tc_override_slugs=set(TC_OVERRIDE_FIELDS_BY_SLUG),
                  initial_tab=initial_tab)
```

- [ ] **Step 5: Run test to verify it passes**

Run: `.venv/bin/python -m unittest apps.ce_workflow_agent.test_tpe_test_data_override_route -v`
Expected: PASS.

- [ ] **Step 6: Run the full suite**

Run: `.venv/bin/python -m unittest discover -s apps/ce_workflow_agent -p 'test_*.py'`
Expected: PASS.

- [ ] **Step 7: Commit**

```bash
git add apps/ce_workflow_agent/app.py apps/ce_workflow_agent/test_tpe_test_data_override_route.py
git commit -m "refactor: extract and generalize _build_test_data_override_rows for feature_detail()"
```

---

### Task 7: Generalize `feature_detail.html`'s Jinja conditions and JS fetch URLs

**Files:**
- Modify: `apps/ce_workflow_agent/templates/feature_detail.html` (lines 48, 58, 127, 221, 723, 768)
- Modify: `apps/ce_workflow_agent/test_user_query_test_data_override_route.py` — update
  `test_datatest_tab_template_has_override_block_and_routes`

**Interfaces:**
- Consumes: `tc_override_slugs` (Task 6, passed into the Jinja render context), `SLUG` (pre-existing
  top-level JS `var` at feature_detail.html:412, already generalized in an earlier session).

- [ ] **Step 1: Update the failing template-text test**

In `apps/ce_workflow_agent/test_user_query_test_data_override_route.py`, replace:

```python
    def test_datatest_tab_template_has_override_block_and_routes(self):
        template_text = (APP_DIR / "templates" / "feature_detail.html").read_text(encoding="utf-8")
        self.assertIn("test-data-override", template_text)
        self.assertIn("/features/user-query/test-data-override/save", template_text)
        self.assertIn("/features/user-query/test-data-override/reset", template_text)
```

with:

```python
    def test_datatest_tab_template_has_override_block_and_generic_routes(self):
        template_text = (APP_DIR / "templates" / "feature_detail.html").read_text(encoding="utf-8")
        self.assertIn("test-data-override", template_text)
        self.assertIn("/features/' + SLUG + '/test-data-override/save", template_text)
        self.assertIn("/features/' + SLUG + '/test-data-override/reset", template_text)
        self.assertNotIn("/features/user-query/test-data-override/save", template_text)
        self.assertNotIn("/features/user-query/test-data-override/reset", template_text)

    def test_datatest_tab_template_gates_on_tc_override_slugs_not_hardcoded_slug(self):
        template_text = (APP_DIR / "templates" / "feature_detail.html").read_text(encoding="utf-8")
        self.assertIn("slug in tc_override_slugs", template_text)
```

- [ ] **Step 2: Run test to verify it fails**

Run: `.venv/bin/python -m unittest apps.ce_workflow_agent.test_user_query_test_data_override_route -v`
Expected: FAIL — the template still has the old hardcoded strings.

- [ ] **Step 3: Update the 3 Jinja `slug == 'user-query'` conditions gating the override panel**

At feature_detail.html:48:
```jinja
      {% if slug == 'user-query' %}
```
→
```jinja
      {% if slug in tc_override_slugs %}
```

At feature_detail.html:58:
```jinja
    {% if slug == 'user-query' %}
```
→
```jinja
    {% if slug in tc_override_slugs %}
```

At feature_detail.html:127:
```jinja
      {% if slug == 'user-query' %}
```
→
```jinja
      {% if slug in tc_override_slugs %}
```

- [ ] **Step 4: Update the Test Data Factory history condition**

At feature_detail.html:221:
```jinja
  {% if slug != 'user-query' and test_data_packs %}
```
→
```jinja
  {% if slug not in tc_override_slugs and test_data_packs %}
```

(This section shows "Lịch sử data pack" — the Test Data Factory's own history list. A slug using
the override mechanism has no data packs to show here, same reasoning that already excluded
user-query.)

- [ ] **Step 5: Update the 2 hardcoded JS fetch URLs**

At feature_detail.html:723:
```javascript
      const res = await fetch('/features/user-query/test-data-override/save', {
```
→
```javascript
      const res = await fetch('/features/' + SLUG + '/test-data-override/save', {
```

At feature_detail.html:768:
```javascript
      const res = await fetch('/features/user-query/test-data-override/reset', {
```
→
```javascript
      const res = await fetch('/features/' + SLUG + '/test-data-override/reset', {
```

(`SLUG` is the existing top-level `var SLUG = {{ slug | tojson }};` at feature_detail.html:412 —
already a `var`, not `const`/`let`, so no re-declaration risk across the app's document.write()-based
navigation, per the invariant already documented at that line from an earlier session.)

- [ ] **Step 6: Run test to verify it passes**

Run: `.venv/bin/python -m unittest apps.ce_workflow_agent.test_user_query_test_data_override_route -v`
Expected: PASS.

- [ ] **Step 7: Run the full suite**

Run: `.venv/bin/python -m unittest discover -s apps/ce_workflow_agent -p 'test_*.py'`
Expected: PASS.

- [ ] **Step 8: Run compileall and the whitespace check**

Run:
```bash
.venv/bin/python -m compileall -q apps/ce_workflow_agent packages/ce_clients
git diff --check
```
Expected: both clean (no output / exit 0).

- [ ] **Step 9: Manual verification against the running app**

Start the server:
```bash
lsof -i :8800 | grep LISTEN | awk '{print $2}' | xargs -r kill
.venv/bin/uvicorn app:app --host 0.0.0.0 --port 8800 --app-dir apps/ce_workflow_agent &
```

Log in and check both features' Update Data tabs render correctly and don't 404 on save/reset:

```bash
WEB_USER=$(grep -m1 "^WEB_USER=" .env | cut -d= -f2-)
WEB_PASSWORD=$(grep -m1 "^WEB_PASSWORD=" .env | cut -d= -f2-)
COOKIES=$(mktemp)
curl -s -c "$COOKIES" -X POST http://localhost:8800/login \
  --data-urlencode "username=$WEB_USER" --data-urlencode "password=$WEB_PASSWORD" -o /dev/null
curl -s -b "$COOKIES" "http://localhost:8800/features/tpe-transaction?tab=datatest" \
  | grep -c "test-data-override-row"
curl -s -b "$COOKIES" -X POST "http://localhost:8800/features/tpe-transaction/test-data-override/save" \
  --data-urlencode "tc_id=TC-02" --data-urlencode "field_key=search_value" \
  --data-urlencode "value=099999999999" | head -c 300
echo
curl -s -b "$COOKIES" "http://localhost:8800/features/tpe-transaction?tab=regression" \
  | grep -c "099999999999"
curl -s -b "$COOKIES" -X POST "http://localhost:8800/features/tpe-transaction/test-data-override/reset" \
  --data-urlencode "tc_id=TC-02" --data-urlencode "field_key=search_value" | head -c 300
echo
curl -s -b "$COOKIES" "http://localhost:8800/features/user-query?tab=datatest" \
  | grep -c "test-data-override-row"
rm -f "$COOKIES"
```

Expected: the first `grep -c` returns a count > 0 (override rows render for tpe-transaction), the
save call returns `{"value":"099999999999"}`, the regression-tab grep shows the overridden value
now appears on that page, the reset call returns the TC-02 default (`260730000001405`), and the
final `grep -c` for user-query still returns a count > 0 (user-query's own override panel still
renders — no regression). Then open `http://localhost:8800/features/tpe-transaction?tab=datatest`
in an actual browser, pick TC-02 from the "Testcase" dropdown, click "Sửa", change the value,
click "Lưu", confirm the badge "(đã đổi)" appears and the Regression tab reflects the new value —
this is real interactive JS (`showOverridePanel`/`editOverride`/`saveOverride`) that the curl
checks above don't exercise. Also click "▶ Run" on TC-02 and confirm the automation actually
searches using the overridden value (visible in the live Chromium window's search box), not the
old default — this is the one check that proves the Run-honoring behavior end-to-end, not just
the display layer. Stop the server afterward:
```bash
lsof -i :8800 | grep LISTEN | awk '{print $2}' | xargs -r kill
```

- [ ] **Step 10: Commit**

```bash
git add apps/ce_workflow_agent/templates/feature_detail.html apps/ce_workflow_agent/test_user_query_test_data_override_route.py
git commit -m "feat: generalize feature_detail.html's override panel to any tc_override_slugs member"
```

---

## Self-Review Notes

- **Spec coverage:** All 6 points of the approved spec are covered — config (Task 1), dispatch
  dict (Task 1), parametrized routes (Task 4), generalized helpers (Tasks 2/3/6), Run wiring
  (Task 5), template generalization (Task 7). The one correction versus the spec's sketch (the
  `else:` branch vs. an `elif` inside the grouped-path loop) is called out in Global Constraints
  and implemented correctly in Task 3.
- **Type consistency:** `_resolve_override_values(slug, tc_id)`, `_with_current_test_data(slug, tc, overrides)`,
  `test_data_override_save(slug, tc_id, field_key, value, user)`,
  `test_data_override_reset(slug, tc_id, field_key, user)`, and `_build_test_data_override_rows(slug)`
  all consistently take `slug` as their first parameter across every task that defines or calls
  them.
- **No placeholders:** every step has literal code, exact file/line anchors, and a runnable test
  command.
