import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from services import service_notes as notesvc


class NotesServiceTest(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_patch = patch.object(notesvc, "DB_PATH", Path(self.temp_dir.name) / "notes.sqlite3")
        self.db_patch.start()

    def tearDown(self):
        self.db_patch.stop()
        self.temp_dir.cleanup()

    def test_create_and_read_note(self):
        created = notesvc.save_note("qe", "Review PCPOP-123", "Kiểm tra callback và retry")
        loaded = notesvc.get_note("qe", created["id"])
        self.assertEqual(loaded["title"], "Review PCPOP-123")
        self.assertEqual(loaded["body"], "Kiểm tra callback và retry")

    def test_update_existing_note(self):
        created = notesvc.save_note("qe", "Tiêu đề cũ", "Nội dung cũ")
        updated = notesvc.save_note("qe", "Tiêu đề mới", "Nội dung mới", created["id"])
        self.assertEqual(updated["id"], created["id"])
        self.assertEqual(updated["title"], "Tiêu đề mới")
        self.assertEqual(len(notesvc.search_notes("qe")), 1)

    def test_searches_title_and_body_case_insensitively(self):
        notesvc.save_note("qe", "Checklist hoàn tiền", "Kiểm tra số dư")
        notesvc.save_note("qe", "Chatbot", "Theo dõi CALLBACK bị trễ")
        self.assertEqual(len(notesvc.search_notes("qe", "HOÀN TIỀN")), 1)
        self.assertEqual(len(notesvc.search_notes("qe", "callback")), 1)

    def test_notes_are_isolated_by_owner(self):
        created = notesvc.save_note("qe-a", "Riêng tư", "Chỉ của A")
        self.assertIsNone(notesvc.get_note("qe-b", created["id"]))
        self.assertEqual(notesvc.search_notes("qe-b"), [])
        with self.assertRaises(notesvc.NotesError):
            notesvc.save_note("qe-b", "Không được sửa", "", created["id"])

    def test_rejects_empty_or_oversized_input(self):
        with self.assertRaises(notesvc.NotesError):
            notesvc.save_note("qe", "", "Nội dung")
        with self.assertRaises(notesvc.NotesError):
            notesvc.search_notes("qe", "x" * (notesvc.MAX_SEARCH_CHARS + 1))


if __name__ == "__main__":
    unittest.main()
