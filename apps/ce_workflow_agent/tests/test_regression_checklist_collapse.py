import os
import sys
import unittest
from pathlib import Path

APP_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(APP_DIR))
os.environ.setdefault("WEB_PASSWORD", "test-password")
os.environ.setdefault("WEB_SECRET_KEY", "test-secret-key")

import app as webapp  # noqa: E402


class SplitChecklistHeadingTest(unittest.TestCase):
    def test_leading_heading_becomes_title(self):
        title, body = webapp._split_regression_checklist(
            "\n## Checklist regression — Thu hồi tiền\n\n- TC-01: tạo yêu cầu\n- TC-02: lọc\n")
        self.assertEqual(title, "Checklist regression — Thu hồi tiền")
        self.assertNotIn("Checklist regression", body)
        self.assertIn("TC-01: tạo yêu cầu", body)

    def test_no_heading_uses_default_title(self):
        title, body = webapp._split_regression_checklist("- TC-01\n")
        self.assertEqual(title, "Checklist regression")
        self.assertIn("TC-01", body)

    def test_empty_section(self):
        self.assertEqual(webapp._split_regression_checklist(""), ("Checklist regression", ""))

    def test_every_feature_doc_has_title(self):
        from services import service_docs as docsvc
        for slug, feature in webapp.MAIN_FEATURES.items():
            if not feature.get("doc_path"):
                continue
            md = docsvc.load_curated_doc(feature["doc_path"]).get("Regression test", "")
            if md.strip():
                title, _ = webapp._split_regression_checklist(md)
                self.assertTrue(title.startswith("Checklist regression"), slug)


class ChecklistTemplateTest(unittest.TestCase):
    def test_checklist_is_collapsed_details(self):
        t = (APP_DIR / "templates" / "feature_detail.html").read_text(encoding="utf-8")
        start = t.index('id="regression-section"')
        block = t[start:start + 900]
        self.assertIn('<details class="regression-checklist">', block)  # không có "open" → mặc định đóng
        self.assertIn("{{ regression_checklist_title }}", block)
        self.assertIn("{{ regression_html | safe }}", block)


if __name__ == "__main__":
    unittest.main()
