import json
import os
import unittest
from unittest import mock

from automation import outapp_fixture
from automation import test_fixture as tfx


class FakeUlc:
    def __init__(self):
        self.identity = None

    def register_by_phone(self, phone, pin):
        return "261012000000001"

    def set_identity_profile(self, user_id, identity, full_name=None, birth_year=None):
        self.identity = (user_id, identity)
        self.full_name = full_name
        self.birth_year = birth_year


class FakeNfc:
    def __init__(self):
        self.users = []

    def set_user_nfc(self, user_id):
        self.users.append(user_id)


class FakeBkk:
    def __init__(self, code=1):
        self.code, self.calls = code, []

    def add_cash(self, user_id, amount):
        self.calls.append((user_id, amount))
        return {"returncode": self.code, "returnmessage": "ok"}


class FakeSession:
    def create_session(self, user_id):
        return "tok-" + user_id


class FakeBinder:
    def __init__(self, fail_on=None):
        self.linked, self.fail_on = [], fail_on

    def link_card_bank(self, token, phone, identity, bank, full_name=None):
        if self.fail_on in ("*", bank):
            raise RuntimeError("OTP lỗi")
        self.linked.append((token, phone, identity, bank))
        self.last_full_name = full_name
        return {"bank_name": bank}


def _fixture(bkk=None):
    ulc, nfc = FakeUlc(), FakeNfc()
    return tfx.UserFixture(ulc=ulc, nfc=nfc, bkk=bkk or FakeBkk()), ulc, nfc


