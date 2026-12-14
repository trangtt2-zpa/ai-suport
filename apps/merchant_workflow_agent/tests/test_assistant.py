import unittest
from unittest.mock import patch

from services import assistant


class TestGatherContext(unittest.TestCase):
    @patch("services.assistant.csvc")
    def test_gathers_top_n_pages_as_context_blocks(self, mock_csvc):
        mock_csvc.extract_keywords.return_value = ["settlement", "v4"]
        mock_csvc.search_pages.return_value = [
            {"id": "1", "title": "Settlement V4 PRD", "url": "https://x/1"},
            {"id": "2", "title": "Settlement V4 Tech Doc", "url": "https://x/2"},
            {"id": "3", "title": "Unrelated Page", "url": "https://x/3"},
            {"id": "4", "title": "Fourth Page", "url": "https://x/4"},
        ]
        mock_csvc.get_page_text.side_effect = lambda pid, max_chars=6000: f"nội dung trang {pid}"

        context_blocks, pages = assistant.gather_context("Settlement V4 chạy qua service nào?")

        self.assertEqual(len(context_blocks), assistant.CONFLUENCE_PAGES_TO_FETCH)
        self.assertEqual(len(pages), assistant.CONFLUENCE_PAGES_TO_FETCH)
        self.assertEqual(context_blocks[0]["label"], "Confluence — Settlement V4 PRD")
        self.assertIn("nội dung trang 1", context_blocks[0]["body"])
        self.assertEqual(context_blocks[0]["url"], "https://x/1")

    @patch("services.assistant.csvc")
    def test_no_results_returns_empty_lists(self, mock_csvc):
        mock_csvc.extract_keywords.return_value = ["abc"]
        mock_csvc.search_pages.return_value = []
        context_blocks, pages = assistant.gather_context("abc")
        self.assertEqual(context_blocks, [])
        self.assertEqual(pages, [])


if __name__ == "__main__":
    unittest.main()
