import os
import re
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

APP_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(APP_DIR))
os.environ.setdefault("WEB_PASSWORD", "test-password")
os.environ.setdefault("WEB_SECRET_KEY", "test-secret-key")

import app as webapp  # noqa: E402
from routers import data_test as data_test_routes  # noqa: E402


class DataTestDefaultValuesTest(unittest.TestCase):
    def test_random_phone_is_valid_vn_mobile_in_84_format(self):
        for _ in range(200):
            phone = webapp._random_test_phone()
            self.assertRegex(phone, r"^84\d{9}$")
            self.assertIn(phone[2:4], webapp.VN_MOBILE_PREFIXES)

    def test_random_identity_number_follows_cccd_format(self):
        for _ in range(200):
            idn = webapp._random_identity_number()
            self.assertRegex(idn, r"^\d{12}$")
            self.assertTrue(1 <= int(idn[:3]) <= 96, idn)          # mã tỉnh 001-096
            century = idn[3]
            self.assertIn(century, "0123")                          # thế kỷ + giới tính
            yy = int(idn[4:6])
            if century in "01":
                self.assertTrue(60 <= yy <= 99, idn)                # sinh 1960-1999
            else:
                self.assertTrue(0 <= yy <= 6, idn)                  # sinh 2000-2006 (đủ 18 tuổi)

    def test_values_change_between_calls(self):
        self.assertGreater(len({webapp._random_test_phone() for _ in range(20)}), 1)
        self.assertGreater(len({webapp._random_identity_number() for _ in range(20)}), 1)


class _RequestStub:
    def __init__(self):
        self.session = {}


class DataTestPagePrefillTest(unittest.TestCase):
    def test_page_prefills_phone_identity_and_pin(self):
        captured = {}

        def fake_render(request, template, **ctx):
            captured.update(ctx)
            return ctx
        with patch.object(data_test_routes, "render", side_effect=fake_render):
            webapp._render_data_test_page(_RequestStub())
        self.assertRegex(captured["default_phone"], r"^84\d{9}$")
        self.assertRegex(captured["default_identity"], r"^\d{12}$")
        self.assertEqual(captured["default_pin"], "111111")

    def test_template_uses_defaults_as_editable_values(self):
        t = (APP_DIR / "templates" / "data_test.html").read_text(encoding="utf-8")
        for field_id in ("quick-phone", "grpc-phone"):
            self.assertRegex(t, rf'id="{field_id}"[^>]*value="{{{{ default_phone }}}}"')
        for field_id in ("quick-pin", "grpc-pin"):
            self.assertRegex(t, rf'id="{field_id}"[^>]*value="{{{{ default_pin }}}}"')
        self.assertRegex(t, r'id="quick-identity"[^>]*value="\{\{ default_identity \}\}"')
        self.assertRegex(t, r'id="kyc-identity-number"[^>]*value="\{\{ grpc_identity_number or default_identity \}\}"')
        # Số tiền mặc định: nạp ví 20.000đ, gửi MMF 10.000đ (sửa được).
        self.assertRegex(t, r'id="bkk-amount"[^>]*value="20000"')
        self.assertRegex(t, r'id="mmf-amount"[^>]*value="10000"')
        # Không khoá ô: người dùng vẫn sửa được.
        for field_id in ("quick-phone", "quick-pin", "quick-identity", "grpc-phone", "grpc-pin"):
            tag = re.search(rf'<input id="{field_id}"[^>]*>', t, re.S).group(0)
            self.assertNotIn("readonly", tag)
            self.assertNotIn("disabled", tag)


if __name__ == "__main__":
    unittest.main()
