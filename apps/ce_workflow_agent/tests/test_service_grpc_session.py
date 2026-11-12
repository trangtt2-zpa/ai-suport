import sys
import unittest
from pathlib import Path
from unittest.mock import patch, MagicMock

APP_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(APP_DIR))
sys.path.insert(0, str(APP_DIR / "grpc_stubs"))

from services import service_grpc_session as sessvc  # noqa: E402
import session_service_20231031_pb2 as pb2  # noqa: E402


class SessionServiceTest(unittest.TestCase):
    def setUp(self):
        self.addr = sessvc.GRPC_ADDR
        self.client_id = sessvc.GRPC_CLIENT_ID
        self.client_key = sessvc.GRPC_CLIENT_KEY
        sessvc.GRPC_ADDR = "fake-session-host:443"
        sessvc.GRPC_CLIENT_ID = "fake-id"
        sessvc.GRPC_CLIENT_KEY = "fake-key"

    def tearDown(self):
        sessvc.GRPC_ADDR = self.addr
        sessvc.GRPC_CLIENT_ID = self.client_id
        sessvc.GRPC_CLIENT_KEY = self.client_key

    def test_create_session_requires_addr_configured(self):
        sessvc.GRPC_ADDR = ""
        with self.assertRaises(sessvc.SessionServiceError):
            sessvc.create_session("260101000000001")

    def test_create_session_requires_credentials_configured(self):
        sessvc.GRPC_CLIENT_ID = ""
        with self.assertRaises(sessvc.SessionServiceError):
            sessvc.create_session("260101000000001")

    def test_create_session_returns_session_id_as_zlp_token(self):
        fake_response = pb2.Session(id="fake-zlp-token-123", zalopay_id="260101000000001")
        fake_stub = MagicMock()
        fake_stub.CreateSession.return_value = fake_response
        fake_channel = MagicMock()
        fake_channel.__enter__.return_value = fake_channel
        fake_channel.__exit__.return_value = False
        with patch.object(sessvc, "_channel", return_value=fake_channel), \
             patch.object(sessvc.pb2_grpc, "SessionServiceStub", return_value=fake_stub):
            token = sessvc.create_session("260101000000001")
        self.assertEqual(token, "fake-zlp-token-123")
        request_sent = fake_stub.CreateSession.call_args[0][0]
        self.assertEqual(request_sent.zalopay_id, "260101000000001")
        self.assertEqual(request_sent.meta.platform, "ZPI")


if __name__ == "__main__":
    unittest.main()
