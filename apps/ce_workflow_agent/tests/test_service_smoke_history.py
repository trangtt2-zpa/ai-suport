import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

APP_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(APP_DIR))

from services import service_smoke_history as hist  # noqa: E402


def _resp(*pairs, collapsed=False):
    return {"collapsed": collapsed, "results": [{"name": n, "status": s, "elapsed_ms": 5, "detail": ""} for n, s in pairs]}


class SmokeHistoryTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        patcher = patch.object(hist, "HISTORY_FILE", Path(self.tmp.name) / "h.jsonl")
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_overall_status(self):
        self.assertEqual(hist.overall_status(_resp(("a", "ok"), ("b", "ok"))), "ok")
        self.assertEqual(hist.overall_status(_resp(("a", "not_logged_in"), collapsed=True)), "not_logged_in")
        self.assertEqual(hist.overall_status(_resp(("a", "ok"), ("b", "not_logged_in"))), "not_logged_in")
        self.assertEqual(hist.overall_status(_resp(("a", "ok"), ("b", "drift"))), "problem")
        self.assertEqual(hist.overall_status(_resp(("a", "error"), ("b", "not_logged_in"))), "problem")
        self.assertEqual(hist.overall_status({"results": []}), "problem")

    def test_record_and_recent_newest_first(self):
        hist.record(_resp(("tpe", "ok")), source="cli")
        hist.record(_resp(("tpe", "drift")), source="web")
        rows = hist.recent()
        self.assertEqual([r["source"] for r in rows], ["web", "cli"])
        self.assertEqual(rows[0]["overall"], "problem")
        self.assertEqual(rows[0]["modules"]["tpe"]["status"], "drift")

    def test_recent_skips_corrupt_lines(self):
        hist.record(_resp(("tpe", "ok")))
        with hist.HISTORY_FILE.open("a", encoding="utf-8") as f:
            f.write("{không phải json\n")
        self.assertEqual(len(hist.recent()), 1)

    def test_trim_keeps_latest(self):
        with patch.object(hist, "MAX_KEEP", 3):
            for _ in range(5):
                hist.record(_resp(("tpe", "ok")))
        self.assertEqual(len(hist.HISTORY_FILE.read_text().splitlines()), 3)

    def test_recent_empty_when_no_file(self):
        self.assertEqual(hist.recent(), [])


if __name__ == "__main__":
    unittest.main()
