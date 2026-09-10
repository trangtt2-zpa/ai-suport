# Extend Test-Data Override to freeze-balance/money-recovery Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Give `freeze-balance` TC-01/TC-02 and `money-recovery` TC-01/TC-02 the same persisted,
Run-honoring test-data override mechanism `tpe-transaction` already has, by adding 2 config
dicts and wiring 2 Run routes — the shared machinery (`_resolve_override_values`,
`_with_current_test_data`, `_build_test_data_override_rows`, the save/reset routes,
`feature_detail.html`) needs zero changes, since it was already generalized by `slug`.

**Architecture:** Add `FREEZE_BALANCE_TC_OVERRIDE_FIELDS` and `MONEY_RECOVERY_TC_OVERRIDE_FIELDS`
(same shape as the existing `TPE_TC_OVERRIDE_FIELDS`), register both in `TC_OVERRIDE_FIELDS_BY_SLUG`,
add a missing `"key": "trans_id"` to money-recovery TC-02's `test_data` entry, then edit the
TC-01/TC-02 fallback branch of `freeze_balance_regression_run()` and
`money_recovery_regression_run()` to read resolved override values via `_resolve_override_values(slug, tc_id)`
and thread them into `bfsvc.create_ticket(...)` / `brsvc.create_request(...)` kwargs.

**Tech Stack:** FastAPI, `unittest`, SQLite (via `service_test_data_override.py`, untouched).

## Global Constraints

- Scope is **only** `freeze-balance` TC-01/TC-02 and `money-recovery` TC-01/TC-02. Do not touch
  `freeze-balance` TC-03/04/05 (bulk/unfreeze/filter branches) or `money-recovery` TC-03/04
  (bulk/filter branches) — those stay on hardcoded `test_user_id`/service-default values exactly
  as today.
- Do not touch `outapp-ticket`, `user-query`, or `tpe-transaction` — this plan changes nothing
  about their behavior.
- Do not modify `service_test_data_override.py`, `_resolve_override_values`,
  `_with_current_test_data`, `_build_test_data_override_rows`, the `/features/{slug}/test-data-override/save|reset`
  routes, or `templates/feature_detail.html` — all of these are already fully generalized by
  `slug` from the `tpe-transaction` pilot and require no changes to support 2 more slugs. If any
  task in this plan finds itself wanting to touch one of these, stop and treat that as a sign
  something in this plan's understanding is wrong — flag it rather than editing them.
- `freeze-balance` TC-01's override fields are `user_id`, `amount`, `days`, `option_index`.
  `freeze-balance` TC-02's override fields are `user_id`, `amount_tc02` — a SEPARATE key from
  TC-01's `amount`, since TC-01 and TC-02 test opposite scenarios (valid amount vs.
  over-limit amount) and must never share one key.
- `money-recovery` TC-01's override fields are `user_id`, `type_index`, `department`, `amount`.
  `money-recovery` TC-02's override field is `trans_id` only.
- `attachment_path` (money-recovery) has no kwarg on `brsvc.create_request` to thread it through
  — it stays resolver-only (read-only live display), never becomes an override field. Same
  reasoning already applied to `outapp-ticket`'s `image_path`, which is out of scope entirely
  this round.
- Both Run routes (`freeze_balance_regression_run`, `money_recovery_regression_run`) compute
  `test_user_id = _require_test_user_id()` **once, at the top of the function**, shared by every
  branch (bulk/unfreeze-or-filter/TC-01-TC-02 fallback). The TC-01/TC-02 fallback branch this
  plan edits must shadow that with its own local `test_user_id = values.get("user_id") or _require_test_user_id()`
  — do not edit the top-of-function line, since the bulk/unfreeze/filter branches must keep
  using the unmodified `_require_test_user_id()` call exactly as today.
- Every existing test in the full suite must keep passing — this is additive wiring, not a
  rewrite of any other feature's behavior.
- Spec reference: `docs/superpowers/specs/2026-09-10-freeze-money-recovery-test-data-override-design.md`.

---

## File Structure

- `apps/ce_workflow_agent/app.py` — 2 new config dicts, 1 dispatch-dict extension, 1
  `test_data` key addition, 2 Run-route edits.
- `apps/ce_workflow_agent/test_freeze_money_recovery_test_data_override_route.py` — new test
  file, mirroring the structure of `test_tpe_test_data_override_route.py`, covering both slugs.

---

### Task 1: Add the 2 override-field configs and register them

**Files:**
- Modify: `apps/ce_workflow_agent/app.py:1751-1754` (`TC_OVERRIDE_FIELDS_BY_SLUG`) and the
  region right before it (insert the 2 new config dicts there, mirroring where
  `TPE_TC_OVERRIDE_FIELDS` sits relative to `TPE_TC_CONFIG`)
- Modify: `apps/ce_workflow_agent/app.py` — money-recovery `REGRESSION_CASES` TC-02's `test_data`
  entry for `"TransID"` (app.py:3311)
