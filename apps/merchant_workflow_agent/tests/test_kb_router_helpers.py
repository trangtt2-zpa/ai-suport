import json
import unittest
from unittest import mock

from routers.kb import _sse, _page_refs, _visible_answer, _used_pages, _kb_stream_events
from services.llm import SOURCES_MARKER
from services.service_confluence import ConfluenceError


class TestSse(unittest.TestCase):
    def test_formats_sse_event(self):
        chunk = _sse("sources", {"pages": []})
        self.assertTrue(chunk.startswith("event: sources\n"))
        self.assertTrue(chunk.endswith("\n\n"))
        data_line = [l for l in chunk.split("\n") if l.startswith("data: ")][0]
        self.assertEqual(json.loads(data_line[len("data: "):]), {"pages": []})


class TestPageRefs(unittest.TestCase):
    def test_extracts_title_url_space(self):
        pages = [{"id": "1", "title": "T", "url": "https://x/1", "space": "PD"}]
        refs = _page_refs(pages)
        self.assertEqual(refs, [{"title": "T", "url": "https://x/1", "space": "PD"}])

    def test_defaults_missing_space(self):
        pages = [{"id": "1", "title": "T", "url": "https://x/1"}]
        refs = _page_refs(pages)
        self.assertEqual(refs[0]["space"], "")


class TestVisibleAnswer(unittest.TestCase):
    def test_holds_back_marker_tail(self):
        marker_len = len(SOURCES_MARKER)
        raw = "Xin chào" + SOURCES_MARKER[: marker_len - 3]
        visible = _visible_answer(raw)
        self.assertEqual(visible, "Xin chào")

    def test_full_text_shown_when_far_from_marker(self):
        raw = "Một câu trả lời đầy đủ không có marker trong đó."
        self.assertEqual(_visible_answer(raw), raw)


class TestUsedPages(unittest.TestCase):
    def test_none_returns_all(self):
        pages = [{"title": "A"}, {"title": "B"}]
        self.assertEqual(_used_pages(pages, None), pages)

    def test_filters_by_lenient_substring_match(self):
        pages = [
            {"title": "Confluence — Settlement V4 PRD"},
            {"title": "Confluence — Unrelated Page"},
        ]
        used = _used_pages(pages, ["Settlement V4"])
        self.assertEqual(len(used), 1)
        self.assertEqual(used[0]["title"], "Confluence — Settlement V4 PRD")


class TestKbStreamEventsConfluenceError(unittest.TestCase):
    def test_emits_single_error_event_when_confluence_fails(self):
        with mock.patch(
            "routers.kb.assistant.gather_context",
            side_effect=ConfluenceError("boom"),
        ):
            events = list(_kb_stream_events("câu hỏi bất kỳ"))

        self.assertEqual(len(events), 1)
        self.assertTrue(events[0].startswith("event: error\n"))
        data_line = [l for l in events[0].split("\n") if l.startswith("data: ")][0]
        payload = json.loads(data_line[len("data: "):])
        self.assertIn("message", payload)


class TestKbStreamEventsLLMError(unittest.TestCase):
    def test_emits_sources_then_error_when_llm_fails_mid_stream(self):
        from services import llm

        def _raising_stream(question, context_blocks):
            yield "Đang trả lời"
            raise llm.LLMTimeoutError("claude -p timeout sau 60s")

        with mock.patch(
            "routers.kb.assistant.gather_context",
            return_value=([{"label": "X", "body": "y", "url": "https://x/1"}], []),
        ), mock.patch(
            "routers.kb.llm.answer_question_stream",
            side_effect=_raising_stream,
        ):
            events = list(_kb_stream_events("câu hỏi bất kỳ"))

        event_names = [e.split("\n", 1)[0] for e in events]
        self.assertEqual(event_names[0], "event: sources")
        self.assertEqual(event_names[-1], "event: error")
        self.assertNotIn("event: done", event_names)
        data_line = [l for l in events[-1].split("\n") if l.startswith("data: ")][0]
        payload = json.loads(data_line[len("data: "):])
        self.assertIn("message", payload)


if __name__ == "__main__":
    unittest.main()
