"""Số liệu đầu tab Test Design — tính từ các bảng trong file test design (không gõ cứng)."""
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
from routers import features as feature_routes  # noqa: E402
from services import service_test_design as tdsvc  # noqa: E402

DOC = """# F

## Nghi lỗi phát hiện khi khảo sát

| Mã | Mô tả | Mức độ đề xuất | Testcase |
|---|---|---|---|
| BUG-X-01 | a | Cao | TC-X-001 |
| BUG-X-02 | b | Thấp | TC-X-002 |

## Use case

| Mã | Use case | Actor | Mục tiêu | Ưu tiên |
|---|---|---|---|---|
| UC-1 | a | CS | x | P1 |

## Scenario

| Mã | Use case | Scenario | Loại |
|---|---|---|---|
| SC-1 | UC-1 | a | Happy |
| SC-2 | UC-1 | b | Lỗi |

## Testcase

| Mã | Scenario | Tiêu đề | Ưu tiên | Automation | Duyệt |
|---|---|---|---|---|---|
| TC-X-001 | SC-1 | a | P1 | UI | Đã duyệt |
| TC-X-002 | SC-1 | b | P2 | UI + data (cần dev cấp UserID) | Đã duyệt |
| TC-X-003 | SC-2 | c | P2 | Tay (kiểm tra Zalo) | Chờ PO (Q1) |
| TC-X-004 | SC-2 | d | P3 | API (tải file, đọc cột) | Chờ dev (Q2) |
| TC-X-005 | SC-2 | e | P1 | UI + data, kiểm tra email | Chờ duyệt |

## Câu hỏi chặn bản final

| Mã | Câu hỏi | Testcase | Hỏi ai | Trả lời |
|---|---|---|---|---|
| Q1 | ? | TC-X-003 | PO | Có |
| Q2 | ? | TC-X-004 | Dev |  |
"""


class DesignStatsTest(unittest.TestCase):
    def _stats(self, text):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "f.md"
            p.write_text(text, encoding="utf-8")
            return tdsvc.design_stats(p)

    def test_counts_and_breakdowns(self):
        s = self._stats(DOC)
        self.assertEqual((s["use_cases"], s["scenarios"], s["testcases"], s["bugs"]), (1, 2, 5, 2))
        self.assertEqual((s["questions"], s["questions_open"]), (2, 1))
        for removed in ("priority", "review", "automation"):
            self.assertNotIn(removed, s)
        self.assertEqual(s["approved"], 2)

    def test_question_table_without_answer_column_counts_all_open(self):
        text = DOC.replace("| Mã | Câu hỏi | Testcase | Hỏi ai | Trả lời |\n|---|---|---|---|---|\n"
                           "| Q1 | ? | TC-X-003 | PO | Có |\n| Q2 | ? | TC-X-004 | Dev |  |",
                           "| # | Câu hỏi | Testcase bị chặn | Ai trả lời |\n|---|---|---|---|\n"
                           "| Q1 | ? | TC-X-003 | PO |")
        s = self._stats(text)
        self.assertEqual((s["questions"], s["questions_open"]), (1, 1))

    def test_real_files(self):
        s = tdsvc.design_stats(APP_DIR / "docs/features/test_design/freeze_balance.md")
        self.assertEqual((s["testcases"], s["use_cases"], s["scenarios"], s["bugs"]), (132, 11, 38, 5))
        self.assertEqual(s["approved"], 58)


class _Req:
    def __init__(self, tab=None):
        self.query_params = {"tab": tab} if tab else {}
        self.session = {}


class FeaturePageTest(unittest.IsolatedAsyncioTestCase):
    async def _ctx(self, slug):
        captured = {}
        with patch.object(feature_routes, "render", side_effect=lambda r, t, **c: captured.update(c) or c), \
             patch.object(feature_routes, "_check_staleness", return_value=None):
            await webapp.feature_detail(_Req("testdesign"), slug, user="qe")
        return captured

    async def test_stats_passed_with_automated_count_for_test_design_regression(self):
        ctx = await self._ctx("money-recovery")
        s = ctx["test_design_stats"]
        self.assertEqual(s["testcases"], 144)
        approved = {c["id"] for c in webapp._test_design_regression_cases("money-recovery")}
        self.assertEqual(s["automated"], len(approved & set(webapp.rrsvc.HANDLERS)))
        ctx = await self._ctx("user-query")
        self.assertIsNone(ctx["test_design_stats"].get("automated"))
        ctx = await self._ctx("chatbot")
        self.assertIsNone(ctx["test_design_stats"])

    def test_template_renders_stats_above_view(self):
        t = (APP_DIR / "templates" / "feature_detail.html").read_text(encoding="utf-8")
        self.assertLess(t.index('class="td-stats"'), t.index('id="td-view"'))
        block = t[t.index('class="td-stats"'):t.index('id="td-view"')]
        for word in ("Use case", "Scenario", "Testcase", "Nghi lỗi", "Câu hỏi còn mở", "Đã tự động"):
            self.assertIn(word, block)
        for removed in ("Ưu tiên", "s.priority", "s.review", "s.automation"):
            self.assertNotIn(removed, block)


if __name__ == "__main__":
    unittest.main()
