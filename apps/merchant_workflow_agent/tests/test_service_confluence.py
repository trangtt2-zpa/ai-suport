import unittest
from unittest.mock import patch

import services.service_confluence as svc


class TestExtractKeywords(unittest.TestCase):
    def test_extracts_technical_terms_over_stopwords(self):
        terms = svc.extract_keywords("Luồng Settlement V4 chạy qua service nào?")
        self.assertIn("settlement", [t.lower() for t in terms])

    def test_respects_max_terms(self):
        terms = svc.extract_keywords("merchant onboarding kyc settlement reconciliation wallet disbursement", max_terms=3)
        self.assertLessEqual(len(terms), 3)

    def test_preserves_vietnamese_diacritics(self):
        terms = svc.extract_keywords("Luồng đối soát giao dịch thất bại ở bước nào?")
        self.assertIn("đối", terms)
        self.assertIn("soát", terms)
        # a broken ASCII-only tokenizer would fragment "đối soát" into single
        # letters like "i" / "t" — none of those should appear as standalone terms
        self.assertNotIn("i", terms)
        self.assertNotIn("t", terms)


class TestSearchPages(unittest.TestCase):
    @patch("services.service_confluence.ca")
    def test_search_pages_scopes_by_ancestor(self, mock_ca):
        mock_ca.search.return_value = {
            "results": [
                {"id": "111", "title": "Settlement V4 PRD", "_links": {"webui": "/x/abc"}},
            ]
        }
        pages = svc.search_pages("settlement v4")
        self.assertEqual(len(pages), 1)
        self.assertEqual(pages[0]["id"], "111")
        self.assertEqual(pages[0]["title"], "Settlement V4 PRD")
        called_cql = mock_ca.search.call_args.args[0]
        self.assertIn("ancestor = 67704481", called_cql)
        self.assertIn("type = page", called_cql)

    @patch("services.service_confluence.ca")
    def test_search_pages_caches_identical_query(self, mock_ca):
        mock_ca.search.return_value = {"results": []}
        svc._search_cache.clear()
        svc.search_pages("disbursement flow")
        svc.search_pages("disbursement flow")
        self.assertEqual(mock_ca.search.call_count, 1)


class TestGetPageText(unittest.TestCase):
    @patch("services.service_confluence.ca")
    def test_strips_html_to_text(self, mock_ca):
        mock_ca.get_page.return_value = {
            "body": {"storage": {"value": "<p>Hello <b>world</b></p>"}},
            "space": {"key": "PD"},
        }
        svc._page_cache.clear()
        text = svc.get_page_text("111")
        self.assertIn("Hello", text)
        self.assertIn("world", text)
        self.assertNotIn("<p>", text)


if __name__ == "__main__":
    unittest.main()