class CreateUserTest(unittest.TestCase):
    def test_creates_user_with_kyc_nfc_banks_and_balance(self):
        fx, ulc, nfc = _fixture()
        binder = FakeBinder()
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("OUTAPP_FRESH_USER_BANKS", None)
            os.environ.pop("OUTAPP_FRESH_USER_AMOUNT", None)
            info = outapp_fixture.create_user(None, fx, FakeSession(), binder)
        self.assertEqual(info["user_id"], "261012000000001")
        self.assertEqual(nfc.users, ["261012000000001"])
        self.assertEqual([b[3] for b in binder.linked], list(outapp_fixture.DEFAULT_BANKS))
        self.assertGreater(len(info["banks"]), 3)
        self.assertEqual(fx._bkk.calls, [("261012000000001", 300_000)])
        # cùng số giấy tờ cho Set KYC và Link Bank
        self.assertEqual({b[2] for b in binder.linked}, {ulc.identity[1]})

    def test_env_overrides_banks_and_amount(self):
        fx, _, _ = _fixture()
        binder = FakeBinder()
        with mock.patch.dict(os.environ, {"OUTAPP_FRESH_USER_BANKS": "MB_CARD, TCB_CARD",
                                          "OUTAPP_FRESH_USER_AMOUNT": "500000"}):
            info = outapp_fixture.create_user(None, fx, FakeSession(), binder)
        self.assertEqual(info["banks"], ["MB_CARD", "TCB_CARD"])
        self.assertEqual(info["amount"], 500000)

    def test_failed_bank_falls_back_to_next_candidate(self):
        fx, _, _ = _fixture()
        binder = FakeBinder(fail_on="TCB_CARD")
        with mock.patch.dict(os.environ, {}):
            self._clean_env()
            info = outapp_fixture.create_user(None, fx, FakeSession(), binder)
        self.assertEqual(len(info["banks"]), 4)
        self.assertNotIn("TCB_CARD", info["banks"])
        self.assertIn("bỏ qua bank lỗi: TCB_CARD", info["description"])

    def test_not_enough_banks_reports_user_id(self):
        fx, _, _ = _fixture()
        binder = FakeBinder(fail_on="*")
        with mock.patch.dict(os.environ, {}):
            self._clean_env()
            with self.assertRaises(tfx.FixtureError) as ctx:
                outapp_fixture.create_user(None, fx, FakeSession(), binder)
        self.assertIn("261012000000001", str(ctx.exception))
        self.assertIn("0/4", str(ctx.exception))

    def test_cash_failure_is_not_silent(self):
        fx, _, _ = _fixture(FakeBkk(code=-17))
        with self.assertRaises(tfx.FixtureError) as ctx:
            outapp_fixture.create_user(None, fx, FakeSession(), FakeBinder())
        self.assertIn("returncode=-17", str(ctx.exception))

    def _clean_env(self):
        for k in ("OUTAPP_FRESH_USER_BANKS", "OUTAPP_FRESH_USER_AMOUNT"):
            os.environ.pop(k, None)

    def test_profile_few_banks_for_tc14(self):
        fx, _, _ = _fixture()
        binder = FakeBinder()
        with mock.patch.dict(os.environ, {}):
            self._clean_env()
            info = outapp_fixture.create_user({"bank_count": 2}, fx, FakeSession(), binder)
        self.assertEqual(info["banks"], ["VIETIN_CARD", "MB_CARD"])

    def test_profile_low_balance_ekyc_no_bank_for_tc15(self):
        fx, ulc, nfc = _fixture()
        binder = FakeBinder()
        with mock.patch.dict(os.environ, {}):
            self._clean_env()
            info = outapp_fixture.create_user(
                {"ekyc": True, "bank_count": 0, "amount": 2000}, fx, FakeSession(), binder)
        self.assertEqual(binder.linked, [])
        self.assertEqual(fx._bkk.calls, [("261012000000001", 2000)])
        self.assertEqual(nfc.users, ["261012000000001"])
        self.assertTrue(info["ekyc"])

    def test_profile_not_ekyc_skips_kyc_nfc_for_tc16(self):
        fx, ulc, nfc = _fixture()
        binder = FakeBinder()
        with mock.patch.dict(os.environ, {}):
            self._clean_env()
            info = outapp_fixture.create_user(
                {"ekyc": False, "bank_count": 0, "amount": 2000}, fx, FakeSession(), binder)
        self.assertIsNone(ulc.identity)
        self.assertEqual(nfc.users, [])
        self.assertFalse(info["ekyc"])
        self.assertIn("chưa eKYC", info["description"])

    def test_zero_amount_skips_cash(self):
        fx, _, _ = _fixture()
        with mock.patch.dict(os.environ, {}):
            self._clean_env()
            outapp_fixture.create_user({"bank_count": 0, "amount": 0}, fx, FakeSession(), FakeBinder())
        self.assertEqual(fx._bkk.calls, [])

    def test_invalid_profiles_rejected(self):
        with mock.patch.dict(os.environ, {}):
            self._clean_env()
            with self.assertRaises(tfx.FixtureError):
                outapp_fixture.resolve_profile({"ekyc": False, "bank_count": 2})
            with self.assertRaises(tfx.FixtureError):
                outapp_fixture.resolve_profile({"bank_count": 99})

    def test_get_or_create_reuses_user_per_profile(self):
        import tempfile
        with tempfile.TemporaryDirectory() as d, mock.patch.dict(os.environ, {}):
            self._clean_env()
            pool = os.path.join(d, "pool.json")
            fx, _, _ = _fixture()
            first = outapp_fixture.get_or_create_user(
                {"bank_count": 2}, pool_file=pool, fixture=fx, session=FakeSession(), binder=FakeBinder())
            self.assertFalse(first["reused"])
            fx2, _, _ = _fixture()
            second = outapp_fixture.get_or_create_user(
                {"bank_count": 2}, pool_file=pool, fixture=fx2, session=FakeSession(), binder=FakeBinder())
            self.assertTrue(second["reused"])
            self.assertEqual(second["user_id"], first["user_id"])
            self.assertTrue(second["description"].startswith("tái dùng"))
            self.assertEqual(fx2._bkk.calls, [])  # không nạp tiền / tạo lại

    def test_get_or_create_different_profile_makes_new_user(self):
        import tempfile
        with tempfile.TemporaryDirectory() as d, mock.patch.dict(os.environ, {}):
            self._clean_env()
            pool = os.path.join(d, "pool.json")
            outapp_fixture.get_or_create_user(
                {"bank_count": 2}, pool_file=pool, fixture=_fixture()[0], session=FakeSession(), binder=FakeBinder())
            other = outapp_fixture.get_or_create_user(
                {"bank_count": 0, "amount": 2000}, pool_file=pool, fixture=_fixture()[0],
                session=FakeSession(), binder=FakeBinder())
            self.assertFalse(other["reused"])
            self.assertEqual(len(json.load(open(pool, encoding="utf-8"))), 2)

    def test_full_name_goes_to_kyc_and_bank_link_and_pool_key(self):
        fx, ulc, _ = _fixture()
        binder = FakeBinder()
        with mock.patch.dict(os.environ, {}):
            self._clean_env()
            outapp_fixture.create_user({"bank_count": 1, "full_name": "NGUYEN VAN THU"}, fx, FakeSession(), binder)
            plain = outapp_fixture._pool_key(outapp_fixture.resolve_profile({"bank_count": 1}))
            named = outapp_fixture._pool_key(outapp_fixture.resolve_profile(
                {"bank_count": 1, "full_name": "NGUYEN VAN THU"}))
        self.assertEqual(ulc.full_name, "NGUYEN VAN THU")
        self.assertEqual(binder.last_full_name, "NGUYEN VAN THU")
        self.assertNotEqual(plain, named)
        self.assertNotIn("full_name", plain)

    def test_birth_year_goes_to_kyc_and_pool_key(self):
        fx, ulc, _ = _fixture()
        with mock.patch.dict(os.environ, {}):
            self._clean_env()
            outapp_fixture.create_user({"bank_count": 0, "birth_year": 2012}, fx, FakeSession(), FakeBinder())
            k1 = outapp_fixture._pool_key(outapp_fixture.resolve_profile({"bank_count": 0}))
            k2 = outapp_fixture._pool_key(outapp_fixture.resolve_profile({"bank_count": 0, "birth_year": 2012}))
        self.assertEqual(ulc.birth_year, 2012)
        self.assertNotEqual(k1, k2)

    def test_enabled_flag(self):
        with mock.patch.dict(os.environ, {"OUTAPP_FRESH_USER": "0"}):
            self.assertFalse(outapp_fixture.enabled())
        with mock.patch.dict(os.environ, {"OUTAPP_FRESH_USER": "1"}):
            self.assertTrue(outapp_fixture.enabled())


if __name__ == "__main__":
    unittest.main()
