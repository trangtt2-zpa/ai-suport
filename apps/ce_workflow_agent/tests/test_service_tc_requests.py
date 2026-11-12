import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from services import service_tc_requests as tcreqsvc


class TCRequestServiceTest(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_patch = patch.object(
            tcreqsvc, "DB_PATH", Path(self.temp_dir.name) / "tc_requests.sqlite3"
        )
        self.db_patch.start()

    def tearDown(self):
        self.db_patch.stop()
        self.temp_dir.cleanup()

    def test_create_and_read_request(self):
        created = tcreqsvc.create_request(
            "freeze-balance", "TC khoá thẻ Tap2pay", "Mô tả chi tiết luồng mong muốn"
        )
        loaded = tcreqsvc.get_request(created["id"])
        self.assertEqual(loaded["title"], "TC khoá thẻ Tap2pay")
        self.assertEqual(loaded["feature"], "freeze-balance")
        self.assertEqual(loaded["status"], "new")
        self.assertIsNone(loaded["result_note"])

    def test_rejects_invalid_feature(self):
        with self.assertRaises(tcreqsvc.TCRequestError):
            tcreqsvc.create_request("khong-ton-tai", "Tiêu đề", "Mô tả")

    def test_rejects_empty_title_or_description(self):
        with self.assertRaises(tcreqsvc.TCRequestError):
            tcreqsvc.create_request("freeze-balance", "", "Mô tả")
        with self.assertRaises(tcreqsvc.TCRequestError):
            tcreqsvc.create_request("freeze-balance", "Tiêu đề", "")

    def test_rejects_oversized_title_or_description(self):
        with self.assertRaises(tcreqsvc.TCRequestError):
            tcreqsvc.create_request("freeze-balance", "x" * (tcreqsvc.MAX_TITLE_CHARS + 1), "Mô tả")
        with self.assertRaises(tcreqsvc.TCRequestError):
            tcreqsvc.create_request(
                "freeze-balance", "Tiêu đề", "x" * (tcreqsvc.MAX_DESCRIPTION_CHARS + 1)
            )

    def test_update_status_sets_result_note(self):
        created = tcreqsvc.create_request("user-query", "TC mới", "Mô tả")
        updated = tcreqsvc.update_status(
            created["id"], "done", "Đã thêm TC-09, xem commit abc123"
        )
        self.assertEqual(updated["status"], "done")
        self.assertEqual(updated["result_note"], "Đã thêm TC-09, xem commit abc123")

    def test_rejects_invalid_status(self):
        created = tcreqsvc.create_request("user-query", "TC mới", "Mô tả")
        with self.assertRaises(tcreqsvc.TCRequestError):
            tcreqsvc.update_status(created["id"], "khong-hop-le")

    def test_update_status_requires_existing_request(self):
        with self.assertRaises(tcreqsvc.TCRequestError):
            tcreqsvc.update_status(999999, "done")

    def test_list_requests_filters_by_feature_and_status(self):
        tcreqsvc.create_request("freeze-balance", "A", "Mô tả A")
        b = tcreqsvc.create_request("user-query", "B", "Mô tả B")
        tcreqsvc.update_status(b["id"], "done", "Xong rồi")
        self.assertEqual(len(tcreqsvc.list_requests()), 2)
        self.assertEqual(len(tcreqsvc.list_requests(feature="user-query")), 1)
        self.assertEqual(len(tcreqsvc.list_requests(status="done")), 1)
        self.assertEqual(
            len(tcreqsvc.list_requests(feature="freeze-balance", status="done")), 0
        )

    def test_list_requests_orders_most_recently_updated_first(self):
        first = tcreqsvc.create_request("freeze-balance", "Cũ hơn", "Mô tả")
        second = tcreqsvc.create_request("freeze-balance", "Mới hơn", "Mô tả")
        tcreqsvc.update_status(first["id"], "in_progress")
        results = tcreqsvc.list_requests()
        self.assertEqual(results[0]["id"], first["id"])
        self.assertEqual(results[1]["id"], second["id"])


if __name__ == "__main__":
    unittest.main()