- Test: `apps/ce_workflow_agent/test_freeze_money_recovery_test_data_override_route.py` (new file)

**Interfaces:**
- Produces: `FREEZE_BALANCE_TC_OVERRIDE_FIELDS`, `MONEY_RECOVERY_TC_OVERRIDE_FIELDS` — same shape
  as `TPE_TC_OVERRIDE_FIELDS` (`{tc_id: [{"key", "label", "default"}]}`). Tasks 2 and 3 wire the
  Run routes to read these via the already-generic `_resolve_override_values(slug, tc_id)`.
- `TC_OVERRIDE_FIELDS_BY_SLUG` gains 2 new entries: `"freeze-balance"`, `"money-recovery"`.

- [ ] **Step 1: Write the failing tests**

Create `apps/ce_workflow_agent/test_freeze_money_recovery_test_data_override_route.py`:

```python
import os
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

APP_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(APP_DIR))
os.environ.setdefault("WEB_PASSWORD", "test-password")
os.environ.setdefault("OUTAPP_TICKET_TEST_USER_ID", "250505000000976")
os.environ.setdefault("WEB_SECRET_KEY", "test-secret-key")

import app as webapp  # noqa: E402


class FreezeBalanceOverrideConfigTest(unittest.TestCase):
    def test_tc01_has_expected_fields(self):
        fields = webapp.FREEZE_BALANCE_TC_OVERRIDE_FIELDS["TC-01"]
        self.assertEqual({f["key"] for f in fields}, {"user_id", "amount", "days", "option_index"})

    def test_tc02_has_only_user_id_and_amount_tc02(self):
        fields = webapp.FREEZE_BALANCE_TC_OVERRIDE_FIELDS["TC-02"]
        self.assertEqual({f["key"] for f in fields}, {"user_id", "amount_tc02"})

    def test_tc02_amount_key_does_not_collide_with_tc01(self):
        tc01_keys = {f["key"] for f in webapp.FREEZE_BALANCE_TC_OVERRIDE_FIELDS["TC-01"]}
        tc02_keys = {f["key"] for f in webapp.FREEZE_BALANCE_TC_OVERRIDE_FIELDS["TC-02"]}
        self.assertNotIn("amount", tc02_keys)
        self.assertNotIn("amount_tc02", tc01_keys)

    def test_defaults_match_live_bfsvc_constants(self):
        fields = {f["key"]: f for f in webapp.FREEZE_BALANCE_TC_OVERRIDE_FIELDS["TC-01"]}
        self.assertEqual(fields["amount"]["default"](), webapp.bfsvc.DEFAULT_AMOUNT)
        self.assertEqual(fields["days"]["default"](), webapp.bfsvc.DEFAULT_FREEZE_DAYS)
        self.assertEqual(fields["option_index"]["default"](), webapp.bfsvc.DEFAULT_OPTION_INDEX)
        tc02_fields = {f["key"]: f for f in webapp.FREEZE_BALANCE_TC_OVERRIDE_FIELDS["TC-02"]}
        self.assertEqual(tc02_fields["amount_tc02"]["default"](), webapp.FREEZE_TC_CONFIG["TC-02"]["amount"])

    def test_only_tc01_tc02_have_schema_entries(self):
        self.assertEqual(set(webapp.FREEZE_BALANCE_TC_OVERRIDE_FIELDS.keys()), {"TC-01", "TC-02"})


class MoneyRecoveryOverrideConfigTest(unittest.TestCase):
    def test_tc01_has_expected_fields(self):
        fields = webapp.MONEY_RECOVERY_TC_OVERRIDE_FIELDS["TC-01"]
        self.assertEqual({f["key"] for f in fields}, {"user_id", "type_index", "department", "amount"})

    def test_tc02_has_only_trans_id(self):
        fields = webapp.MONEY_RECOVERY_TC_OVERRIDE_FIELDS["TC-02"]
        self.assertEqual({f["key"] for f in fields}, {"trans_id"})

    def test_no_attachment_path_field_anywhere(self):
        for tc_id, fields in webapp.MONEY_RECOVERY_TC_OVERRIDE_FIELDS.items():
            keys = {f["key"] for f in fields}
            self.assertNotIn("attachment_path", keys, f"{tc_id} must not expose attachment_path as overridable")

    def test_defaults_match_live_brsvc_constants(self):
        fields = {f["key"]: f for f in webapp.MONEY_RECOVERY_TC_OVERRIDE_FIELDS["TC-01"]}
        self.assertEqual(fields["type_index"]["default"](), webapp.brsvc.DEFAULT_REQUEST_TYPE_INDEX)
        self.assertEqual(fields["department"]["default"](), webapp.brsvc.DEFAULT_DEPARTMENT)
        self.assertEqual(fields["amount"]["default"](), webapp.brsvc.DEFAULT_AMOUNT)
        tc02_fields = {f["key"]: f for f in webapp.MONEY_RECOVERY_TC_OVERRIDE_FIELDS["TC-02"]}
        self.assertEqual(tc02_fields["trans_id"]["default"](), webapp.MONEY_RECOVERY_TC_CONFIG["TC-02"]["trans_id"])

    def test_only_tc01_tc02_have_schema_entries(self):
        self.assertEqual(set(webapp.MONEY_RECOVERY_TC_OVERRIDE_FIELDS.keys()), {"TC-01", "TC-02"})


class OverrideFieldsBySlugDispatchTest(unittest.TestCase):
    def test_dispatch_dict_has_both_new_slugs(self):
        self.assertIs(webapp.TC_OVERRIDE_FIELDS_BY_SLUG["freeze-balance"], webapp.FREEZE_BALANCE_TC_OVERRIDE_FIELDS)
        self.assertIs(webapp.TC_OVERRIDE_FIELDS_BY_SLUG["money-recovery"], webapp.MONEY_RECOVERY_TC_OVERRIDE_FIELDS)

    def test_outapp_ticket_still_not_present(self):
        self.assertNotIn("outapp-ticket", webapp.TC_OVERRIDE_FIELDS_BY_SLUG)


class MoneyRecoveryRegressionCasesHaveTransIdKeyTest(unittest.TestCase):
    def test_tc02_test_data_carries_trans_id_key(self):
        cases = {tc["id"]: tc for tc in webapp.REGRESSION_CASES["money-recovery"]}
        keys = {e.get("key") for e in cases["TC-02"]["test_data"] if e.get("key")}
        self.assertIn("trans_id", keys)


class DisplayResolutionTest(unittest.TestCase):
    """Confirms the already-generic resolver-then-override composition in
    _grouped_regression_cases() (built for tpe-transaction) works correctly for these 2 new
    slugs with no further code changes — verifies both the override-wins-for-its-own-key case
    and the resolver-still-live-for-non-override-keys case (money-recovery's attachment_path)."""

    def test_freeze_balance_tc01_amount_override_reflected(self):
        with patch.object(
            webapp.tdovsvc, "list_overrides",
            return_value={("TC-01", "amount"): "5000"},
        ):
            cases = webapp._grouped_regression_cases("freeze-balance")
        tc01 = next(tc for tc in cases if tc["id"] == "TC-01")
        amount_entry = next(e for e in tc01["test_data"] if e.get("key") == "amount")
        self.assertEqual(amount_entry["value"], "5000")

    def test_freeze_balance_tc02_amount_tc02_override_does_not_leak_into_tc01(self):
        with patch.object(
            webapp.tdovsvc, "list_overrides",
            return_value={("TC-02", "amount_tc02"): "777777777777"},
        ):
            cases = webapp._grouped_regression_cases("freeze-balance")
        tc01 = next(tc for tc in cases if tc["id"] == "TC-01")
        tc02 = next(tc for tc in cases if tc["id"] == "TC-02")
        tc01_amount = next(e for e in tc01["test_data"] if e.get("key") == "amount")
        tc02_amount = next(e for e in tc02["test_data"] if e.get("key") == "amount_tc02")
        self.assertEqual(tc01_amount["value"], webapp.bfsvc.DEFAULT_AMOUNT)
        self.assertEqual(tc02_amount["value"], "777777777777")

    def test_money_recovery_tc01_attachment_path_stays_resolver_live_not_override(self):
        with patch.object(webapp.tdovsvc, "list_overrides", return_value={}):
            cases = webapp._grouped_regression_cases("money-recovery")
        tc01 = next(tc for tc in cases if tc["id"] == "TC-01")
        attachment_entry = next(e for e in tc01["test_data"] if e.get("key") == "attachment_path")
        self.assertEqual(attachment_entry["value"], str(webapp.brsvc.ATTACHMENT_PATH))

    def test_money_recovery_tc02_trans_id_override_reflected(self):
        with patch.object(
            webapp.tdovsvc, "list_overrides",
            return_value={("TC-02", "trans_id"): "999888777"},
        ):
            cases = webapp._grouped_regression_cases("money-recovery")
        tc02 = next(tc for tc in cases if tc["id"] == "TC-02")
        trans_id_entry = next(e for e in tc02["test_data"] if e.get("key") == "trans_id")
        self.assertEqual(trans_id_entry["value"], "999888777")

    def test_freeze_balance_tc03_unaffected_no_override_schema(self):
        with patch.object(webapp.tdovsvc, "list_overrides", return_value={}) as list_overrides:
            webapp._grouped_regression_cases("freeze-balance")
        # TC-03/04/05 have no override schema entries, so list_overrides is still called once
        # for the whole slug (not per-TC) — this just confirms the call happened without error
        # and no TC-03-specific override lookup path was invented.
        list_overrides.assert_called_once_with("freeze-balance")


if __name__ == "__main__":
    unittest.main()
```

