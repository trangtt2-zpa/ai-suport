# apps/merchant_workflow_agent/tests/test_web_core.py
import sys
import unittest
from fastapi import FastAPI, Request
from fastapi.testclient import TestClient
from starlette.middleware.sessions import SessionMiddleware

from web_core import NotAuthenticated, require_login, flash, pop_flashes, render, templates


def _build_app():
    app = FastAPI()
    app.add_middleware(SessionMiddleware, secret_key="test-secret", session_cookie="mo_test_session")

    @app.exception_handler(NotAuthenticated)
    async def _auth_handler(request: Request, exc: NotAuthenticated):
        from fastapi.responses import RedirectResponse
        return RedirectResponse(url="/login", status_code=302)

    @app.get("/whoami")
    async def whoami(request: Request):
        user = require_login(request)
        return {"user": user}

    @app.get("/set-session")
    async def set_session(request: Request):
        request.session["user"] = "trangtt2"
        return {"ok": True}

    @app.get("/flash-test")
    async def flash_test(request: Request):
        flash(request, "hello", "error")
        return {"ok": True}

    @app.get("/flash-read")
    async def flash_read(request: Request):
        return {"flashes": pop_flashes(request)}

    return app


class TestWebCore(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(_build_app())

    def test_require_login_redirects_when_not_authenticated(self):
        resp = self.client.get("/whoami", follow_redirects=False)
        self.assertEqual(resp.status_code, 302)
        self.assertEqual(resp.headers["location"], "/login")

    def test_require_login_passes_when_authenticated(self):
        self.client.get("/set-session")
        resp = self.client.get("/whoami")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json()["user"], "trangtt2")

    def test_flash_round_trip(self):
        self.client.get("/flash-test")
        resp = self.client.get("/flash-read")
        flashes = resp.json()["flashes"]
        self.assertEqual(len(flashes), 1)
        self.assertEqual(flashes[0]["message"], "hello")
        self.assertEqual(flashes[0]["category"], "error")
        # second read is empty — flashes are popped, not peeked
        resp2 = self.client.get("/flash-read")
        self.assertEqual(resp2.json()["flashes"], [])

    def test_templates_loader_configured(self):
        self.assertIsNotNone(templates.env.loader)


class TestRenderLlmMarkdown(unittest.TestCase):
    def test_renders_markdown_through_normalizer(self):
        import types
        from unittest import mock

        import web_core

        fake_llm = types.ModuleType("services.llm")
        fake_llm.normalize_markdown_lists = lambda text: text  # identity stub; real one is Task 4
        with mock.patch.dict(sys.modules, {"services.llm": fake_llm}):
            html = web_core._render_llm_markdown("**đậm** và dòng 2")
        self.assertIn("<strong>đậm</strong>", html)
        self.assertIn("<p>", html)


if __name__ == "__main__":
    unittest.main()
