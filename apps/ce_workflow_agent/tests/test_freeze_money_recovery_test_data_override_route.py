import os
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

APP_DIR = Path(__file__).resolve().parent.parent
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
        self.assertEqual({f["key"] for f in fields}, {"user_id", "type_index", "department", "amount", "money_source"})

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
        self.assertEqual(fields["money_source"]["default"](), webapp.brsvc.DEFAULT_MONEY_SOURCE)
        tc02_fields = {f["key"]: f for f in webapp.MONEY_RECOVERY_TC_OVERRIDE_FIELDS["TC-02"]}
        self.assertEqual(tc02_fields["trans_id"]["default"](), webapp.MONEY_RECOVERY_TC_CONFIG["TC-02"]["trans_id"])

    def test_only_tc01_tc02_have_schema_entries(self):
        self.assertEqual(set(webapp.MONEY_RECOVERY_TC_OVERRIDE_FIELDS.keys()), {"TC-01", "TC-02"})

    def test_money_source_label_warns_about_mmf(self):
        # Task 3's safety fix: an operator picking money_source="MMF" without also switching
        # type_index to the compatible value (0) would hang/timeout with no warning — the label
        # itself must keep carrying that warning so it doesn't silently regress.
        fields = {f["key"]: f for f in webapp.MONEY_RECOVERY_TC_OVERRIDE_FIELDS["TC-01"]}
        self.assertIn("MMF", fields["money_source"]["label"])


class MoneyRecoveryRegressionCasesHaveMmfWarningRowTest(unittest.TestCase):
    def test_tc01_test_data_has_keyless_mmf_type_index_warning_row(self):
        # Task 3 also added a keyless row to TC-01's static test_data — keyless so
        # _with_current_test_data()'s key-based override lookup can never overwrite it. Confirm
        # the row exists, is genuinely keyless, and actually mentions both MMF and the
        # type_index/index-0 requirement (not just any MMF-related row).
        cases = {tc["id"]: tc for tc in webapp.REGRESSION_CASES["money-recovery"]}
        tc01 = cases["TC-01"]
        matches = [
            e for e in tc01["test_data"]
            if "MMF" in e.get("value", "")
            and ("type_index" in e.get("value", "") or "index 0" in e.get("value", ""))
        ]
        self.assertTrue(
            matches,
            "Expected a test_data row whose value mentions both MMF and the type_index/index 0 requirement",
        )
        for entry in matches:
            self.assertNotIn("key", entry, f"Row must stay keyless to survive overrides: {entry}")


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

    def setUp(self):
        self._handlers = patch.dict(webapp.rfsvc.HANDLERS, {}, clear=True)
        self._handlers.start()
        self._mr_handlers = patch.dict(webapp.rrsvc.HANDLERS, {}, clear=True)
        self._mr_handlers.start()
        self.addCleanup(self._mr_handlers.stop)

    def tearDown(self):
        self._handlers.stop()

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