- [ ] **Step 2: Run test to verify it fails**

Run: `.venv/bin/python -m unittest apps.ce_workflow_agent.test_freeze_money_recovery_test_data_override_route -v`
(from the repo root: `/Users/lap15188/Documents/ai-suport`)
Expected: FAIL — `AttributeError: module 'app' has no attribute 'FREEZE_BALANCE_TC_OVERRIDE_FIELDS'`
(and similar for `MONEY_RECOVERY_TC_OVERRIDE_FIELDS`), and the `trans_id` key assertion fails
since `REGRESSION_CASES["money-recovery"]["TC-02"]`'s TransID entry doesn't have that key yet.

- [ ] **Step 3: Add the 2 config dicts to app.py**

Insert immediately before `TC_OVERRIDE_FIELDS_BY_SLUG` (app.py:1751), i.e. right after
`TPE_TC_OVERRIDE_FIELDS`'s closing `}` from the earlier plan:

```python

# Field schema for freeze-balance's TC-01/TC-02 (single-create cases only — TC-03/04/05 are
# bulk/unfreeze/filter branches with no per-TC config dict, out of scope for override, see
# docs/superpowers/specs/2026-09-10-freeze-money-recovery-test-data-override-design.md).
FREEZE_BALANCE_TC_OVERRIDE_FIELDS = {
    "TC-01": [
        {"key": "user_id", "label": "UserId", "default": lambda: _require_test_user_id()},
        {"key": "amount", "label": "Số tiền đóng băng", "default": lambda: bfsvc.DEFAULT_AMOUNT},
        {"key": "days", "label": "Đóng băng trong (ngày)", "default": lambda: bfsvc.DEFAULT_FREEZE_DAYS},
        {"key": "option_index", "label": "Loại yêu cầu / Nguồn tiếp nhận / Lý do",
         "default": lambda: bfsvc.DEFAULT_OPTION_INDEX},
    ],
    # "amount_tc02" is a SEPARATE key from TC-01's "amount" — TC-01 tests a valid amount, TC-02
    # tests a deliberately over-limit amount; sharing one key would let editing one TC's value
    # silently change the other TC's scenario.
    "TC-02": [
        {"key": "user_id", "label": "UserId", "default": lambda: _require_test_user_id()},
        {"key": "amount_tc02", "label": "Số tiền đóng băng (vượt hạn mức)",
         "default": lambda: FREEZE_TC_CONFIG["TC-02"]["amount"]},
    ],
}

# Field schema for money-recovery's TC-01/TC-02 (single-create cases only — TC-03/04 are
# bulk/filter branches, out of scope). "attachment_path" is deliberately NOT overridable here —
# brsvc.create_request() has no kwarg to thread a custom file path through, it stays resolver-
# only (read-only live display via _MONEY_RECOVERY_TESTDATA_RESOLVERS).
MONEY_RECOVERY_TC_OVERRIDE_FIELDS = {
    "TC-01": [
        {"key": "user_id", "label": "UserId cần thu hồi", "default": lambda: _require_test_user_id()},
        {"key": "type_index", "label": "Loại yêu cầu", "default": lambda: brsvc.DEFAULT_REQUEST_TYPE_INDEX},
        {"key": "department", "label": "Bộ phận tạo yêu cầu", "default": lambda: brsvc.DEFAULT_DEPARTMENT},
        {"key": "amount", "label": "Số tiền thu hồi", "default": lambda: brsvc.DEFAULT_AMOUNT},
    ],
    "TC-02": [
        {"key": "trans_id", "label": "TransID",
         "default": lambda: MONEY_RECOVERY_TC_CONFIG["TC-02"]["trans_id"]},
    ],
}
```

