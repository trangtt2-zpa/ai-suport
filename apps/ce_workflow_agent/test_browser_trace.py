import unittest

import browser_trace


class _FakeTracing:
    def __init__(self, fail_on_start_chunk=False, fail_on_stop_chunk=False):
        self.chunks_started = []
        self.chunks_stopped = []
        self._fail_on_start_chunk = fail_on_start_chunk
        self._fail_on_stop_chunk = fail_on_stop_chunk

    async def start_chunk(self, name):
        if self._fail_on_start_chunk:
            raise RuntimeError("boom on start")
        self.chunks_started.append(name)

    async def stop_chunk(self, path=None):
        if self._fail_on_stop_chunk:
            raise RuntimeError("boom")
        self.chunks_stopped.append(path)


class _FakeContext:
    def __init__(self, fail_on_start_chunk=False, fail_on_stop_chunk=False):
        self.tracing = _FakeTracing(fail_on_start_chunk=fail_on_start_chunk, fail_on_stop_chunk=fail_on_stop_chunk)


class BrowserTraceTest(unittest.IsolatedAsyncioTestCase):
    async def test_start_chunk_calls_tracing_start_chunk_with_name(self):
        context = _FakeContext()
        await browser_trace.start_chunk(context, name="feature-action")
        self.assertEqual(context.tracing.chunks_started, ["feature-action"])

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


if __name__ == "__main__":
    unittest.main()
