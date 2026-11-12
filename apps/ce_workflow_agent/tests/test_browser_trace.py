import asyncio
import time
import unittest
from unittest import mock

from automation import browser_trace


class _FakeTracing:
    def __init__(self, fail_on_start_chunk=False, fail_on_stop_chunk=False):
        self.chunks_started = []
        self.chunks_started_titles = []
        self.chunks_stopped = []
        self._fail_on_start_chunk = fail_on_start_chunk
        self._fail_on_stop_chunk = fail_on_stop_chunk

    async def start_chunk(self, name=None, title=None):
        if self._fail_on_start_chunk:
            raise RuntimeError("boom on start")
        self.chunks_started.append(name)
        self.chunks_started_titles.append(title)

    async def stop_chunk(self, path=None):
        if self._fail_on_stop_chunk:
            raise RuntimeError("boom")
        self.chunks_stopped.append(path)


class _FakeContext:
    def __init__(self, fail_on_start_chunk=False, fail_on_stop_chunk=False):
        self.tracing = _FakeTracing(fail_on_start_chunk=fail_on_start_chunk, fail_on_stop_chunk=fail_on_stop_chunk)


class _HangingTracing:
    """Simulates the documented failure mode: a headed Chromium that lost OS focus makes the
    Playwright call hang forever (here, just "much longer than any sane timeout") instead of
    raising. Used to prove asyncio.wait_for is actually wired up around these calls, without the
    test suite having to wait out the real 30s production timeout."""

    async def start_chunk(self, name=None, title=None):
        await asyncio.sleep(3600)

    async def stop_chunk(self, path=None):
        await asyncio.sleep(3600)


class _HangingContext:
    def __init__(self):
        self.tracing = _HangingTracing()


class BrowserTraceTest(unittest.IsolatedAsyncioTestCase):
    async def test_start_chunk_calls_tracing_start_chunk_with_name(self):
        context = _FakeContext()
        await browser_trace.start_chunk(context, name="feature-action")
        self.assertEqual(context.tracing.chunks_started, ["feature-action"])

    async def test_start_chunk_passes_title_for_trace_viewer_label(self):
        # `title=` is the kwarg Playwright actually shows in the Trace Viewer (`name=` only sets
        # an intermediate trace-file prefix and is never displayed) — this is what makes each of
        # the 17 call-site labels (e.g. all 11 browser_userquery.py actions sharing one trace
        # file) distinguishable when an operator opens a saved trace.
        context = _FakeContext()
        await browser_trace.start_chunk(context, name="feature-action")
        self.assertEqual(context.tracing.chunks_started_titles, ["feature-action"])

    async def test_start_chunk_swallows_tracing_errors(self):
        context = _FakeContext(fail_on_start_chunk=True)
        await browser_trace.start_chunk(context, name="feature-action")  # must not raise

    async def test_discard_chunk_stops_with_no_path(self):
        context = _FakeContext()
        await browser_trace.discard_chunk(context)
        self.assertEqual(context.tracing.chunks_stopped, [None])

    async def test_discard_chunk_swallows_tracing_errors(self):
        context = _FakeContext(fail_on_stop_chunk=True)
        await browser_trace.discard_chunk(context)  # must not raise

    async def test_save_chunk_on_failure_stops_with_path(self):
        context = _FakeContext()
        await browser_trace.save_chunk_on_failure(context, "/tmp/x_trace.zip")
        self.assertEqual(context.tracing.chunks_stopped, ["/tmp/x_trace.zip"])

    async def test_save_chunk_on_failure_swallows_tracing_errors(self):
        context = _FakeContext(fail_on_stop_chunk=True)
        await browser_trace.save_chunk_on_failure(context, "/tmp/x_trace.zip")  # must not raise

    async def test_traced_action_discards_on_success(self):
        context = _FakeContext()
        async with browser_trace.traced_action(context, name="f-a", debug_path="/tmp/x_trace.zip"):
            pass
        self.assertEqual(context.tracing.chunks_started, ["f-a"])
        self.assertEqual(context.tracing.chunks_stopped, [None])

    async def test_traced_action_saves_and_reraises_on_failure(self):
        context = _FakeContext()
        with self.assertRaises(ValueError):
            async with browser_trace.traced_action(context, name="f-a", debug_path="/tmp/x_trace.zip"):
                raise ValueError("action failed")
        self.assertEqual(context.tracing.chunks_stopped, ["/tmp/x_trace.zip"])

    async def test_traced_action_still_runs_when_start_chunk_fails(self):
        context = _FakeContext(fail_on_start_chunk=True)
        action_ran = False
        async with browser_trace.traced_action(context, name="f-a", debug_path="/tmp/x_trace.zip"):
            action_ran = True
        self.assertTrue(action_ran)  # action ran despite start_chunk failing

    async def test_start_chunk_does_not_hang_forever_on_unresponsive_tracing(self):
        # Proves asyncio.wait_for is actually wired around the underlying Playwright call: with
        # the timeout patched down to something tiny, a tracing.start_chunk that "hangs forever"
        # (the documented lost-OS-focus failure mode) must still return promptly instead of
        # blocking, and the resulting TimeoutError must be swallowed same as any other error.
        with mock.patch.object(browser_trace, "_TRACING_CALL_TIMEOUT_SECONDS", 0.05):
            context = _HangingContext()
            start = time.monotonic()
            await browser_trace.start_chunk(context, name="feature-action")  # must not raise
            self.assertLess(time.monotonic() - start, 3.0)

    async def test_discard_chunk_does_not_hang_forever_on_unresponsive_tracing(self):
        with mock.patch.object(browser_trace, "_TRACING_CALL_TIMEOUT_SECONDS", 0.05):
            context = _HangingContext()
            start = time.monotonic()
            await browser_trace.discard_chunk(context)  # must not raise
            self.assertLess(time.monotonic() - start, 3.0)

    async def test_save_chunk_on_failure_does_not_hang_forever_on_unresponsive_tracing(self):
        with mock.patch.object(browser_trace, "_TRACING_CALL_TIMEOUT_SECONDS", 0.05):
            context = _HangingContext()
            start = time.monotonic()
            await browser_trace.save_chunk_on_failure(context, "/tmp/x_trace.zip")  # must not raise
            self.assertLess(time.monotonic() - start, 3.0)


if __name__ == "__main__":
    unittest.main()
