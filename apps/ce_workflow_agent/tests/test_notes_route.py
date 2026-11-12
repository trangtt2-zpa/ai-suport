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


class _RequestStub:
    def __init__(self):
        self.session = {}


class NotesRouteTest(unittest.IsolatedAsyncioTestCase):
    async def test_save_note_redirects_to_saved_note(self):
        request = _RequestStub()
        with patch.object(webapp.notesvc, "save_note", return_value={"id": 42}) as save_note:
            response = await webapp.notes_save(
                request,
                title="Release notes",
                body="Theo dõi risk P0",
                note_id="",
                q="risk",
                user="qe",
            )
        self.assertEqual(response.status_code, 303)
        self.assertEqual(response.headers["location"], "/notes?note_id=42&q=risk")
        save_note.assert_called_once_with("qe", "Release notes", "Theo dõi risk P0", None)

    def test_template_exposes_save_and_search_contract(self):
        template = (APP_DIR / "templates" / "notes.html").read_text(encoding="utf-8")
        base = (APP_DIR / "templates" / "base.html").read_text(encoding="utf-8")
        self.assertIn('action="/notes/save"', template)
        self.assertIn('action="/notes"', template)
        self.assertIn('name="title"', template)
        self.assertIn('name="body"', template)
        self.assertIn('href="/notes"', base)


if __name__ == "__main__":
    unittest.main()
