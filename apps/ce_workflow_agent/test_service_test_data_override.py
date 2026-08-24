import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import service_test_data_override as tdovsvc


class TestDataOverrideServiceTest(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_patch = patch.object(
            tdovsvc, "DB_PATH", Path(self.temp_dir.name) / "test_data_overrides.sqlite3"
        )
        self.db_patch.start()

    def tearDown(self):
        self.db_patch.stop()
        self.temp_dir.cleanup()

    def test_get_current_value_falls_back_to_default_when_absent(self):
        value = tdovsvc.get_current_value("user-query", "TC-02", "search_value", "040300018544")
        self.assertEqual(value, "040300018544")

    def test_set_override_then_get_returns_override_not_default(self):
        tdovsvc.set_override("user-query", "TC-02", "search_value", "099999999999", "trangtt2")
        value = tdovsvc.get_current_value("user-query", "TC-02", "search_value", "040300018544")
        self.assertEqual(value, "099999999999")

    def test_set_override_upserts_on_repeated_save(self):
        tdovsvc.set_override("user-query", "TC-02", "search_value", "111111111111", "trangtt2")
        tdovsvc.set_override("user-query", "TC-02", "search_value", "222222222222", "trangtt2")
        value = tdovsvc.get_current_value("user-query", "TC-02", "search_value", "040300018544")
        self.assertEqual(value, "222222222222")

    def test_set_override_rejects_empty_value(self):
        with self.assertRaises(tdovsvc.TestDataOverrideError):
            tdovsvc.set_override("user-query", "TC-02", "search_value", "   ", "trangtt2")

    def test_reset_to_default_removes_override(self):
        tdovsvc.set_override("user-query", "TC-02", "search_value", "099999999999", "trangtt2")
        tdovsvc.reset_to_default("user-query", "TC-02", "search_value")
        value = tdovsvc.get_current_value("user-query", "TC-02", "search_value", "040300018544")
        self.assertEqual(value, "040300018544")

    def test_reset_to_default_is_a_noop_when_no_override_exists(self):
        tdovsvc.reset_to_default("user-query", "TC-02", "search_value")  # must not raise
        value = tdovsvc.get_current_value("user-query", "TC-02", "search_value", "040300018544")
        self.assertEqual(value, "040300018544")

    def test_list_overrides_returns_only_matching_feature_keyed_by_tc_and_field(self):
        tdovsvc.set_override("user-query", "TC-02", "search_value", "099999999999", "trangtt2")
        tdovsvc.set_override("user-query", "TC-07", "lock_reason", "Lý do test khác", "trangtt2")
        tdovsvc.set_override("freeze-balance", "TC-01", "user_id", "999999999999999", "trangtt2")
        overrides = tdovsvc.list_overrides("user-query")
        self.assertEqual(
            overrides,
            {("TC-02", "search_value"): "099999999999", ("TC-07", "lock_reason"): "Lý do test khác"},
        )

    def test_isolated_per_feature_slug(self):
        tdovsvc.set_override("freeze-balance", "TC-02", "search_value", "888888888888", "trangtt2")
        value = tdovsvc.get_current_value("user-query", "TC-02", "search_value", "040300018544")
        self.assertEqual(value, "040300018544")


if __name__ == "__main__":
    unittest.main()
