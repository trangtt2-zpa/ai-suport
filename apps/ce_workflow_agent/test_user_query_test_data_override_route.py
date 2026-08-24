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


class ResolveOverrideValuesTest(unittest.TestCase):
    def test_returns_defaults_when_nothing_overridden(self):
        with patch.object(webapp.tdovsvc, "get_current_value", side_effect=lambda _f, _t, _k, default: default):
            values = webapp._resolve_override_values("TC-02")
        self.assertEqual(values["user_id"], "250505000000976")
        self.assertEqual(values["search_value"], "040300018544")

    def test_returns_override_when_present(self):
        def fake_get_current_value(_feature, tc_id, field_key, default):
            if tc_id == "TC-02" and field_key == "search_value":
                return "099999999999"
            return default

        with patch.object(webapp.tdovsvc, "get_current_value", side_effect=fake_get_current_value):
            values = webapp._resolve_override_values("TC-02")
        self.assertEqual(values["search_value"], "099999999999")
        self.assertEqual(values["user_id"], "250505000000976")

    def test_tc03_has_only_search_value_field_not_user_id(self):
        with patch.object(webapp.tdovsvc, "get_current_value", side_effect=lambda _f, _t, _k, default: default):
            values = webapp._resolve_override_values("TC-03")
        self.assertEqual(set(values.keys()), {"search_value"})
        self.assertEqual(values["search_value"], "999999999999999")

    def test_tc12_has_only_file_path_field(self):
        with patch.object(webapp.tdovsvc, "get_current_value", side_effect=lambda _f, _t, _k, default: default):
            values = webapp._resolve_override_values("TC-12")
        self.assertEqual(set(values.keys()), {"file_path"})

    def test_unknown_tc_returns_empty_dict(self):
        self.assertEqual(webapp._resolve_override_values("TC-99"), {})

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


if __name__ == "__main__":
    unittest.main()
