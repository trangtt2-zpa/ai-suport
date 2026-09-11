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


class TpeOverrideConfigTest(unittest.TestCase):
    def test_tc01_has_only_user_id_field(self):
        fields = webapp.TPE_TC_OVERRIDE_FIELDS["TC-01"]
        self.assertEqual({f["key"] for f in fields}, {"user_id"})

    def test_search_tcs_have_only_search_value_field(self):
        # TC-06 is excluded here — it also has a "date" override field (see dedicated test below),
        # since its RefTransID only matches data on one specific transaction date.
        for tc_id in ["TC-02", "TC-03", "TC-04", "TC-05", "TC-09"]:
            fields = webapp.TPE_TC_OVERRIDE_FIELDS[tc_id]
            self.assertEqual(
                {f["key"] for f in fields}, {"search_value"}, f"unexpected fields for {tc_id}",
            )

    def test_tc06_has_search_value_and_date_fields(self):
        fields = webapp.TPE_TC_OVERRIDE_FIELDS["TC-06"]
        self.assertEqual({f["key"] for f in fields}, {"search_value", "date"})

    def test_tc06_date_default_matches_tpe_tc_config(self):
        fields = {f["key"]: f for f in webapp.TPE_TC_OVERRIDE_FIELDS["TC-06"]}
        self.assertEqual(fields["date"]["default"](), webapp.TPE_TC_CONFIG["TC-06"]["date_from"])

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
        # freeze-balance and money-recovery ARE now in the dispatch (added Task 1);
        # only outapp-ticket should remain absent
        self.assertNotIn("outapp-ticket", webapp.TC_OVERRIDE_FIELDS_BY_SLUG)
        self.assertIn("freeze-balance", webapp.TC_OVERRIDE_FIELDS_BY_SLUG)
        self.assertIn("money-recovery", webapp.TC_OVERRIDE_FIELDS_BY_SLUG)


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

    def test_tc06_has_date_field(self):
        cases = {tc["id"]: tc for tc in webapp.REGRESSION_CASES["tpe-transaction"]}
        keys = {e.get("key") for e in cases["TC-06"]["test_data"] if e.get("key")}
        self.assertIn("date", keys)


class TpeRegressionTabTestDataReflectsOverrideTest(unittest.TestCase):
    def test_tc06_test_data_shows_overridden_date(self):
        with patch.object(
            webapp.tdovsvc, "list_overrides",
            return_value={("TC-06", "date"): "2026-10-15"},
        ):
            cases = webapp._grouped_regression_cases("tpe-transaction")
        tc06 = next(tc for tc in cases if tc["id"] == "TC-06")
        date_entry = next(e for e in tc06["test_data"] if e.get("key") == "date")
        self.assertEqual(date_entry["value"], "2026-10-15")

    def test_tc06_test_data_shows_default_date_when_no_override(self):
        with patch.object(webapp.tdovsvc, "list_overrides", return_value={}):
            cases = webapp._grouped_regression_cases("tpe-transaction")
        tc06 = next(tc for tc in cases if tc["id"] == "TC-06")
        date_entry = next(e for e in tc06["test_data"] if e.get("key") == "date")
        self.assertEqual(date_entry["value"], "2026-09-07")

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


