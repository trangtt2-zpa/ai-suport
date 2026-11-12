import unittest
from types import SimpleNamespace

from automation import browser_shared_session as shared_session

ROOT = "https://qc-support.zalopay.vn/ce/master/v4"


class OnCsHostTest(unittest.TestCase):
    def test_true_on_cs_tool_pages(self):
        for url in (ROOT, "https://qc-support.zalopay.vn/ce/master/v4/ce_loopup/account-info?x=1"):
            self.assertTrue(shared_session.on_cs_host(SimpleNamespace(url=url), ROOT), url)

    def test_false_on_sso_login_pages(self):
        for url in ("https://login.microsoftonline.com/common/oauth2/authorize", "about:blank", ""):
            self.assertFalse(shared_session.on_cs_host(SimpleNamespace(url=url), ROOT), url)


if __name__ == "__main__":
    unittest.main()
