import unittest

from playwright.async_api import TimeoutError as PlaywrightTimeoutError

from automation import browser_locator_canary as canary


class _FakeLocator:
    def __init__(self, visible=True, count=0, wait_for_error=None):
        self._visible = visible
        self._count = count
        self._wait_for_error = wait_for_error

    async def wait_for(self, state="visible", timeout=None):
        if self._wait_for_error:
            raise self._wait_for_error
        if not self._visible:
            raise PlaywrightTimeoutError("not visible")

    async def count(self):
        return self._count


class _FakePage:
    def __init__(self, anchor_visible=True, login_count=0, goto_error=None, url=None,
                 anchor_wait_for_error=None):
        self._anchor_visible = anchor_visible
        self._login_count = login_count
        self._goto_error = goto_error
        self._anchor_wait_for_error = anchor_wait_for_error
        self.goto_calls = []
        # Nếu không truyền `url` riêng, mặc định page.url sẽ khớp URL goto() gần nhất — tức là
        # "không bị redirect", giữ đúng behavior cũ (fallback vào probe text "Login") cho các
        # test hiện có không quan tâm tới redirect.
        self._url_override = url
        self.url = ""

    async def goto(self, url, wait_until=None):
        self.goto_calls.append(url)
        self.url = self._url_override if self._url_override is not None else url
        if self._goto_error:
            raise self._goto_error

    def get_by_role(self, role, name=None, exact=False):
        return _FakeLocator(visible=self._anchor_visible, wait_for_error=self._anchor_wait_for_error)

    def locator(self, selector):
        return _FakeLocator(visible=self._anchor_visible, wait_for_error=self._anchor_wait_for_error)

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

    async def test_not_logged_in_when_anchor_missing_and_url_redirected_with_no_login_text(self):
        # Bị redirect sang 1 trang SSO login (VD Microsoft account picker) hiển thị "Sign in",
        # không có text "Login" ở đâu cả — URL lệch khỏi target vẫn phải đủ để nhận diện
        # not_logged_in, tránh 5 false alarm "drift" mỗi khi session hết hạn.
        page = _FakePage(anchor_visible=False, login_count=0,
                          url="https://login.microsoftonline.com/sso?redirect=1")
        result = await canary._classify_module(page, _fake_module(), timeout_ms=10)
        self.assertEqual(result["status"], "not_logged_in")

    async def test_drift_when_anchor_missing_url_matches_target_and_login_text_absent(self):
        # URL vẫn khớp target module (không bị redirect) và không có text "Login" — phải là
        # drift thật, không được bị URL-check ăn nhầm.
        page = _FakePage(anchor_visible=False, login_count=0,
                          url=_fake_module()["url"])
        result = await canary._classify_module(page, _fake_module(), timeout_ms=10)
        self.assertEqual(result["status"], "drift")

    async def test_not_logged_in_when_url_matches_target_but_login_text_present(self):
        # URL không đổi (login prompt hiện ngay trong trang, không redirect) nhưng có text
        # "Login" — vẫn phải fallback đúng sang not_logged_in qua probe text.
        page = _FakePage(anchor_visible=False, login_count=1,
                          url=_fake_module()["url"])
        result = await canary._classify_module(page, _fake_module(), timeout_ms=10)
        self.assertEqual(result["status"], "not_logged_in")

    async def test_error_when_goto_raises(self):
        page = _FakePage(goto_error=RuntimeError("net::ERR_CONNECTION_REFUSED"))
        result = await canary._classify_module(page, _fake_module(), timeout_ms=10)
        self.assertEqual(result["status"], "error")
        self.assertIn("Lỗi điều hướng", result["detail"])

    async def test_error_when_anchor_check_raises_non_timeout_exception(self):
        page = _FakePage(anchor_visible=False, anchor_wait_for_error=RuntimeError("trang crash"))
        result = await canary._classify_module(page, _fake_module(), timeout_ms=10)
        self.assertEqual(result["status"], "error")
        self.assertIn("trang crash", result["detail"])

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
