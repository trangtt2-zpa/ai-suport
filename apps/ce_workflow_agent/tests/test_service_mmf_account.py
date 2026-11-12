import json
import unittest
import urllib.error
from unittest import mock

from services import service_mmf_account as svc


class _Resp:
    def __init__(self, payload):
        self._p = json.dumps(payload).encode()

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def read(self):
        return self._p


def _http_error(code, payload):
    import io
    return urllib.error.HTTPError("u", code, "x", {}, io.BytesIO(json.dumps(payload).encode()))


class EnsureMmfAccountTest(unittest.TestCase):
    def setUp(self):
        patcher = mock.patch.object(svc, "POST_CREATE_DELAY_S", 0)
        patcher.start()
        self.addCleanup(patcher.stop)
        sp = mock.patch.object(svc.sessionsvc, "create_session", return_value="tok")
        sp.start()
        self.addCleanup(sp.stop)

    def test_creates_account_from_identity_info(self):
        sent = {}

        def fake(req, timeout=None):
            if req.get_method() == "GET":
                return _Resp({"code": 0, "data": {"full_name": "A", "id_number": "1", "issued_date": "d",
                                                  "issued_place": "p", "permanent_address": ""}})
            sent.update(json.loads(req.data))
            return _Resp({"code": 0, "message": "OK"})

        with mock.patch("urllib.request.urlopen", fake):
            self.assertEqual(svc.ensure_mmf_account("1")[0], True)
        self.assertEqual(sent["identity_code"], "1")
        self.assertEqual(sent["account_type"], "vietqr_only")

    def test_already_existing_user_is_not_an_error(self):
        def fake(req, timeout=None):
            if req.get_method() == "GET":
                return _Resp({"code": 0, "data": {"full_name": "A", "id_number": "1"}})
            raise _http_error(409, {"code": 6, "details": {"detail_code": 1071}})

        with mock.patch("urllib.request.urlopen", fake):
            created, note = svc.ensure_mmf_account("1")
        self.assertFalse(created)
        self.assertIn("đã có", note)

    def test_missing_identity_reports_reason(self):
        with mock.patch("urllib.request.urlopen", lambda r, timeout=None: _Resp({"code": 0, "data": {}})):
            created, note = svc.ensure_mmf_account("1")
        self.assertFalse(created)
        self.assertIn("eKYC", note)


if __name__ == "__main__":
    unittest.main()
