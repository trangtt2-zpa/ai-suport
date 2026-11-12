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
import web_shared  # noqa: E402
from routers import features as feature_routes  # noqa: E402


# Route Run giờ ghi lịch sử chạy (_recorded_run) — trỏ sang DB tạm để test không ghi vào
# .data/regression_runs.sqlite3 thật.
import tempfile as _tempfile  # noqa: E402
from services import service_regression_runs as _runsvc  # noqa: E402
_RUNS_TMP = _tempfile.TemporaryDirectory()
_RUNS_PATCH = patch.object(_runsvc, "DB_PATH", Path(_RUNS_TMP.name) / "runs.sqlite3")


def setUpModule():
    _RUNS_PATCH.start()


def tearDownModule():
    _RUNS_PATCH.stop()
    _RUNS_TMP.cleanup()


class ResolveOverrideValuesTest(unittest.TestCase):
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

    def test_slug_isolation_tpe_tc02_not_confused_with_user_query_tc02(self):
        with patch.object(webapp.tdovsvc, "get_current_value", side_effect=lambda _f, _t, _k, default: default):
            uq_values = webapp._resolve_override_values("user-query", "TC-02")
            tpe_values = webapp._resolve_override_values("tpe-transaction", "TC-02")
        self.assertEqual(set(uq_values.keys()), {"user_id", "search_value"})
        self.assertEqual(set(tpe_values.keys()), {"search_value"})

    def test_unknown_slug_returns_empty_dict(self):
        self.assertEqual(webapp._resolve_override_values("no-such-slug", "TC-02"), {})

    def test_all_14_scoped_tcs_have_a_schema_entry(self):
        for tc_id in ["TC-01", "TC-02", "TC-03", "TC-04", "TC-05", "TC-06", "TC-07", "TC-08",
                      "TC-09", "TC-10", "TC-11", "TC-12", "TC-13", "TC-20"]:
            self.assertIn(tc_id, webapp.USER_QUERY_TC_OVERRIDE_FIELDS, f"missing schema for {tc_id}")

    def test_excluded_tcs_have_no_schema_entry(self):
        for tc_id in ["TC-14", "TC-15", "TC-16", "TC-17", "TC-18", "TC-19"]:
            self.assertNotIn(tc_id, webapp.USER_QUERY_TC_OVERRIDE_FIELDS)


class RegressionRunUsesOverrideTest(unittest.IsolatedAsyncioTestCase):
    async def test_tc02_run_uses_overridden_search_value(self):
        request = type("Req", (), {"session": {}})()

        async def fake_search_profile(user_id, info_type=None, search_value=None, expect_not_found=False):
            self.assertEqual(search_value, "099999999999")
            return {"fields": {"UserID": user_id}, "sections": None, "kyc_detail": None}

        def fake_get_current_value(_feature, tc_id, field_key, default):
            if tc_id == "TC-02" and field_key == "search_value":
                return "099999999999"
            return default

        with patch.object(webapp.buqsvc, "search_profile", side_effect=fake_search_profile), \
             patch.object(webapp.tdovsvc, "get_current_value", side_effect=fake_get_current_value):
            await webapp.user_query_regression_run(request, "TC-02", user="qe")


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
             patch.object(web_shared, "_require_test_user_id", return_value="250505000000976"), \
             patch.object(feature_routes, "_require_test_user_id", return_value="250505000000976"):
            response = await webapp.test_data_override_reset(
                "user-query", tc_id="TC-02", field_key="search_value", user="qe",
            )
        reset_to_default.assert_called_once_with("user-query", "TC-02", "search_value")
        self.assertEqual(response["value"], "040300018544")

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


class RegressionTabTestDataReflectsOverrideTest(unittest.TestCase):
    def test_tc02_test_data_shows_overridden_search_value(self):
        with patch.object(
            webapp.tdovsvc, "list_overrides",
            return_value={("TC-02", "search_value"): "099999999999"},
        ):
            cases = webapp._grouped_regression_cases("user-query")
        tc02 = next(tc for tc in cases if tc["id"] == "TC-02")
        search_value_entry = next(e for e in tc02["test_data"] if e.get("key") == "search_value")
        self.assertEqual(search_value_entry["value"], "099999999999")

    def test_tc02_test_data_shows_default_when_no_override(self):
        with patch.object(webapp.tdovsvc, "list_overrides", return_value={}):
            cases = webapp._grouped_regression_cases("user-query")
        tc02 = next(tc for tc in cases if tc["id"] == "TC-02")
        search_value_entry = next(e for e in tc02["test_data"] if e.get("key") == "search_value")
        self.assertEqual(search_value_entry["value"], "040300018544")

    def test_original_regression_cases_test_data_never_mutated(self):
        def tc02_search_value_entry():
            tc02_source = next(
                tc for tc in webapp.REGRESSION_CASES["user-query"] if tc["id"] == "TC-02"
            )
            return next(e for e in tc02_source["test_data"] if e.get("key") == "search_value")

        original_value = tc02_search_value_entry()["value"]
        with patch.object(
            webapp.tdovsvc, "list_overrides",
            return_value={("TC-02", "search_value"): "099999999999"},
        ):
            webapp._grouped_regression_cases("user-query")
        still_original_value = tc02_search_value_entry()["value"]
        self.assertEqual(still_original_value, original_value)
        self.assertNotEqual(still_original_value, "099999999999")

    def test_tc03_test_data_uses_search_value_key_not_user_id(self):
        with patch.object(webapp.tdovsvc, "list_overrides", return_value={}):
            cases = webapp._grouped_regression_cases("user-query")
        tc03 = next(tc for tc in cases if tc["id"] == "TC-03")
        keys = {e.get("key") for e in tc03["test_data"] if e.get("key")}
        self.assertEqual(keys, {"search_value"})


if __name__ == "__main__":
    unittest.main()
