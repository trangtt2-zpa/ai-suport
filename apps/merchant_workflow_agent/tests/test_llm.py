import unittest

from services import llm


class TestContextBlocksToText(unittest.TestCase):
    def test_joins_labeled_blocks(self):
        blocks = [
            {"label": "Confluence — Settlement V4", "body": "nội dung A", "url": "https://x/1"},
            {"label": "Confluence — Refund Process", "body": "nội dung B", "url": "https://x/2"},
        ]
        text = llm._context_blocks_to_text(blocks)
        self.assertIn("### Confluence — Settlement V4 (https://x/1)", text)
        self.assertIn("nội dung A", text)
        self.assertIn("### Confluence — Refund Process (https://x/2)", text)

    def test_empty_blocks_fallback(self):
        text = llm._context_blocks_to_text([])
        self.assertIn("Không tìm thấy tài liệu nào liên quan", text)


class TestIterStreamJson(unittest.TestCase):
    def test_yields_text_deltas_and_result(self):
        lines = [
            '{"type":"stream_event","event":{"type":"content_block_delta","delta":{"type":"text_delta","text":"Xin "}}}',
            '{"type":"stream_event","event":{"type":"content_block_delta","delta":{"type":"text_delta","text":"chào"}}}',
            '{"type":"result","result":"Xin chào"}',
        ]
        events = list(llm._iter_stream_json(lines))
        kinds = [k for k, _ in events]
        self.assertEqual(kinds, ["text", "text", "result"])
        self.assertEqual(events[0][1], "Xin ")
        self.assertEqual(events[1][1], "chào")

    def test_skips_malformed_lines(self):
        events = list(llm._iter_stream_json(["not json", ""]))
        self.assertEqual(events, [])


class TestParseAnswer(unittest.TestCase):
    def test_no_marker_returns_raw_and_none(self):
        answer, labels = llm.parse_answer("Câu trả lời không có marker.")
        self.assertEqual(answer, "Câu trả lời không có marker.")
        self.assertIsNone(labels)

    def test_splits_answer_and_labels(self):
        raw = (
            "Đây là câu trả lời.\n"
            f"{llm.SOURCES_MARKER}\n"
            "- Confluence — Settlement V4\n"
            "Confluence — Refund Process\n"
        )
        answer, labels = llm.parse_answer(raw)
        self.assertEqual(answer, "Đây là câu trả lời.")
        self.assertEqual(labels, ["Confluence — Settlement V4", "Confluence — Refund Process"])

    def test_khong_co_yields_empty_labels(self):
        raw = f"Trả lời.\n{llm.SOURCES_MARKER}\nKhông có"
        _, labels = llm.parse_answer(raw)
        self.assertEqual(labels, [])


class TestNormalizeMarkdownLists(unittest.TestCase):
    def test_inserts_blank_line_before_list(self):
        text = "Ý chính:\n- a\n- b"
        normalized = llm.normalize_markdown_lists(text)
        self.assertEqual(normalized, "Ý chính:\n\n- a\n- b")

    def test_skips_fenced_code_blocks(self):
        text = "```\nfoo:\n- not a list\n```"
        normalized = llm.normalize_markdown_lists(text)
        self.assertEqual(normalized, text)


if __name__ == "__main__":
    unittest.main()
