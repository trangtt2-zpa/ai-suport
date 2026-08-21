import unittest

import browser_locator_canary as canary


class _FakeLocator:
    def __init__(self, visible=True, count=0):
        self._visible = visible
        self._count = count

    async def wait_for(self, state="visible", timeout=None):
        if not self._visible:
            raise TimeoutError("not visible")

    async def count(self):
        return self._count


class _FakePage:
    def __init__(self, anchor_visible=True, login_count=0, goto_error=None):
        self._anchor_visible = anchor_visible
        self._login_count = login_count
        self._goto_error = goto_error
        self.goto_calls = []

    async def goto(self, url, wait_until=None):
        self.goto_calls.append(url)
        if self._goto_error:
            raise self._goto_error

    def get_by_role(self, role, name=None, exact=False):
        return _FakeLocator(visible=self._anchor_visible)

    def locator(self, selector):
        return _FakeLocator(visible=self._anchor_visible)

    def get_by_text(self, text, exact=False):
        return _FakeLocator(count=self._login_count)


def _fake_module(locate=None):
    return {
        "name": "x", "url": "https://example.test/x", "anchor_description": "nút X",
        "locate": locate or (lambda page: page.get_by_role("button", name="X")),
    }


class ClassifyModuleTest(unittest.IsolatedAsyncioTestCase):
    async def test_ok_when_anchor_visible(self):
        page = _FakePage(anchor_visible=True)
        result = await canary._classify_module(page, _fake_module(), timeout_ms=10)
        self.assertEqual(result["status"], "ok")
        self.assertEqual(result["name"], "x")
        self.assertEqual(result["url"], "https://example.test/x")
        self.assertEqual(page.goto_calls, ["https://example.test/x"])

    async def test_not_logged_in_when_anchor_missing_and_login_present(self):
        page = _FakePage(anchor_visible=False, login_count=1)
        result = await canary._classify_module(page, _fake_module(), timeout_ms=10)
        self.assertEqual(result["status"], "not_logged_in")

    async def test_drift_when_anchor_missing_and_no_login_indicator(self):
        page = _FakePage(anchor_visible=False, login_count=0)
        result = await canary._classify_module(page, _fake_module(), timeout_ms=10)
        self.assertEqual(result["status"], "drift")
        self.assertIn("nút X", result["detail"])

    async def test_error_when_goto_raises(self):
        page = _FakePage(goto_error=RuntimeError("net::ERR_CONNECTION_REFUSED"))
        result = await canary._classify_module(page, _fake_module(), timeout_ms=10)
        self.assertEqual(result["status"], "error")
        self.assertIn("Lỗi điều hướng", result["detail"])

    async def test_locate_uses_css_locator_when_module_specifies_it(self):
        page = _FakePage(anchor_visible=True)
        module = _fake_module(locate=lambda p: p.locator('[id="type"]'))
        result = await canary._classify_module(page, module, timeout_ms=10)
        self.assertEqual(result["status"], "ok")


class BuildResponseTest(unittest.TestCase):
    def test_collapses_when_all_five_not_logged_in(self):
        results = [{"name": n, "status": "not_logged_in"} for n in
                   ["outapp", "userquery", "tpe", "freeze", "recovery"]]
        response = canary._build_response(results)
        self.assertTrue(response["collapsed"])
        self.assertIn("Chưa đăng nhập", response["message"])
        self.assertEqual(response["results"], results)

    def test_does_not_collapse_on_mixed_statuses(self):
        results = [{"name": "outapp", "status": "ok"},
                   {"name": "userquery", "status": "not_logged_in"}]
        response = canary._build_response(results)
        self.assertFalse(response["collapsed"])
        self.assertIsNone(response["message"])
        self.assertEqual(response["results"], results)

    def test_does_not_collapse_on_empty_results(self):
        response = canary._build_response([])
        self.assertFalse(response["collapsed"])


class ModulesTableTest(unittest.TestCase):
    def test_covers_exactly_the_5_action_modules(self):
        names = [m["name"] for m in canary.MODULES]
        self.assertEqual(sorted(names), ["freeze", "outapp", "recovery", "tpe", "userquery"])

    def test_each_module_url_is_a_non_empty_string(self):
        for module in canary.MODULES:
            self.assertIsInstance(module["url"], str)
            self.assertTrue(module["url"])


if __name__ == "__main__":
    unittest.main()