Then update `TC_OVERRIDE_FIELDS_BY_SLUG` (app.py:1751-1754):

```python
TC_OVERRIDE_FIELDS_BY_SLUG = {
    "user-query": USER_QUERY_TC_OVERRIDE_FIELDS,
    "tpe-transaction": TPE_TC_OVERRIDE_FIELDS,
}
```

becomes:

```python
TC_OVERRIDE_FIELDS_BY_SLUG = {
    "user-query": USER_QUERY_TC_OVERRIDE_FIELDS,
    "tpe-transaction": TPE_TC_OVERRIDE_FIELDS,
    "freeze-balance": FREEZE_BALANCE_TC_OVERRIDE_FIELDS,
    "money-recovery": MONEY_RECOVERY_TC_OVERRIDE_FIELDS,
}
```

- [ ] **Step 4: Add `"key": "trans_id"` to money-recovery TC-02's TransID test_data entry**

At app.py:3311, change:

```python
                {"label": "TransID", "value": "123456789 (giá trị bất kỳ — chỉ để kiểm tra UI, không cần giao dịch thật)"},
```

to:

```python
                {"label": "TransID", "value": "123456789 (giá trị bất kỳ — chỉ để kiểm tra UI, không cần giao dịch thật)", "key": "trans_id"},
```

