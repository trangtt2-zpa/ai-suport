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


class _FormRequestStub:
    def __init__(self, form_data):
        self.session = {}
        self._form_data = form_data

    async def form(self):
        return self._form_data


class DataTestLinkBankRouteTest(unittest.IsolatedAsyncioTestCase):
    async def test_missing_required_field_flashes_error_and_redirects(self):
        request = _FormRequestStub({"user_id": "", "phone_number": "84900000000",
                                     "identity_number": "012345678901", "bank": "VIETIN_CARD"})
        response = await webapp.data_test_link_bank(request, user="qe")
        self.assertEqual(response.status_code, 303)
        self.assertEqual(response.headers["location"], "/data-test")
        self.assertEqual(request.session["_flashes"][-1]["category"], "error")

    async def test_success_flow_creates_session_then_links_bank(self):
        request = _FormRequestStub({
            "user_id": "260101000000001", "phone_number": "84900000000",
            "identity_number": "012345678901", "bank": "VIETIN_CARD",
        })
        with patch.object(webapp.sessvc, "create_session", return_value="zlp-fake-token") as create_session, \
             patch.object(
                 webapp.bankbindsvc, "link_card_bank",
                 return_value={"account_no": "9704150000000001", "bank_code": "VTB", "bank_name": "VIETIN_CARD"},
             ) as link_card_bank:
            response = await webapp.data_test_link_bank(request, user="qe")
        self.assertEqual(response.status_code, 303)
        self.assertEqual(response.headers["location"], "/data-test")
        create_session.assert_called_once_with("260101000000001")
        link_card_bank.assert_called_once_with(
            "zlp-fake-token", "84900000000", "012345678901", "VIETIN_CARD",
        )
        self.assertEqual(request.session["_flashes"][-1]["category"], "success")
        self.assertIn("9704150000000001", request.session["_flashes"][-1]["message"])

    async def test_session_service_error_flashes_error(self):
        request = _FormRequestStub({
            "user_id": "260101000000001", "phone_number": "84900000000",
            "identity_number": "012345678901", "bank": "VIETIN_CARD",
        })
        with patch.object(
            webapp.sessvc, "create_session",
            side_effect=webapp.sessvc.SessionServiceError("boom"),
        ):
            response = await webapp.data_test_link_bank(request, user="qe")
        self.assertEqual(response.status_code, 303)
        self.assertEqual(request.session["_flashes"][-1]["category"], "error")

    async def test_bank_binding_error_flashes_error(self):
        request = _FormRequestStub({
            "user_id": "260101000000001", "phone_number": "84900000000",
            "identity_number": "012345678901", "bank": "VIETIN_CARD",
        })
        with patch.object(webapp.sessvc, "create_session", return_value="zlp-fake-token"), \
             patch.object(
                 webapp.bankbindsvc, "link_card_bank",
                 side_effect=webapp.bankbindsvc.BankBindingError("boom"),
             ):
            response = await webapp.data_test_link_bank(request, user="qe")
        self.assertEqual(response.status_code, 303)
        self.assertEqual(request.session["_flashes"][-1]["category"], "error")


if __name__ == "__main__":
    unittest.main()