class MoneyRecoveryRegressionRunUsesOverrideTest(unittest.IsolatedAsyncioTestCase):
    async def test_tc01_run_uses_overridden_amount_department_type_index(self):
        async def fake_create_request(user_id, amount=None, department=None, request_type_index=None,
                                       description=None, trans_id=None, money_source=None, issue_by=None):
            self.assertEqual(user_id, "250505000000976")
            self.assertEqual(amount, "9999")
            self.assertEqual(department, "QC")
            self.assertEqual(request_type_index, 5)
            self.assertIsNone(trans_id)
            self.assertEqual(money_source, "MMF")
            return {"response": {"id": "9999"}}

        def fake_get_current_value(_feature, tc_id, field_key, default):
            overrides = {("TC-01", "amount"): "9999", ("TC-01", "department"): "QC", ("TC-01", "type_index"): 5,
                         ("TC-01", "money_source"): "MMF"}
            return overrides.get((tc_id, field_key), default)

        with patch.object(webapp.brsvc, "create_request", side_effect=fake_create_request), \
             patch.object(webapp.tdovsvc, "get_current_value", side_effect=fake_get_current_value):
            await webapp.money_recovery_regression_run("TC-01", user="qe")

    async def test_tc01_run_falls_back_to_defaults_when_no_override(self):
        async def fake_create_request(user_id, amount=None, department=None, request_type_index=None,
                                       description=None, trans_id=None, money_source=None, issue_by=None):
            self.assertEqual(amount, webapp.brsvc.DEFAULT_AMOUNT)
            self.assertEqual(department, webapp.brsvc.DEFAULT_DEPARTMENT)
            self.assertEqual(request_type_index, webapp.brsvc.DEFAULT_REQUEST_TYPE_INDEX)
            self.assertEqual(money_source, webapp.brsvc.DEFAULT_MONEY_SOURCE)
            return {"response": {"id": "1000"}}

        with patch.object(webapp.brsvc, "create_request", side_effect=fake_create_request), \
             patch.object(webapp.tdovsvc, "get_current_value", side_effect=lambda _f, _t, _k, default: default):
            await webapp.money_recovery_regression_run("TC-01", user="qe")

    async def test_tc16_run_uses_its_own_fixed_request_type_index_and_populates_steps(self):
        # TC-16..25 reuse the exact same route branch as TC-01 (login/autofill/create steps) but
        # each has its own fixed request_type_index in MONEY_RECOVERY_TC_CONFIG, not overridable.
        async def fake_create_request(user_id, amount=None, department=None, request_type_index=None,
                                       description=None, trans_id=None, money_source=None, issue_by=None):
            self.assertEqual(request_type_index, webapp.MONEY_RECOVERY_TC_CONFIG["TC-16"]["request_type_index"])
            # request_type must match TC-16's expected_recall_type (1) for the "create" step to
            # report "pass" — see test_tc16_run_fails_when_response_request_type_mismatches_expected_recall_type
            # for the mismatch case this pass/fail computation now guards against.
            return {"response": {"id": "20001", "request_type": 1, "current_status": "WAITING_FOR_OP_APPROVEMENT",
                                  "current_step": 4, "current_approve_by": "CREATOR"}}

        with patch.object(webapp.brsvc, "create_request", side_effect=fake_create_request), \
             patch.object(webapp.tdovsvc, "get_current_value", side_effect=lambda _f, _t, _k, default: default):
            result = await webapp.money_recovery_regression_run("TC-16", user="qe")

        self.assertIn("login", result["steps"])
        self.assertIn("autofill", result["steps"])
        self.assertEqual(result["steps"]["create"]["status"], "pass")

    async def test_tc16_run_fails_when_response_request_type_mismatches_expected_recall_type(self):
        # Final-review finding #1: the "create" step's pass/fail must also check RecallType
        # (response["request_type"]) against MONEY_RECOVERY_TC_CONFIG's "expected_recall_type",
        # not just whether a ticket id came back — otherwise if CS Tool ever reorders the "Loại
        # yêu cầu" dropdown, TC-16..25 would still all report "pass" (a ticket still gets
        # created) even though the wrong RecallType was actually submitted, defeating the entire
        # point of these 10 cases.
        async def fake_create_request(user_id, amount=None, department=None, request_type_index=None,
                                       description=None, trans_id=None, money_source=None, issue_by=None):
            expected = webapp.MONEY_RECOVERY_TC_CONFIG["TC-16"]["expected_recall_type"]
            return {"response": {"id": "20002", "request_type": expected + 1,
                                  "current_status": "WAITING_FOR_OP_APPROVEMENT", "current_step": 4,
                                  "current_approve_by": "CREATOR"}}

        with patch.object(webapp.brsvc, "create_request", side_effect=fake_create_request), \
             patch.object(webapp.tdovsvc, "get_current_value", side_effect=lambda _f, _t, _k, default: default):
            result = await webapp.money_recovery_regression_run("TC-16", user="qe")

        self.assertEqual(result["steps"]["create"]["status"], "fail")

    def test_tc16_through_tc25_request_type_index_matches_live_verified_mapping(self):
        # Locks in the mapping discovered live 2026-09-16 (request_type_index = RecallType - 1,
        # confirmed via real ticket responses 10047-10054) — a tautological test that reads the
        # same config value it compares against would not catch a future edit that silently
        # breaks this mapping, so these are hard-coded literals, not derived from the config
        # itself.
        expected = {
            "TC-16": 0, "TC-17": 1, "TC-18": 2, "TC-19": 3, "TC-20": 4,
            "TC-21": 5, "TC-22": 6, "TC-23": 7, "TC-24": 8, "TC-25": 9,
        }
        for tc_id, expected_index in expected.items():
            with self.subTest(tc_id=tc_id):
                self.assertEqual(webapp.MONEY_RECOVERY_TC_CONFIG[tc_id]["request_type_index"], expected_index)
                self.assertEqual(webapp.MONEY_RECOVERY_TC_CONFIG[tc_id]["expected_recall_type"], expected_index + 1)

    async def test_tc21_run_passes_issue_by_to_create_request(self):
        # TC-21 (RecallType 6) is the only TC needing "issue_by" — verify sống 2026-09-16
        # (ticket 10069) confirmed "Phòng ban / Merchant / Bank gây lỗi" is required only for
        # this Loại yêu cầu; create_request() only fills it when a caller passes issue_by, so a
        # future edit that drops MONEY_RECOVERY_TC_CONFIG["TC-21"]["issue_by"] would silently
        # regress TC-21 back to the client-side-blocked timeout this fix resolved.
        async def fake_create_request(user_id, amount=None, department=None, request_type_index=None,
                                       description=None, trans_id=None, money_source=None, issue_by=None):
            self.assertEqual(issue_by, "CS")
            return {"response": {"id": "10069", "request_type": 6}}

        with patch.object(webapp.brsvc, "create_request", side_effect=fake_create_request), \
             patch.object(webapp.tdovsvc, "get_current_value", side_effect=lambda _f, _t, _k, default: default):
            result = await webapp.money_recovery_regression_run("TC-21", user="qe")

        self.assertEqual(result["steps"]["create"]["status"], "pass")

    async def test_route_handles_every_configured_money_recovery_tc_except_tc02(self):
        # The route's step-population branch must track MONEY_RECOVERY_TC_CONFIG's keys — a
        # future TC-26 added to the config without also being handled by the route would
        # silently fall through to an un-populated "steps" dict (the exact bug this plan's own
        # design doc flagged and fixed for TC-16..25). Written as a functional check (actually
        # calling the route for every configured tc_id) rather than `inspect.getsource` string
        # matching: after the fix for finding #6 (the branch condition is now the structural
        # `tc_id != "TC-02"` rather than a hard-coded enumeration of ids), individual tc_id
        # literals no longer appear in the route's source at all, so a string-presence assertion
        # would no longer test anything meaningful — exercising the route for real is the robust
        # way to catch this drift.
        async def fake_create_request(user_id, amount=None, department=None, request_type_index=None,
                                       description=None, trans_id=None, money_source=None, issue_by=None):
            return {"response": {"id": "30000", "request_type": (request_type_index or 0) + 1,
                                  "current_status": "WAITING_FOR_OP_APPROVEMENT", "current_step": 4,
                                  "current_approve_by": "CREATOR"}}

        configured_tcs = set(webapp.MONEY_RECOVERY_TC_CONFIG.keys()) - {"TC-02"}
        with patch.object(webapp.brsvc, "create_request", side_effect=fake_create_request), \
             patch.object(webapp.tdovsvc, "get_current_value", side_effect=lambda _f, _t, _k, default: default):
            for tc_id in configured_tcs:
                with self.subTest(tc_id=tc_id):
                    result = await webapp.money_recovery_regression_run(tc_id, user="qe")
                    self.assertIn("login", result["steps"],
                                  f"{tc_id} is in MONEY_RECOVERY_TC_CONFIG but the route left "
                                  "'steps' unpopulated for it")
                    self.assertIn("autofill", result["steps"])
                    self.assertIn("create", result["steps"])

    async def test_tc02_run_uses_overridden_trans_id(self):
        async def fake_create_request(user_id, amount=None, department=None, request_type_index=None,
                                       description=None, trans_id=None, money_source=None, issue_by=None):
            self.assertEqual(trans_id, "555444333")
            return {"response": {"id": "9973"}, "trans_id_field_disabled": True}

        def fake_get_current_value(_feature, tc_id, field_key, default):
            if tc_id == "TC-02" and field_key == "trans_id":
                return "555444333"
            return default

        with patch.object(webapp.brsvc, "create_request", side_effect=fake_create_request), \
             patch.object(webapp.tdovsvc, "get_current_value", side_effect=fake_get_current_value):
            await webapp.money_recovery_regression_run("TC-02", user="qe")

    async def test_tc02_run_uses_generic_default_type_index_not_fixed_8(self):
        # Đính chính 2026-09-15 (PRD "[CXM][Recall] Phase 2", pageId 316882385 + live-verify
        # sống): TransID is now ENABLED for every Loại yêu cầu, not just RecallType 9 "Người dùng
        # chuyển nhầm" (dropdown index 8) as previously believed (2026-09-10 finding, now stale).
        # MONEY_RECOVERY_TC_CONFIG["TC-02"] no longer pins request_type_index — TC-02 falls back
        # to brsvc.DEFAULT_REQUEST_TYPE_INDEX (3, "Xử lý giao dịch lỗi do nội bộ"), the very index
        # that produced a (correctly observed, wrongly explained) disabled field in the
        # 2026-07-31 run — proving the field now works outside the old special case too.
        async def fake_create_request(user_id, amount=None, department=None, request_type_index=None,
                                       description=None, trans_id=None, money_source=None, issue_by=None):
            self.assertEqual(request_type_index, webapp.brsvc.DEFAULT_REQUEST_TYPE_INDEX)
            return {"response": {"id": "9973"}}

        with patch.object(webapp.brsvc, "create_request", side_effect=fake_create_request), \
             patch.object(webapp.tdovsvc, "get_current_value", side_effect=lambda _f, _t, _k, default: default):
            await webapp.money_recovery_regression_run("TC-02", user="qe")

    async def test_tc01_run_still_uses_generic_default_type_index(self):
        # TC-01's request_type_index is genuinely overridable/defaultable — confirm TC-02's own
        # MONEY_RECOVERY_TC_CONFIG entry (now also falling back to the generic default, since
        # 2026-09-15) didn't leak into or otherwise disturb TC-01's fallback.
        async def fake_create_request(user_id, amount=None, department=None, request_type_index=None,
                                       description=None, trans_id=None, money_source=None, issue_by=None):
            self.assertEqual(request_type_index, webapp.brsvc.DEFAULT_REQUEST_TYPE_INDEX)
            return {"response": {"id": "9972"}}

        with patch.object(webapp.brsvc, "create_request", side_effect=fake_create_request), \
             patch.object(webapp.tdovsvc, "get_current_value", side_effect=lambda _f, _t, _k, default: default):
            await webapp.money_recovery_regression_run("TC-01", user="qe")

    async def test_tc03_bulk_branch_calls_create_bulk_with_no_rows_arg(self):
        # Đính chính 2026-09-15 (theo yêu cầu người vận hành): create_bulk() không còn nhận `rows`
        # (bỏ hẳn bước tải template + tự điền qua openpyxl) — chỉ upload thẳng 1 file test cố
        # định. `fake_create_bulk` không nhận arg nào nên tự nhiên báo lỗi (TypeError) nếu route
        # lại truyền rows vào như cách cũ.
        async def fake_create_bulk():
            return {"bulk_id": "b1", "upload_file_path": "/tmp/filetest.xlsx", "upload_response": {"ok": True}}

        with patch.object(webapp.brsvc, "create_bulk", side_effect=fake_create_bulk):
            result = await webapp.money_recovery_regression_run("TC-03", user="qe")

        self.assertEqual(result["bulk_id"], "b1")
        self.assertEqual(result["steps"]["select_file"]["status"], "pass")
        self.assertEqual(result["steps"]["select_file"]["actual"], "File dùng để upload: /tmp/filetest.xlsx")


if __name__ == "__main__":
    unittest.main()
