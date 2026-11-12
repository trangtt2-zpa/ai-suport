import json
import sys
import unittest
from io import BytesIO
from pathlib import Path
from unittest.mock import patch, MagicMock
from urllib.error import HTTPError

APP_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(APP_DIR))

from services import service_http_bank_binding as bankbindsvc  # noqa: E402


def _fake_response(payload: dict):
    resp = MagicMock()
    resp.read.return_value = json.dumps(payload).encode("utf-8")
    resp.__enter__.return_value = resp
    resp.__exit__.return_value = False
    return resp


def _fake_raw_response(raw: bytes):
    resp = MagicMock()
    resp.read.return_value = raw
    resp.__enter__.return_value = resp
    resp.__exit__.return_value = False
    return resp


class BankBindingConfigTest(unittest.TestCase):
    def setUp(self):
        self.original = bankbindsvc.BANK_SIMULATOR_BASIC_AUTH
        bankbindsvc.BANK_SIMULATOR_BASIC_AUTH = ""

    def tearDown(self):
        bankbindsvc.BANK_SIMULATOR_BASIC_AUTH = self.original

    def test_link_card_bank_requires_basic_auth_configured(self):
        with self.assertRaises(bankbindsvc.BankBindingError):
            bankbindsvc.link_card_bank("zlp-fake", "84900000000", "012345678901", "VIETIN_CARD")

    def test_link_card_bank_rejects_unknown_bank(self):
        bankbindsvc.BANK_SIMULATOR_BASIC_AUTH = "Basic fake"
        with self.assertRaises(bankbindsvc.BankBindingError):
            bankbindsvc.link_card_bank("zlp-fake", "84900000000", "012345678901", "NOT_A_BANK")


