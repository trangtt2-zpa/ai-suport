import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch


APP_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(APP_DIR))

from services import service_teams as teams  # noqa: E402


class TeamsEvidenceServiceTest(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.original_cache_path = teams.CACHE_PATH
        teams.CACHE_PATH = Path(self.temp_dir.name) / "teams.sqlite3"

    def tearDown(self):
        teams.CACHE_PATH = self.original_cache_path
        self.temp_dir.cleanup()

    def test_team_channel_requires_ce_and_bug_signals(self):
        channel_source = {"domain_hint": ""}
        self.assertTrue(
            teams._is_ce_bug("PCPOP-100 submit ticket bị lỗi production", channel_source)
        )
        self.assertFalse(
            teams._is_ce_bug("Payment production có incident", channel_source)
        )
        self.assertFalse(
            teams._is_ce_bug("CXM release thành công", channel_source)
        )

    def test_ce_group_hint_still_requires_bug_signal(self):
        cstool_source = {"domain_hint": "cstool"}
        self.assertTrue(teams._is_ce_bug("Không thể mở ticket", cstool_source))
        self.assertFalse(teams._is_ce_bug("Cảm ơn cả nhà", cstool_source))

    @patch.object(teams, "_oauth_token", return_value="token")
    @patch.object(teams, "_source_messages")
    def test_sync_drops_sender_and_searches_relevant_evidence(
        self,
        source_messages,
        _oauth_token,
    ):
        source_messages.return_value = [{
            "id": "m1",
            "createdDateTime": "2099-01-01T00:00:00Z",
            "webUrl": "https://teams.example/message/m1",
            "from": {"user": {"displayName": "Should not be stored"}},
            "body": {"content": "<p>Submit ticket bị lỗi timeout PCPOP-100</p>"},
        }]

        result = teams.sync_sources()

        self.assertEqual(result["saved"], len(teams.SOURCES))
        with teams._connection() as connection:
            stored = connection.execute(
                "SELECT body FROM teams_ce_evidence LIMIT 1"
            ).fetchone()[0]
        self.assertNotIn("Should not be stored", stored)

        evidence, searched, gap = teams.search_evidence(
            {"key": "PCPOP-100", "summary": "Submit ticket timeout"},
            ["submit", "ticket", "timeout"],
        )
        self.assertTrue(searched)
        self.assertEqual(gap, "")
        self.assertTrue(evidence)
        self.assertEqual(evidence[0]["kind"], "Microsoft Teams")


if __name__ == "__main__":
    unittest.main()
