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


class _RequestStub:
    def __init__(self, form_data):
        self.session = {}
        self._form_data = form_data

    async def form(self):
        return self._form_data


class TestDataFactoryRouteTest(unittest.IsolatedAsyncioTestCase):
    async def test_create_pack_route_collects_feature_parameters(self):
        request = _RequestStub({
            "scenario_id": "Case 1",
            "environment": "qc",
            "ttl_hours": "24",
            "param_user_id": "123456",
            "param_amount": "10000",
        })
        schema = {
            "fields": [{"key": "user_id"}, {"key": "amount"}],
        }
        pack = {"pack_id": "TDF-20260731-ABC12345"}
        with (
            patch.object(webapp.tdfsvc, "schema_for", return_value=schema),
            patch.object(webapp.tdfsvc, "create_pack", return_value=pack) as create_pack,
        ):
            response = await webapp.feature_create_test_data_pack(
                request,
                slug="freeze-balance",
                user="qe",
            )

        self.assertEqual(response.status_code, 303)
        self.assertIn("tab=datatest", response.headers["location"])
        self.assertIn("pack=TDF-20260731-ABC12345", response.headers["location"])
        self.assertEqual(create_pack.call_args.args[5], {
            "user_id": "123456",
            "amount": "10000",
        })


if __name__ == "__main__":
    unittest.main()