class BankBindingFlowTest(unittest.TestCase):
    def setUp(self):
        self.original = bankbindsvc.BANK_SIMULATOR_BASIC_AUTH
        bankbindsvc.BANK_SIMULATOR_BASIC_AUTH = "Basic fake"

    def tearDown(self):
        bankbindsvc.BANK_SIMULATOR_BASIC_AUTH = self.original

    def test_link_card_bank_success_full_flow(self):
        responses = [
            _fake_response({"data": {"token": "bank-token-1"}}),  # gen bank token
            _fake_response([{"accountNo": "9704150000000001"}]),  # gen virtual card
            _fake_response({"data": {"zp_trans_id": "trans-1"}}),  # bind
            _fake_response(  # poll link-status -> extra_info with actiontype=1
                {"data": {"extra_info": json.dumps({"actiontype": 1})}}
            ),
            _fake_response({}),  # verify-otp
            _fake_response({"data": {"status": {"code": 1}}}),  # poll link-status -> success
        ]
        with patch.object(bankbindsvc.urllib.request, "urlopen", side_effect=responses), \
             patch.object(bankbindsvc.time, "sleep"):
            result = bankbindsvc.link_card_bank(
                "zlp-fake", "84900000000", "012345678901", "VIETIN_CARD"
            )
        self.assertEqual(result, {
            "account_no": "9704150000000001", "bank_code": "VTB", "bank_name": "VIETIN_CARD",
        })

    def test_link_card_bank_sends_get_params_as_query_string(self):
        # Finding 1 regression guard: GET requests (poll link-status x2, verify-otp) phải gửi
        # payload qua query string, KHÔNG qua body — server chỉ đọc GET params từ query string.
        # POST requests (login, gen_banks, bind) vẫn phải JSON-encode payload vào body, không có
        # query string phụ trội. Test này bắt lỗi bằng cách inspect chính các Request object được
        # truyền cho urlopen, thay vì chỉ assert trên return value như các test khác.
        responses = [
            _fake_response({"data": {"token": "bank-token-1"}}),  # gen bank token
            _fake_response([{"accountNo": "9704150000000001"}]),  # gen virtual card
            _fake_response({"data": {"zp_trans_id": "trans-1"}}),  # bind
            _fake_response(  # poll link-status -> extra_info with actiontype=1
                {"data": {"extra_info": json.dumps({"actiontype": 1})}}
            ),
            _fake_response({}),  # verify-otp
            _fake_response({"data": {"status": {"code": 1}}}),  # poll link-status -> success
        ]
        with patch.object(bankbindsvc.urllib.request, "urlopen", side_effect=responses) as mock_urlopen, \
             patch.object(bankbindsvc.time, "sleep"):
            bankbindsvc.link_card_bank(
                "zlp-fake", "84900000000", "012345678901", "VIETIN_CARD"
            )

        requests_sent = [call_args.args[0] for call_args in mock_urlopen.call_args_list]
        self.assertEqual(len(requests_sent), 6)

        post_requests = [r for r in requests_sent if r.get_method() == "POST"]
        get_requests = [r for r in requests_sent if r.get_method() == "GET"]
        self.assertEqual(len(post_requests), 3)  # login, gen_banks, bind
        self.assertEqual(len(get_requests), 3)  # poll link-status x2, verify-otp

        for req in post_requests:
            self.assertIsNotNone(req.data)
            json.loads(req.data.decode("utf-8"))  # body must be valid JSON
            self.assertNotIn("?", req.full_url)

        for req in get_requests:
            self.assertIsNone(req.data)

        get_urls = [req.full_url for req in get_requests]
        self.assertTrue(any("bank_code=VTB" in url for url in get_urls))
        self.assertTrue(any("zp_trans_id=trans-1" in url for url in get_urls))

    def test_link_card_bank_raises_on_unsupported_actiontype(self):
        responses = [
            _fake_response({"data": {"token": "bank-token-1"}}),
            _fake_response([{"accountNo": "9704150000000001"}]),
            _fake_response({"data": {"zp_trans_id": "trans-1"}}),
            _fake_response(
                {"data": {"extra_info": json.dumps({"actiontype": 2})}}
            ),
        ]
        with patch.object(bankbindsvc.urllib.request, "urlopen", side_effect=responses), \
             patch.object(bankbindsvc.time, "sleep"):
            with self.assertRaises(bankbindsvc.BankBindingError):
                bankbindsvc.link_card_bank(
                    "zlp-fake", "84900000000", "012345678901", "VIETIN_CARD"
                )

    def test_link_card_bank_fails_fast_on_negative_bank_status_code(self):
        # Verify thật 2026-08-28: bank có thể trả status.code ÂM (vd -275 "Lỗi xử lý giao dịch
        # tại Ngân hàng") ngay từ lần poll link-status đầu — đây là lỗi TERMINAL, không tự hết dù
        # poll thêm. Phải raise ngay, KHÔNG lãng phí đủ MAX_POLL_TRIES rồi mới báo timeout chung
        # chung che mất lý do thật.
        responses = [
            _fake_response({"data": {"token": "bank-token-1"}}),
            _fake_response([{"accountNo": "9704150000000001"}]),
            _fake_response({"data": {"zp_trans_id": "trans-1"}}),
            _fake_response({"data": {
                "extra_info": "",
                "status": {"code": -275, "message": "Lỗi xử lý giao dịch tại Ngân hàng."},
            }}),
        ]
        with patch.object(bankbindsvc.urllib.request, "urlopen", side_effect=responses) as mock_urlopen, \
             patch.object(bankbindsvc.time, "sleep"):
            with self.assertRaises(bankbindsvc.BankBindingError) as ctx:
                bankbindsvc.link_card_bank(
                    "zlp-fake", "84900000000", "012345678901", "VIETIN_CARD"
                )
        self.assertIn("-275", str(ctx.exception))
        # 4 request tổng cộng (login, gen_banks, bind, 1 lần poll duy nhất) — KHÔNG lặp lại poll
        # tới MAX_POLL_TRIES vì đã raise ngay ở lần đầu.
        self.assertEqual(mock_urlopen.call_count, 4)

    def test_poll_link_status_raises_after_max_tries(self):
        responses = [
            _fake_response({"data": {"token": "bank-token-1"}}),
            _fake_response([{"accountNo": "9704150000000001"}]),
            _fake_response({"data": {"zp_trans_id": "trans-1"}}),
        ] + [_fake_response({"data": {}})] * bankbindsvc.MAX_POLL_TRIES
        with patch.object(bankbindsvc.urllib.request, "urlopen", side_effect=responses), \
             patch.object(bankbindsvc.time, "sleep"):
            with self.assertRaises(bankbindsvc.BankBindingError):
                bankbindsvc.link_card_bank(
                    "zlp-fake", "84900000000", "012345678901", "VIETIN_CARD"
                )

    def test_http_error_raises_bank_binding_error(self):
        http_error = HTTPError(
            url="https://qcsm-adm.zalopay.vn/api/login", code=500, msg="err",
            hdrs=None, fp=BytesIO(b"server error"),
        )
        with patch.object(bankbindsvc.urllib.request, "urlopen", side_effect=http_error):
            with self.assertRaises(bankbindsvc.BankBindingError):
                bankbindsvc.link_card_bank(
                    "zlp-fake", "84900000000", "012345678901", "VIETIN_CARD"
                )

    def test_non_json_response_raises_bank_binding_error(self):
        # Host trả 200 nhưng body không phải JSON (vd trang bảo trì/HTML lỗi) — json.loads()
        # raise json.JSONDecodeError, _request() phải bọc lại thành BankBindingError, không để lọt
        # raw exception ra ngoài.
        non_json_resp = _fake_raw_response(b"<html>Service Unavailable</html>")
        with patch.object(bankbindsvc.urllib.request, "urlopen", side_effect=[non_json_resp]):
            with self.assertRaises(bankbindsvc.BankBindingError):
                bankbindsvc.link_card_bank(
                    "zlp-fake", "84900000000", "012345678901", "VIETIN_CARD"
                )


if __name__ == "__main__":
    unittest.main()
