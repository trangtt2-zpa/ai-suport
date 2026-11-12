"""Tab Test Design trên web ẩn phần đầu file (tới trước "Nghi lỗi phát hiện khi khảo sát") và mục
"Phân tích nghiệp vụ"; file test design vẫn giữ nguyên (nguồn duy nhất), lưu từ editor không mất."""
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

APP_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(APP_DIR))

from services import service_docs as docsvc  # noqa: E402
from services import service_test_design as tdsvc  # noqa: E402

DOC = """# F — bản rà soát v2

Tóm tắt dài.

## Thay đổi so với v1

| Hạng mục | Thay đổi |
|---|---|
| A | B |

## Nghi lỗi phát hiện khi khảo sát

| Mã | Lỗi |
|---|---|
| BUG-X-01 | sai |

## Phân tích nghiệp vụ

Phân tích dài.

### Luồng

Chi tiết.

## Dữ liệu test

Data.

## Testcase

| Mã | Scenario | Tiêu đề | Duyệt |
|---|---|---|---|
| TC-X-001 | SC-1 | a | Đã duyệt |
"""


class WebMarkdownTest(unittest.TestCase):
    def test_hides_intro_and_business_analysis(self):
        md = tdsvc.web_markdown(DOC)
        self.assertTrue(md.startswith("## Nghi lỗi phát hiện khi khảo sát"))
        for gone in ("bản rà soát v2", "Tóm tắt dài", "Thay đổi so với v1", "Phân tích nghiệp vụ",
                     "Phân tích dài", "### Luồng", "Chi tiết."):
            self.assertNotIn(gone, md)
        for kept in ("BUG-X-01", "## Dữ liệu test", "Data.", "TC-X-001"):
            self.assertIn(kept, md)

    def test_without_markers_nothing_hidden(self):
        self.assertEqual(tdsvc.web_markdown("## Testcase\n\nx"), "## Testcase\n\nx")

    def test_load_marks_hidden_blocks_and_save_keeps_them(self):
        with tempfile.TemporaryDirectory() as d, patch.object(tdsvc, "HISTORY_DIR", Path(d) / "h"):
            p = Path(d) / "f.md"
            p.write_text(DOC, encoding="utf-8")
            data = tdsvc.load(p)
            hidden = [b for b in data["blocks"] if b.get("web_hidden")]
            self.assertTrue(any(b.get("text", "").startswith("## Phân tích") for b in hidden))
            self.assertFalse(any(b.get("text", "").startswith("## Nghi lỗi") for b in hidden))
            # Editor gửi lại mọi block (kể cả block ẩn, nguyên vẹn) → file không mất phần ẩn.
            blocks = data["blocks"]
            tc_table = [b for b in blocks if b["type"] == "table"][-1]
            tc_table["rows"][0][2] = "a2"
            tdsvc.save(p, blocks, data["hash"], "qe")
            text = p.read_text(encoding="utf-8")
            self.assertIn("Phân tích dài.", text)
            self.assertIn("| TC-X-001 | SC-1 | a2 | Đã duyệt |", text)

    def test_real_files_view_starts_at_suspected_bugs(self):
        for f in sorted((APP_DIR / "docs" / "features" / "test_design").glob("*.md")):
            html = docsvc.load_test_design(APP_DIR / "docs" / "features" / f.name)
            self.assertTrue(html.startswith("## Nghi lỗi phát hiện khi khảo sát"), f.name)
            self.assertNotIn("## Phân tích nghiệp vụ", html, f.name)
            self.assertNotIn("## Thay đổi so với v1", html, f.name)
            self.assertIn("## Testcase", html, f.name)


class EditorSkipsHiddenTest(unittest.TestCase):
    def test_editor_does_not_render_hidden_blocks(self):
        t = (APP_DIR / "templates" / "feature_detail.html").read_text(encoding="utf-8")
        build = t[t.index("function tdBuild()"):]
        self.assertIn("web_hidden", build[:600])


if __name__ == "__main__":
    unittest.main()
