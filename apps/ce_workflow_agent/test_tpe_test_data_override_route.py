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
