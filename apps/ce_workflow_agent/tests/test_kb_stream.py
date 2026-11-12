import json
import os
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

APP_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(APP_DIR))
os.environ.setdefault("WEB_PASSWORD", "test-password")
os.environ.setdefault("WEB_SECRET_KEY", "test-secret-key")

import app as webapp  # noqa: E402
from services import llm  # noqa: E402


class NormalizeMarkdownListsTest(unittest.TestCase):
    def test_list_right_after_paragraph_becomes_html_list(self):
        text = "Về xác thực:\n- Dùng Bearer PAT\n- Không dùng Basic Auth\n- Data Center"
        html = webapp._render_llm_markdown(text)
        self.assertIn("<ul>", html)
        self.assertEqual(html.count("<li>"), 3)

    def test_inserts_blank_line_only_before_first_item(self):
        out = llm.normalize_markdown_lists("Ý chính:\n- a\n- b\n\nĐoạn sau\n1. x\n2. y")
        self.assertEqual(out, "Ý chính:\n\n- a\n- b\n\nĐoạn sau\n\n1. x\n2. y")

    def test_leaves_code_blocks_bold_and_rules_alone(self):
        text = "Code:\n```\nx\n- not a list\n```\n**Đậm** thôi\n---\n*nghiêng*"
        self.assertEqual(llm.normalize_markdown_lists(text), text)

    def test_checklist_label_followed_by_bullets_renders_list(self):
        html = webapp._render_llm_markdown("**1/ Feature test**\n- Case A\n- Case B")
        self.assertIn("<li>Case A</li>", html)


class StreamJsonParseTest(unittest.TestCase):
    def test_yields_text_deltas_and_result(self):
        lines = [
            json.dumps({"type": "system"}),
            "không phải json",
            json.dumps({"type": "stream_event", "event": {"type": "content_block_delta",
                                                          "delta": {"type": "text_delta", "text": "Xin "}}}),
            json.dumps({"type": "stream_event", "event": {"type": "content_block_delta",
                                                          "delta": {"type": "input_json_delta", "partial_json": "{"}}}),
            json.dumps({"type": "stream_event", "event": {"type": "content_block_delta",
                                                          "delta": {"type": "text_delta", "text": "chào"}}}),
            json.dumps({"type": "result", "result": "Xin chào", "is_error": False}),
        ]
        items = list(llm._iter_stream_json(lines))
        self.assertEqual([v for k, v in items if k == "text"], ["Xin ", "chào"])
        self.assertEqual(items[-1][0], "result")


class VisibleAnswerTest(unittest.TestCase):
    def test_hides_marker_and_partial_marker(self):
        marker = llm.SOURCES_MARKER
        self.assertEqual(webapp._visible_answer("Trả lời đầy đủ.\n" + marker + "\n- Confluence — A"),
                         "Trả lời đầy đủ.\n")
        partial = "Trả lời" + marker[:5]
        self.assertFalse(webapp._visible_answer(partial).endswith(marker[:5]))


def _events(stream):
    out = []
    for block in stream:
        name = block.split("\n")[0].removeprefix("event: ")
        data = json.loads(block.split("\n")[1].removeprefix("data: "))
        out.append((name, data))
    return out


class KbStreamEventsTest(unittest.TestCase):
    pages = [
        {"title": "Freeze Balance PRD", "url": "https://c/1", "space": "PD", "text": "..."},
        {"title": "Không liên quan", "url": "https://c/2", "space": "DOCS", "text": "..."},
    ]

    def test_sources_first_then_deltas_then_done_with_used_pages(self):
        chunks = ["Về luồng:\n- Bước 1\n", "- Bước 2\n", llm.SOURCES_MARKER[:6],
                  llm.SOURCES_MARKER[6:] + "\n- Confluence — Freeze Balance PRD\n"]
        with patch.object(webapp.assistant, "gather_context", return_value=([{"label": "x"}], self.pages)), \
             patch.object(webapp.llm, "answer_question_stream", return_value=iter(chunks)):
            events = _events(webapp._kb_stream_events("Freeze chạy thế nào?"))
        names = [n for n, _ in events]
        self.assertEqual(names[0], "sources")
        self.assertEqual(len(events[0][1]["pages"]), 2)
        self.assertEqual(names[-1], "done")
        streamed = "".join(d["text"] for n, d in events if n == "delta")
        self.assertNotIn("===", streamed)
        self.assertIn("Bước 2", streamed)
        done = events[-1][1]
        self.assertIn("<ul>", done["answer_html"])
        self.assertEqual([p["title"] for p in done["pages"]], ["Freeze Balance PRD"])

    def test_llm_error_becomes_error_event(self):
        def boom(*args, **kwargs):
            raise llm.LLMTimeoutError("Claude Code không phản hồi sau 60s.")
            yield  # pragma: no cover

        with patch.object(webapp.assistant, "gather_context", return_value=([], [])), \
             patch.object(webapp.llm, "answer_question_stream", side_effect=boom):
            events = _events(webapp._kb_stream_events("q"))
        self.assertEqual([n for n, _ in events], ["sources", "error"])
        self.assertIn("60s", events[-1][1]["message"])

    def test_confluence_failure_becomes_error_event(self):
        with patch.object(webapp.assistant, "gather_context", side_effect=RuntimeError("timeout")):
            events = _events(webapp._kb_stream_events("q"))
        self.assertEqual(events, [("error", {"message": "Lỗi tra cứu Confluence: timeout"})])


class KbTemplateTest(unittest.TestCase):
    def test_page_streams_instead_of_full_reload(self):
        t = (APP_DIR / "templates" / "kb.html").read_text(encoding="utf-8")
        for needle in ["/kb/stream?q=", "getReader()", "'sources'", "'delta'", "'done'", "kb-stop"]:
            self.assertIn(needle, t)


if __name__ == "__main__":
    unittest.main()