Only the trailing `, "key": "trans_id"` is added — the `"label"`/`"value"` text stays byte-identical.

- [ ] **Step 5: Run test to verify it passes**

Run: `.venv/bin/python -m unittest apps.ce_workflow_agent.test_freeze_money_recovery_test_data_override_route -v`
Expected: PASS.

- [ ] **Step 6: Run the full existing suite to confirm no regressions**

Run: `.venv/bin/python -m unittest discover -s apps/ce_workflow_agent -p 'test_*.py'`
Expected: PASS (should be around 253 tests — 250 existing + the new file's tests).

- [ ] **Step 7: Commit**

```bash
git add apps/ce_workflow_agent/app.py apps/ce_workflow_agent/test_freeze_money_recovery_test_data_override_route.py
git commit -m "feat: add override-field configs for freeze-balance/money-recovery TC-01/TC-02"
```

---

### Task 2: Wire `freeze_balance_regression_run()`'s TC-01/TC-02 branch to use overrides

**Files:**
- Modify: `apps/ce_workflow_agent/app.py:6389-6395` (the `FREEZE_TC_CONFIG` fallback branch of
  `freeze_balance_regression_run`)
- Test: `apps/ce_workflow_agent/test_freeze_money_recovery_test_data_override_route.py` (extend)

**Interfaces:**
- Consumes: `_resolve_override_values("freeze-balance", tc_id)` (pre-existing, generic since the
  original TPE plan).

- [ ] **Step 1: Write the failing tests**

Append to `apps/ce_workflow_agent/test_freeze_money_recovery_test_data_override_route.py`:

```python
class FreezeBalanceRegressionRunUsesOverrideTest(unittest.IsolatedAsyncioTestCase):
    async def test_tc01_run_uses_overridden_amount_days_option_index(self):
        async def fake_create_ticket(user_id, amount=None, freeze_days=None, option_index=None, description=None):
            self.assertEqual(user_id, "250505000000976")
            self.assertEqual(amount, "5000")
            self.assertEqual(freeze_days, "60")
            self.assertEqual(option_index, 2)
            return {"response": {}, "zas_id": "z1", "blockade_type": "Chỉ phong toả số dư ví"}

        def fake_get_current_value(_feature, tc_id, field_key, default):
            overrides = {("TC-01", "amount"): "5000", ("TC-01", "days"): "60", ("TC-01", "option_index"): 2}
            return overrides.get((tc_id, field_key), default)

        with patch.object(webapp.bfsvc, "create_ticket", side_effect=fake_create_ticket), \
             patch.object(webapp.tdovsvc, "get_current_value", side_effect=fake_get_current_value):
            await webapp.freeze_balance_regression_run("TC-01", user="qe")

    async def test_tc01_run_falls_back_to_defaults_when_no_override(self):
        async def fake_create_ticket(user_id, amount=None, freeze_days=None, option_index=None, description=None):
            self.assertEqual(amount, webapp.bfsvc.DEFAULT_AMOUNT)
            self.assertEqual(freeze_days, webapp.bfsvc.DEFAULT_FREEZE_DAYS)
            self.assertEqual(option_index, webapp.bfsvc.DEFAULT_OPTION_INDEX)
            return {"response": {}, "zas_id": "z1", "blockade_type": "Chỉ phong toả số dư ví"}

        with patch.object(webapp.bfsvc, "create_ticket", side_effect=fake_create_ticket), \
             patch.object(webapp.tdovsvc, "get_current_value", side_effect=lambda _f, _t, _k, default: default):
            await webapp.freeze_balance_regression_run("TC-01", user="qe")

    async def test_tc02_run_uses_overridden_amount_tc02_not_tc01_amount(self):
        async def fake_create_ticket(user_id, amount=None, freeze_days=None, option_index=None, description=None):
            self.assertEqual(amount, "888888888888")
            return {"response": {}, "blockade_type": "Phong toả âm"}

        def fake_get_current_value(_feature, tc_id, field_key, default):
            if tc_id == "TC-02" and field_key == "amount_tc02":
                return "888888888888"
            return default

        with patch.object(webapp.bfsvc, "create_ticket", side_effect=fake_create_ticket), \
             patch.object(webapp.tdovsvc, "get_current_value", side_effect=fake_get_current_value):
            await webapp.freeze_balance_regression_run("TC-02", user="qe")

    async def test_tc03_bulk_branch_unaffected_by_override_wiring(self):
        # TC-03 is FREEZE_UNFREEZE_TC_CONFIG's key, out of this plan's scope — confirm it still
        # calls bfsvc.create_ticket with the plain hardcoded cfg["amount"], no _resolve_override_values.
        async def fake_create_ticket(user_id, amount=None):
            self.assertEqual(amount, webapp.FREEZE_UNFREEZE_TC_CONFIG["TC-03"]["amount"])
            return {"response": {"blockade_dto": {"request_id": "r1"}}}

        async def fake_unfreeze_and_approve(request_id):
            return {"unfreeze_response": {"return_code": 1}, "approve_response": {"return_code": 1}}

        with patch.object(webapp.bfsvc, "create_ticket", side_effect=fake_create_ticket), \
             patch.object(webapp.bfsvc, "unfreeze_and_approve", side_effect=fake_unfreeze_and_approve):
            await webapp.freeze_balance_regression_run("TC-03", user="qe")
```

- [ ] **Step 2: Run test to verify it fails**

Run: `.venv/bin/python -m unittest apps.ce_workflow_agent.test_freeze_money_recovery_test_data_override_route -v`
Expected: FAIL — the route currently calls `bfsvc.create_ticket(test_user_id, amount=cfg["amount"])`
with no `freeze_days`/`option_index` kwargs at all and no override lookup, so
`test_tc01_run_uses_overridden_amount_days_option_index`'s assertions on `freeze_days`/
`option_index` fail (received `None`, the fake's default), and `test_tc02_run_uses_overridden_amount_tc02_not_tc01_amount`
fails since the route never reads `values.get("amount_tc02")`.

- [ ] **Step 3: Wire the fallback branch to use resolved override values**

Replace app.py:6389-6395:

```python
    cfg = FREEZE_TC_CONFIG.get(tc_id)
    if cfg is None:
        raise HTTPException(status_code=404, detail=f"Không có cấu hình automation cho {tc_id}")
    try:
        result = await bfsvc.create_ticket(test_user_id, amount=cfg["amount"])
    except bfsvc.BrowserFreezeError as e:
        raise HTTPException(status_code=400, detail=str(e))
```

with:

```python
    cfg = FREEZE_TC_CONFIG.get(tc_id)
    if cfg is None:
        raise HTTPException(status_code=404, detail=f"Không có cấu hình automation cho {tc_id}")
    values = _resolve_override_values("freeze-balance", tc_id)
    test_user_id = values.get("user_id") or _require_test_user_id()
    amount = values.get("amount") or values.get("amount_tc02") or cfg["amount"]
    try:
        result = await bfsvc.create_ticket(
            test_user_id, amount=amount,
            freeze_days=values.get("days", bfsvc.DEFAULT_FREEZE_DAYS),
            option_index=values.get("option_index", bfsvc.DEFAULT_OPTION_INDEX),
        )
    except bfsvc.BrowserFreezeError as e:
        raise HTTPException(status_code=400, detail=str(e))
```

This shadows `test_user_id` locally inside this branch only — the top-of-function
`test_user_id = _require_test_user_id()` (app.py:6295) is untouched, so the bulk/unfreeze/filter
branches above this one in the function keep their exact current behavior. `values.get("amount")`
is `None` for TC-02 (it has no `"amount"` override field, only `"amount_tc02"`) and
`values.get("amount_tc02")` is `None` for TC-01 (opposite), so exactly one of the two `or`
operands is ever non-`None` for a real TC — falling through to `cfg["amount"]` only if somehow
neither override nor default resolved (never happens in practice, since
`_resolve_override_values` always returns a real value or the field's own default, but keeping
the `cfg["amount"]` fallback costs nothing and guards against a future config gap).

- [ ] **Step 4: Run test to verify it passes**

Run: `.venv/bin/python -m unittest apps.ce_workflow_agent.test_freeze_money_recovery_test_data_override_route -v`
Expected: PASS.

- [ ] **Step 5: Run the full suite**

Run: `.venv/bin/python -m unittest discover -s apps/ce_workflow_agent -p 'test_*.py'`
Expected: PASS.

- [ ] **Step 6: Commit**

```bash
git add apps/ce_workflow_agent/app.py apps/ce_workflow_agent/test_freeze_money_recovery_test_data_override_route.py
git commit -m "feat: honor persisted overrides when running freeze-balance TC-01/TC-02"
```

---

### Task 3: Wire `money_recovery_regression_run()`'s TC-01/TC-02 branch to use overrides

**Files:**
- Modify: `apps/ce_workflow_agent/app.py:6495-6501` (the `MONEY_RECOVERY_TC_CONFIG` fallback
  branch of `money_recovery_regression_run`)
- Test: `apps/ce_workflow_agent/test_freeze_money_recovery_test_data_override_route.py` (extend)

**Interfaces:**
- Consumes: `_resolve_override_values("money-recovery", tc_id)`.

- [ ] **Step 1: Write the failing tests**

Append to `apps/ce_workflow_agent/test_freeze_money_recovery_test_data_override_route.py`:

```python
class MoneyRecoveryRegressionRunUsesOverrideTest(unittest.IsolatedAsyncioTestCase):
    async def test_tc01_run_uses_overridden_amount_department_type_index(self):
        async def fake_create_request(user_id, amount=None, department=None, request_type_index=None,
                                       description=None, trans_id=None):
            self.assertEqual(user_id, "250505000000976")
            self.assertEqual(amount, "9999")
            self.assertEqual(department, "QC")
            self.assertEqual(request_type_index, 5)
            self.assertIsNone(trans_id)
            return {"response": {"id": "9999"}}

        def fake_get_current_value(_feature, tc_id, field_key, default):
            overrides = {("TC-01", "amount"): "9999", ("TC-01", "department"): "QC", ("TC-01", "type_index"): 5}
            return overrides.get((tc_id, field_key), default)

        with patch.object(webapp.brsvc, "create_request", side_effect=fake_create_request), \
             patch.object(webapp.tdovsvc, "get_current_value", side_effect=fake_get_current_value):
            await webapp.money_recovery_regression_run("TC-01", user="qe")

    async def test_tc01_run_falls_back_to_defaults_when_no_override(self):
        async def fake_create_request(user_id, amount=None, department=None, request_type_index=None,
                                       description=None, trans_id=None):
            self.assertEqual(amount, webapp.brsvc.DEFAULT_AMOUNT)
            self.assertEqual(department, webapp.brsvc.DEFAULT_DEPARTMENT)
            self.assertEqual(request_type_index, webapp.brsvc.DEFAULT_REQUEST_TYPE_INDEX)
            return {"response": {"id": "1000"}}

        with patch.object(webapp.brsvc, "create_request", side_effect=fake_create_request), \
             patch.object(webapp.tdovsvc, "get_current_value", side_effect=lambda _f, _t, _k, default: default):
            await webapp.money_recovery_regression_run("TC-01", user="qe")

    async def test_tc02_run_uses_overridden_trans_id(self):
        async def fake_create_request(user_id, amount=None, department=None, request_type_index=None,
                                       description=None, trans_id=None):
            self.assertEqual(trans_id, "555444333")
            return {"response": {"id": "9973"}, "trans_id_field_disabled": True}

        def fake_get_current_value(_feature, tc_id, field_key, default):
            if tc_id == "TC-02" and field_key == "trans_id":
                return "555444333"
            return default

        with patch.object(webapp.brsvc, "create_request", side_effect=fake_create_request), \
             patch.object(webapp.tdovsvc, "get_current_value", side_effect=fake_get_current_value):
            await webapp.money_recovery_regression_run("TC-02", user="qe")

    async def test_tc03_bulk_branch_unaffected_by_override_wiring(self):
        async def fake_create_bulk(rows):
            self.assertEqual(rows[0]["Số tiền thu hồi"], webapp.brsvc.DEFAULT_AMOUNT)
            return {"bulk_id": "b1", "template_columns": ["x"], "upload_response": {}}

        with patch.object(webapp.brsvc, "create_bulk", side_effect=fake_create_bulk):
            await webapp.money_recovery_regression_run("TC-03", user="qe")
```

- [ ] **Step 2: Run test to verify it fails**

Run: `.venv/bin/python -m unittest apps.ce_workflow_agent.test_freeze_money_recovery_test_data_override_route -v`
Expected: FAIL — the route currently calls
`brsvc.create_request(test_user_id, trans_id=cfg["trans_id"], description=cfg["description"])`
with no `amount`/`department`/`request_type_index` kwargs and no override lookup for `trans_id`
on TC-02, so the new assertions fail.

- [ ] **Step 3: Wire the fallback branch to use resolved override values**

Replace app.py:6495-6501:

```python
    cfg = MONEY_RECOVERY_TC_CONFIG.get(tc_id)
    if cfg is None:
        raise HTTPException(status_code=404, detail=f"Không có cấu hình automation cho {tc_id}")
    try:
        result = await brsvc.create_request(test_user_id, trans_id=cfg["trans_id"], description=cfg["description"])
    except brsvc.BrowserRecoveryError as e:
        raise HTTPException(status_code=400, detail=str(e))
```

with:

```python
    cfg = MONEY_RECOVERY_TC_CONFIG.get(tc_id)
    if cfg is None:
        raise HTTPException(status_code=404, detail=f"Không có cấu hình automation cho {tc_id}")
    values = _resolve_override_values("money-recovery", tc_id)
    test_user_id = values.get("user_id") or _require_test_user_id()
    try:
        result = await brsvc.create_request(
            test_user_id,
            trans_id=values.get("trans_id", cfg["trans_id"]),
            description=cfg["description"],
            amount=values.get("amount", brsvc.DEFAULT_AMOUNT),
            department=values.get("department", brsvc.DEFAULT_DEPARTMENT),
            request_type_index=values.get("type_index", brsvc.DEFAULT_REQUEST_TYPE_INDEX),
        )
    except brsvc.BrowserRecoveryError as e:
        raise HTTPException(status_code=400, detail=str(e))
```

Same shadowing note as Task 2: this only redefines `test_user_id` locally inside this branch —
the top-of-function `test_user_id = _require_test_user_id()` (app.py:6437) stays untouched, so
the bulk/filter branches above keep their current behavior. `values.get("trans_id", cfg["trans_id"])`
falls back to `cfg["trans_id"]` for TC-01 (no `trans_id` override field defined for TC-01, so
`values` never has that key there) and to the override for TC-02. `values.get("amount", ...)`/
`values.get("department", ...)`/`values.get("type_index", ...)` are all `None`-safe the same way
for TC-02 (no such fields defined there), falling back to `brsvc`'s own module defaults —
identical to what TC-02 already silently used before this change (this just makes it explicit
and overridable, per the same TC-01 pattern).

- [ ] **Step 4: Run test to verify it passes**

Run: `.venv/bin/python -m unittest apps.ce_workflow_agent.test_freeze_money_recovery_test_data_override_route -v`
Expected: PASS.

- [ ] **Step 5: Run the full suite**

Run: `.venv/bin/python -m unittest discover -s apps/ce_workflow_agent -p 'test_*.py'`
Expected: PASS.

- [ ] **Step 6: Run compileall and the whitespace check**

Run:
```bash
.venv/bin/python -m compileall -q apps/ce_workflow_agent packages/ce_clients
git diff --check
```
Expected: both clean.

- [ ] **Step 7: Manual verification against the running app**

Start the server:
```bash
lsof -i :8800 | grep LISTEN | awk '{print $2}' | xargs -r kill
.venv/bin/uvicorn app:app --host 0.0.0.0 --port 8800 --app-dir apps/ce_workflow_agent &
```

```bash
WEB_USER=$(grep -m1 "^WEB_USER=" .env | cut -d= -f2-)
WEB_PASSWORD=$(grep -m1 "^WEB_PASSWORD=" .env | cut -d= -f2-)
COOKIES=$(mktemp)
curl -s -c "$COOKIES" -X POST http://localhost:8800/login \
  --data-urlencode "username=$WEB_USER" --data-urlencode "password=$WEB_PASSWORD" -o /dev/null
curl -s -b "$COOKIES" "http://localhost:8800/features/freeze-balance?tab=datatest" \
  | grep -c "test-data-override-row"
curl -s -b "$COOKIES" "http://localhost:8800/features/money-recovery?tab=datatest" \
  | grep -c "test-data-override-row"
curl -s -b "$COOKIES" -X POST "http://localhost:8800/features/money-recovery/test-data-override/save" \
  --data-urlencode "tc_id=TC-02" --data-urlencode "field_key=trans_id" \
  --data-urlencode "value=555444333" | head -c 300
echo
curl -s -b "$COOKIES" "http://localhost:8800/features/money-recovery?tab=regression" \
  | grep -c "555444333"
curl -s -b "$COOKIES" -X POST "http://localhost:8800/features/money-recovery/test-data-override/reset" \
  --data-urlencode "tc_id=TC-02" --data-urlencode "field_key=trans_id" | head -c 300
echo
rm -f "$COOKIES"
lsof -i :8800 | grep LISTEN | awk '{print $2}' | xargs -r kill
```

Expected: both `grep -c "test-data-override-row"` counts are > 0 (both slugs' Update Data tabs
render an override panel), save returns `{"value":"555444333"}`, the regression-tab grep shows
the new value took effect, reset returns `{"value":"123456789"}`. Do NOT click "▶ Run" against
the live CS Tool as part of this automated step — per this repo's convention, that final
interactive-browser check is left for a human operator to do afterward in the visible Chromium
window.

- [ ] **Step 8: Commit**

```bash
git add apps/ce_workflow_agent/app.py apps/ce_workflow_agent/test_freeze_money_recovery_test_data_override_route.py
git commit -m "feat: honor persisted overrides when running money-recovery TC-01/TC-02"
```

---

## Self-Review Notes

- **Spec coverage:** every element of the spec's "Kiến trúc" section maps to a task — configs +
  dispatch-dict registration + TC-02 key addition (Task 1), freeze-balance Run wiring (Task 2),
  money-recovery Run wiring (Task 3). The spec's explicit "ngoài phạm vi" list (bulk/filter TCs,
  outapp-ticket, shared machinery) is mirrored in this plan's Global Constraints and covered by
  the "unaffected" regression tests in Tasks 2 and 3.
- **Type consistency:** `FREEZE_BALANCE_TC_OVERRIDE_FIELDS`/`MONEY_RECOVERY_TC_OVERRIDE_FIELDS`
  are read consistently by name across Tasks 1-3; the field keys (`amount`/`amount_tc02`/`days`/
  `option_index` for freeze-balance, `type_index`/`department`/`amount`/`trans_id` for
  money-recovery) match between the config definitions (Task 1) and the Run-route `.get(...)`
  calls (Tasks 2/3).
- **No placeholders:** every step has literal code, exact file/line anchors, and a runnable test
  command.
