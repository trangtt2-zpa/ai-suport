import asyncio
import contextlib
import unittest
from unittest import mock

from automation import browser_chatbot as bc


class _FakePage:
    def __init__(self):
        self.listeners = []
        self.context = object()

    def on(self, event, fn):
        self.listeners.append(fn)

    def remove_listener(self, event, fn):
        self.listeners.remove(fn)


@contextlib.asynccontextmanager
async def _no_trace(*args, **kwargs):
    yield


class MoneyTest(unittest.TestCase):
    def test_formats_sign_and_thousands(self):
        self.assertEqual(bc._money({"trans_amount": "10003", "sign": 1}), "10.003đ")
        self.assertEqual(bc._money({"trans_amount": "1000", "sign": -1}), "-1.000đ")


class ResponsesTest(unittest.TestCase):
    def test_wait_for_only_looks_after_mark(self):
        resp = bc._Responses()
        resp.items.append(("https://x/config/message", 200, {"returnCode": 1, "data": {"messages": [1]}}))
        start = resp.mark()
        resp.items.append(("https://x/history/transactions?page_size=10", 200, {"data": {}}))
        got = asyncio.run(resp.wait_for(start, "config/message", timeout_s=0.25))
        self.assertIsNone(got)
        got = asyncio.run(resp.wait_for(start, "history/transactions?", timeout_s=0.25))
        self.assertEqual(got[1], 200)


class RunTicketFlowTest(unittest.TestCase):
    def _run(self, steps):
        page = _FakePage()
        session = mock.Mock(page=page, context=page.context)
        session.ensure_ready = mock.AsyncMock()
        session.save_state = mock.AsyncMock()
        with mock.patch.object(bc, "_session", session), \
             mock.patch.object(bc, "STEPS", steps), \
             mock.patch.object(bc.browser_trace, "traced_action", _no_trace), \
             mock.patch.object(bc, "_dump_debug", mock.AsyncMock()) as dump:
            result = asyncio.run(bc.run_ticket_flow())
        self.assertEqual(page.listeners, [])  # listener luôn được gỡ
        return result, dump

    def test_all_pass(self):
        async def ok(page, resp, ctx):
            ctx["ticket_id"] = "1"
            return "ok"
        result, dump = self._run([(k, ok) for k in bc.STEP_KEYS])
        self.assertTrue(result["passed"])
        self.assertEqual(result["ticket_id"], "1")
        dump.assert_not_called()

    def test_failure_skips_later_steps(self):
        async def ok(page, resp, ctx):
            return "ok"

        async def bad(page, resp, ctx):
            raise bc._fail("Bot không trả danh sách giao dịch", "TRANSACTION_LIST")

        async def boom(page, resp, ctx):
            raise RuntimeError("Locator.click: Timeout 30000ms exceeded.\nCall log: ...")

        steps = [("open_chat", ok), ("history", bad), ("transaction", ok), ("submit", ok), ("detail", ok)]
        result, dump = self._run(steps)
        self.assertFalse(result["passed"])
        self.assertEqual(result["steps"]["history"]["actual"],
                         "❌ Bot không trả danh sách giao dịch (mong đợi: TRANSACTION_LIST)")
        for key in ("transaction", "submit", "detail"):
            self.assertEqual(result["steps"][key], {"status": "fail", "actual": bc.SKIPPED})
        dump.assert_called_once()

        steps = [("open_chat", boom)] + [(k, ok) for k in bc.STEP_KEYS[1:]]
        result, _ = self._run(steps)
        self.assertEqual(result["steps"]["open_chat"]["actual"],
                         "Lỗi automation: Locator.click: Timeout 30000ms exceeded.")


class RunInappFlowTest(unittest.TestCase):
    def test_uses_honda_steps_and_keys(self):
        self.assertEqual([k for k, _ in bc.HONDA_STEPS], bc.HONDA_STEP_KEYS)
        page = _FakePage()
        session = mock.Mock(page=page, context=page.context)
        session.ensure_ready = mock.AsyncMock()
        session.save_state = mock.AsyncMock()

        async def ok(page, resp, ctx):
            ctx["ticket_id"] = "7"
            return "ok"

        with mock.patch.object(bc, "_session", session), \
             mock.patch.object(bc, "HONDA_STEPS", [(k, ok) for k in bc.HONDA_STEP_KEYS]), \
             mock.patch.object(bc.browser_trace, "traced_action", _no_trace), \
             mock.patch.object(bc, "_dump_debug", mock.AsyncMock()):
            result = asyncio.run(bc.run_inapp_flow())
        self.assertTrue(result["passed"])
        self.assertEqual(set(result["steps"]), set(bc.HONDA_STEP_KEYS))
        self.assertEqual(result["ticket_id"], "7")


if __name__ == "__main__":
    unittest.main()

class KeyScenarioTest(unittest.TestCase):
    """TC-02: đối chiếu phản hồi chatbot với kịch bản cấu hình ở CS Tool Chatbot Config."""

    CFG = {"responses": [
        {"id": 3, "order": 1, "contentType": "MESSAGE", "data": "<p>Xin&nbsp;chào <b>bạn</b></p>", "active": True},
        {"id": 2, "order": 0, "contentType": "SUGGESTION", "data": ["A", "B"], "active": True},
        {"id": 9, "order": 2, "contentType": "MESSAGE", "data": "đã tắt", "active": False},
    ]}

    def test_expected_responses_only_active_in_order(self):
        exp = bc.expected_responses(self.CFG)
        self.assertEqual([r["id"] for r in exp], [2, 3])

    def test_matching_messages_have_no_problems(self):
        exp = bc.expected_responses(self.CFG)
        msgs = [{"contentType": "SUGGESTION", "content": ["A", "B"]},
                {"contentType": "MESSAGE", "content": "<p>Xin chào bạn</p>"}]
        self.assertEqual(bc.compare_scenario(exp, msgs), [])

    def test_wrong_count_type_or_text_are_reported(self):
        exp = bc.expected_responses(self.CFG)
        self.assertTrue(any("bot trả 1 tin" in p for p in bc.compare_scenario(exp, [
            {"contentType": "SUGGESTION", "content": ["A", "B"]}])))
        self.assertTrue(any("loại" in p for p in bc.compare_scenario(exp, [
            {"contentType": "MESSAGE", "content": "x"}, {"contentType": "MESSAGE", "content": "y"}])))
        self.assertTrue(any("nội dung" in p for p in bc.compare_scenario(exp, [
            {"contentType": "SUGGESTION", "content": ["A", "C"]},
            {"contentType": "MESSAGE", "content": "Xin chào bạn"}])))

    def test_schedule_note_mentions_cron_windows(self):
        exp = [{"metadata": {"schedule": {"active": True, "cronExpress": "14:08-15:00 1,2,3"}}}]
        self.assertIn("14:08-15:00", bc._schedule_note(exp))
        self.assertEqual(bc._schedule_note([{"metadata": {"schedule": {"active": False}}}]), "")
