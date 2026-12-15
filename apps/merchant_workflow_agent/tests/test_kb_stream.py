import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

import app as webapp
from services import llm


class TestLoginRequired(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(webapp.app)

    def test_kb_redirects_to_login_when_not_authenticated(self):
        resp = self.client.get("/kb", follow_redirects=False)
        self.assertEqual(resp.status_code, 302)
        self.assertTrue(resp.headers["location"].startswith("/login"))

    def test_login_wrong_password_flashes_error(self):
        resp = self.client.post(
            "/login", data={"username": "admin", "password": "wrong", "next": "/kb"},
            follow_redirects=False,
        )
        self.assertEqual(resp.status_code, 302)
        self.assertTrue(resp.headers["location"].startswith("/login"))

    def test_login_rejects_open_redirect_via_next(self):
        resp = self.client.post(
            "/login",
            data={
                "username": webapp.WEB_USER,
                "password": webapp.WEB_PASSWORD,
                "next": "https://evil.example",
            },
            follow_redirects=False,
        )
        self.assertEqual(resp.status_code, 302)
        location = resp.headers["location"]
        self.assertNotIn("evil.example", location)
        self.assertEqual(location, "/kb")

    def test_login_rejects_protocol_relative_redirect_via_next(self):
        resp = self.client.post(
            "/login",
            data={
                "username": webapp.WEB_USER,
                "password": webapp.WEB_PASSWORD,
                "next": "//evil.example",
            },
            follow_redirects=False,
        )
        self.assertEqual(resp.status_code, 302)
        location = resp.headers["location"]
        self.assertNotIn("evil.example", location)
        self.assertEqual(location, "/kb")


class TestKbStream(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(webapp.app)
        self.client.post(
            "/login",
            data={"username": webapp.WEB_USER, "password": webapp.WEB_PASSWORD, "next": "/kb"},
        )

    @patch("routers.kb.llm.answer_question_stream")
    @patch("routers.kb.assistant.gather_context")
    def test_stream_emits_sources_delta_done(self, mock_gather, mock_stream):
        mock_gather.return_value = (
            [{"label": "Confluence — Settlement V4", "body": "nội dung", "url": "https://x/1"}],
            [{"id": "1", "title": "Settlement V4", "url": "https://x/1", "space": "PD"}],
        )
        mock_stream.return_value = iter([
            "Đây là câu trả lời.\n",
            f"{llm.SOURCES_MARKER}\n- Confluence — Settlement V4\n",
        ])

        resp = self.client.get("/kb/stream?q=settlement+v4")
        self.assertEqual(resp.status_code, 200)
        body = resp.text
        self.assertIn("event: sources", body)
        self.assertIn("event: delta", body)
        self.assertIn("event: done", body)
        self.assertIn("Settlement V4", body)

    def test_stream_requires_question(self):
        resp = self.client.get("/kb/stream?q=")
        self.assertEqual(resp.status_code, 400)


if __name__ == "__main__":
    unittest.main()
