import sys
import tempfile
import unittest
from pathlib import Path


APP_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(APP_DIR))

from services import service_test_data_factory as factory  # noqa: E402


class TestDataFactoryServiceTest(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.original_db_path = factory.DB_PATH
        factory.DB_PATH = Path(self.temp_dir.name) / "factory.sqlite3"
        self.guide = [{
            "tc_id": "Case 1",
            "request_type": "Phong tỏa dương",
            "documented": True,
            "condition": "Balance >= amount",
            "prep": "Chọn user có đủ số dư.",
            "qe_contact": None,
        }]

    def tearDown(self):
        factory.DB_PATH = self.original_db_path
        self.temp_dir.cleanup()

    def test_all_main_features_have_factory_fields(self):
        expected = {
            "outapp-ticket", "freeze-balance", "money-recovery", "user-query",
            "tpe-transaction", "submit-ticket", "chatbot", "livechat",
        }
        self.assertEqual(set(factory.FEATURE_FIELDS), expected)

    def test_create_ready_pack_and_load_history(self):
        pack = factory.create_pack(
            "freeze-balance",
            self.guide,
            "Case 1",
            "qc",
            24,
            {"user_id": "123456", "amount": "10000"},
            "qe",
        )

        self.assertEqual(pack["status"], "SPEC_READY")
        self.assertFalse(pack["data_created"])
        self.assertEqual(pack["provider"], "SPEC_ONLY")
        self.assertIn("chưa gọi API", pack["disclaimer"])
        self.assertEqual(
            factory.get_pack("freeze-balance", pack["pack_id"])["pack_id"],
            pack["pack_id"],
        )
        self.assertEqual(factory.list_packs("freeze-balance")[0]["pack_id"], pack["pack_id"])

    def test_missing_recommended_parameter_creates_draft_with_gap(self):
        pack = factory.create_pack(
            "freeze-balance",
            self.guide,
            "Case 1",
            "staging",
            8,
            {"user_id": "123456"},
            "qe",
        )

        self.assertEqual(pack["status"], "DRAFT")
        self.assertTrue(any("Số tiền phong tỏa" in gap for gap in pack["gaps"]))

    def test_qe_can_verify_complete_pack_but_not_draft(self):
        ready = factory.create_pack(
            "freeze-balance", self.guide, "Case 1", "qc", 24,
            {"user_id": "123456", "amount": "10000"}, "qe",
        )
        verified = factory.mark_verified("freeze-balance", ready["pack_id"], "reviewer")

        self.assertEqual(verified["status"], "QE_VERIFIED")
        self.assertTrue(verified["data_verified"])
        self.assertEqual(verified["verified_by"], "reviewer")

        draft = factory.create_pack(
            "freeze-balance", self.guide, "Case 1", "qc", 24,
            {"user_id": "123456"}, "qe",
        )
        with self.assertRaisesRegex(factory.TestDataFactoryError, "còn data gap"):
            factory.mark_verified("freeze-balance", draft["pack_id"], "reviewer")

    def test_rejects_production_and_invalid_numeric_value(self):
        with self.assertRaisesRegex(factory.TestDataFactoryError, "không dùng production"):
            factory.create_pack(
                "freeze-balance", self.guide, "Case 1", "production", 24,
                {"user_id": "123", "amount": "100"}, "qe",
            )
        with self.assertRaisesRegex(factory.TestDataFactoryError, "số nguyên"):
            factory.create_pack(
                "freeze-balance", self.guide, "Case 1", "qc", 24,
                {"user_id": "123", "amount": "10k"}, "qe",
            )


if __name__ == "__main__":
    unittest.main()