class TpeRegressionRunUsesOverrideTest(unittest.IsolatedAsyncioTestCase):
    async def test_tc02_run_uses_overridden_search_value(self):
        async def fake_search_transactions(user_id, info_type=None, search_value=None, date_from=None, date_to=None, verify_ref_detail=False):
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
        async def fake_search_transactions(user_id, info_type=None, search_value=None, date_from=None, date_to=None, verify_ref_detail=False):
            self.assertEqual(search_value, "260730000001405")
            return {"total_rows": 1, "headers": [], "first_row": []}

        with patch.object(webapp.btpesvc, "search_transactions", side_effect=fake_search_transactions), \
             patch.object(webapp.tdovsvc, "get_current_value", side_effect=lambda _f, _t, _k, default: default):
            await webapp.tpe_transaction_regression_run("TC-02", user="qe")

    async def test_tc01_run_uses_overridden_user_id(self):
        async def fake_search_transactions(user_id, info_type=None, search_value=None, date_from=None, date_to=None, verify_ref_detail=False):
            self.assertEqual(user_id, "999999999999999")
            return {"total_rows": 1, "headers": [], "first_row": []}

        def fake_get_current_value(_feature, tc_id, field_key, default):
            if tc_id == "TC-01" and field_key == "user_id":
                return "999999999999999"
            return default

        with patch.object(webapp.btpesvc, "search_transactions", side_effect=fake_search_transactions), \
             patch.object(webapp.tdovsvc, "get_current_value", side_effect=fake_get_current_value):
            await webapp.tpe_transaction_regression_run("TC-01", user="qe")

    async def test_tc06_run_passes_date_filter_matching_transaction_date(self):
        async def fake_search_transactions(user_id, info_type=None, search_value=None, date_from=None, date_to=None, verify_ref_detail=False):
            self.assertEqual(date_from, "2026-09-07")
            self.assertEqual(date_to, "2026-09-07")
            return {"total_rows": 1, "headers": [], "first_row": []}

        with patch.object(webapp.btpesvc, "search_transactions", side_effect=fake_search_transactions), \
             patch.object(webapp.tdovsvc, "get_current_value", side_effect=lambda _f, _t, _k, default: default):
            await webapp.tpe_transaction_regression_run("TC-06", user="qe")

    async def test_tc06_run_uses_overridden_date(self):
        async def fake_search_transactions(user_id, info_type=None, search_value=None, date_from=None, date_to=None, verify_ref_detail=False):
            self.assertEqual(date_from, "2026-10-15")
            self.assertEqual(date_to, "2026-10-15")
            return {"total_rows": 1, "headers": [], "first_row": []}

        def fake_get_current_value(_feature, tc_id, field_key, default):
            if tc_id == "TC-06" and field_key == "date":
                return "2026-10-15"
            return default

        with patch.object(webapp.btpesvc, "search_transactions", side_effect=fake_search_transactions), \
             patch.object(webapp.tdovsvc, "get_current_value", side_effect=fake_get_current_value):
            await webapp.tpe_transaction_regression_run("TC-06", user="qe")

    async def test_tc02_run_passes_no_date_filter(self):
        # Only TC-06 needs a date filter — confirm this wiring doesn't leak into other TCs.
        async def fake_search_transactions(user_id, info_type=None, search_value=None, date_from=None, date_to=None, verify_ref_detail=False):
            self.assertIsNone(date_from)
            self.assertIsNone(date_to)
            return {"total_rows": 1, "headers": [], "first_row": []}

        with patch.object(webapp.btpesvc, "search_transactions", side_effect=fake_search_transactions), \
             patch.object(webapp.tdovsvc, "get_current_value", side_effect=lambda _f, _t, _k, default: default):
            await webapp.tpe_transaction_regression_run("TC-02", user="qe")

    async def test_tc06_run_requests_ref_detail_verification(self):
        async def fake_search_transactions(user_id, info_type=None, search_value=None, date_from=None, date_to=None, verify_ref_detail=False):
            self.assertTrue(verify_ref_detail)
            return {"total_rows": 1, "headers": [], "first_row": [], "search_value": "260907000000662",
                    "detail_trans_id": "260907000000662"}

        with patch.object(webapp.btpesvc, "search_transactions", side_effect=fake_search_transactions), \
             patch.object(webapp.tdovsvc, "get_current_value", side_effect=lambda _f, _t, _k, default: default):
            result = await webapp.tpe_transaction_regression_run("TC-06", user="qe")
        self.assertEqual(result["steps"]["detail_verify"]["status"], "pass")

    async def test_tc02_run_does_not_request_ref_detail_verification(self):
        async def fake_search_transactions(user_id, info_type=None, search_value=None, date_from=None, date_to=None, verify_ref_detail=False):
            self.assertFalse(verify_ref_detail)
            return {"total_rows": 1, "headers": [], "first_row": []}

        with patch.object(webapp.btpesvc, "search_transactions", side_effect=fake_search_transactions), \
             patch.object(webapp.tdovsvc, "get_current_value", side_effect=lambda _f, _t, _k, default: default):
            await webapp.tpe_transaction_regression_run("TC-02", user="qe")


class TpeReftransidDetailStepsTest(unittest.TestCase):
    def test_matching_trans_id_passes(self):
        result = {"total_rows": 1, "headers": ["UserID", "Trạng thái"], "first_row": ["u1", "SUCCESS"],
                  "search_value": "260907000000662", "detail_trans_id": "260907000000662"}
        steps = webapp._tpe_reftransid_detail_steps(result)
        self.assertEqual(steps["detail_verify"]["status"], "pass")

    def test_mismatched_trans_id_fails(self):
        result = {"total_rows": 1, "headers": ["UserID", "Trạng thái"], "first_row": ["u1", "SUCCESS"],
                  "search_value": "260907000000662", "detail_trans_id": "999999999999999"}
        steps = webapp._tpe_reftransid_detail_steps(result)
        self.assertEqual(steps["detail_verify"]["status"], "fail")

    def test_missing_detail_trans_id_fails(self):
        result = {"total_rows": 1, "headers": ["UserID", "Trạng thái"], "first_row": ["u1", "SUCCESS"],
                  "search_value": "260907000000662", "detail_trans_id": None}
        steps = webapp._tpe_reftransid_detail_steps(result)
        self.assertEqual(steps["detail_verify"]["status"], "fail")

    def test_includes_search_and_verify_row_steps(self):
        result = {"total_rows": 1, "headers": ["UserID", "Trạng thái"], "first_row": ["u1", "SUCCESS"],
                  "search_value": "260907000000662", "detail_trans_id": "260907000000662"}
        steps = webapp._tpe_reftransid_detail_steps(result)
        self.assertEqual(set(steps.keys()), {"search", "verify_row", "detail_verify"})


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
        # outapp-ticket is still not in the dispatch (only user-query, tpe-transaction,
        # freeze-balance, money-recovery are registered)
        self.assertEqual(webapp._build_test_data_override_rows("outapp-ticket"), [])

    def test_user_query_rows_unchanged_after_extraction(self):
        with patch.object(webapp.tdovsvc, "list_overrides", return_value={}), \
             patch.object(webapp.tdovsvc, "list_history", return_value=[]):
            rows = webapp._build_test_data_override_rows("user-query")
        tc_ids = {row["tc_id"] for row in rows}
        self.assertEqual(tc_ids, set(webapp.USER_QUERY_TC_OVERRIDE_FIELDS.keys()))


if __name__ == "__main__":
    unittest.main()
