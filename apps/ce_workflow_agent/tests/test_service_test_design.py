import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

APP_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(APP_DIR))
os.environ.setdefault("WEB_PASSWORD", "test-password")
os.environ.setdefault("WEB_SECRET_KEY", "test-secret-key")

import app as webapp  # noqa: E402
from services import service_test_design as tdsvc  # noqa: E402

SAMPLE = (
    "# Tiêu đề\n\nĐoạn mở đầu.\n\n## Use case\n\n| Mã | Tên | Ưu tiên |\n|---|---|---|\n"
    "| UC-1 | Tạo | P1 |\n| UC-2 | Mở | P2 |\n\n## Câu hỏi\n\n- Q1 gì đó\n"
)


class ParseSerializeTest(unittest.TestCase):
    def test_round_trip_sample(self):
        self.assertEqual(tdsvc.serialize(tdsvc.parse(SAMPLE)), SAMPLE)

    def test_round_trip_every_real_test_design_file(self):
        files = sorted((APP_DIR / "docs" / "features" / "test_design").glob("*.md"))
        self.assertTrue(files)
        for f in files:
            text = f.read_text(encoding="utf-8")
            self.assertEqual(tdsvc.serialize(tdsvc.parse(text)), text, f.name)

    def test_parse_shapes(self):
        blocks = tdsvc.parse(SAMPLE)
        kinds = [b["type"] for b in blocks]
        self.assertIn("table", kinds)
        table = next(b for b in blocks if b["type"] == "table")
        self.assertEqual(table["header"], ["Mã", "Tên", "Ưu tiên"])
        self.assertEqual(table["rows"], [["UC-1", "Tạo", "P1"], ["UC-2", "Mở", "P2"]])

    def test_cell_sanitized(self):
        blocks = tdsvc.parse(SAMPLE)
        table = next(b for b in blocks if b["type"] == "table")
        table["rows"][0][1] = "a | b\nc"
        out = tdsvc.serialize(blocks)
        self.assertIn("| UC-1 | a / b c | P1 |", out)


class ApprovedTitleTest(unittest.TestCase):
    def test_bold_title_marker_is_stripped_for_regression_tab(self):
        self.assertEqual(tdsvc._plain_title("**Tạo yêu cầu Loại 1**"), "Tạo yêu cầu Loại 1")
        self.assertEqual(tdsvc._plain_title("Tạo yêu cầu Loại 1"), "Tạo yêu cầu Loại 1")
        self.assertEqual(tdsvc._plain_title("****"), "****")  # không có chữ thì giữ nguyên

    def test_money_recovery_bold_cases_keep_plain_ids_and_titles(self):
        path = Path(__file__).resolve().parent.parent / "docs" / "features" / "test_design" / "money_recovery.md"
        cases = tdsvc.approved_testcases(path)
        self.assertTrue(cases)
        for c in cases:
            self.assertRegex(c["id"], r"^TC-MR-\d+$")  # ô Mã không bị in đậm — robot nối case theo mã này
            self.assertNotIn("**", c["title"])


class SaveTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / "f.md"
        self.path.write_text(SAMPLE, encoding="utf-8")
        self.hist = Path(self.tmp.name) / "hist"
        self.patcher = patch.object(tdsvc, "HISTORY_DIR", self.hist)
        self.patcher.start()

    def tearDown(self):
        self.patcher.stop()
        self.tmp.cleanup()

    def _edited(self):
        data = tdsvc.load(self.path)
        table = next(b for b in data["blocks"] if b["type"] == "table")
        table["rows"][0][1] = "Tạo mới"
        table["rows"].append(["UC-3", "Duyệt", "P3"])
        return data

    def test_save_writes_file_and_history(self):
        data = self._edited()
        new_hash = tdsvc.save(self.path, data["blocks"], data["hash"], "trangtt2")
        text = self.path.read_text(encoding="utf-8")
        self.assertIn("| UC-1 | Tạo mới | P1 |", text)
        self.assertIn("| UC-3 | Duyệt | P3 |", text)
        self.assertEqual(new_hash, tdsvc.content_hash(text))
        saved = list(self.hist.rglob("*.md"))
        self.assertEqual(len(saved), 1)
        self.assertEqual(saved[0].read_text(encoding="utf-8"), SAMPLE)
        self.assertIn("trangtt2", saved[0].name)

    def test_conflict_when_file_changed(self):
        data = self._edited()
        self.path.write_text(SAMPLE + "\nthêm\n", encoding="utf-8")
        with self.assertRaises(tdsvc.ConflictError):
            tdsvc.save(self.path, data["blocks"], data["hash"], "u")

    def test_rejects_changed_heading(self):
        data = self._edited()
        next(b for b in data["blocks"] if b["type"] == "heading")["text"] = "# Đổi tên"
        with self.assertRaises(tdsvc.InvalidEdit):
            tdsvc.save(self.path, data["blocks"], data["hash"], "u")

    def test_rejects_changed_table_header_or_row_width(self):
        data = self._edited()
        table = next(b for b in data["blocks"] if b["type"] == "table")
        table["rows"][0] = ["UC-1", "thiếu cột"]
        with self.assertRaises(tdsvc.InvalidEdit):
            tdsvc.save(self.path, data["blocks"], data["hash"], "u")

    def test_rejects_block_structure_change(self):
        data = self._edited()
        data["blocks"].append({"type": "prose", "text": "lạ"})
        with self.assertRaises(tdsvc.InvalidEdit):
            tdsvc.save(self.path, data["blocks"], data["hash"], "u")


class _Req:
    def __init__(self, body):
        self._body = body
        self.session = {}
        self.query_params = {}

    async def json(self):
        return self._body


class RouteTest(unittest.IsolatedAsyncioTestCase):
    async def test_load_route_returns_blocks_and_hash(self):
        resp = await webapp.test_design_json(_Req(None), "freeze-balance", user="qe")
        body = json.loads(resp.body)
        self.assertIn("hash", body)
        self.assertTrue(any(b["type"] == "table" for b in body["blocks"]))

    async def test_load_route_404_without_file(self):
        resp = await webapp.test_design_json(_Req(None), "chatbot", user="qe")
        self.assertEqual(resp.status_code, 404)

    async def test_save_route_maps_errors_to_status(self):
        with patch.object(webapp.tdsvc, "save", side_effect=webapp.tdsvc.ConflictError("x")):
            resp = await webapp.test_design_save(_Req({"hash": "h", "blocks": []}), "freeze-balance", user="qe")
        self.assertEqual(resp.status_code, 409)
        with patch.object(webapp.tdsvc, "save", side_effect=webapp.tdsvc.InvalidEdit("y")):
            resp = await webapp.test_design_save(_Req({"hash": "h", "blocks": []}), "freeze-balance", user="qe")
        self.assertEqual(resp.status_code, 400)
        with patch.object(webapp.tdsvc, "save", return_value="newhash") as save:
            resp = await webapp.test_design_save(_Req({"hash": "h", "blocks": [1]}), "freeze-balance", user="qe")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(json.loads(resp.body)["hash"], "newhash")
        self.assertEqual(save.call_args.args[3], "qe")

    def test_template_has_edit_and_save_controls(self):
        t = (APP_DIR / "templates" / "feature_detail.html").read_text(encoding="utf-8")
        for needle in ["td-edit-btn", "td-save-btn", "td-cancel-btn", "/test-design/save", "/test-design.json"]:
            self.assertIn(needle, t)


if __name__ == "__main__":
    unittest.main()
