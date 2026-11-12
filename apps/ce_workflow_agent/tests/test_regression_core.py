import asyncio
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

APP_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(APP_DIR))
os.environ.setdefault("WEB_PASSWORD", "test-password")
os.environ.setdefault("WEB_SECRET_KEY", "test-secret-key")

from automation import freeze_fixture as ffix  # noqa: E402
from automation import regression_core as core  # noqa: E402
from automation import regression_freeze as rf  # noqa: E402
from automation import test_fixture as tfix  # noqa: E402

QC = "https://qc-support.zalopay.vn/ce/master/v4"


def _page():
    page = MagicMock()
    page.screenshot = AsyncMock()
    page.content = AsyncMock(return_value="<html></html>")
    page.context = MagicMock()
    return page


class SharedNamesTest(unittest.TestCase):
    def test_freeze_modules_reexport_core_and_fixture(self):
        self.assertIs(rf.Ctx, core.Ctx)
        self.assertIs(rf.CaseAbort, core.CaseAbort)
        self.assertIs(ffix.FixtureError, tfix.FixtureError)
        self.assertIs(ffix.FreezeFixture, tfix.UserFixture)
        self.assertIsInstance(ffix.fixture, tfix.UserFixture)

    def test_non_qc_reason(self):
        self.assertIsNone(core.non_qc_reason(QC, "TC-MR"))
        reason = core.non_qc_reason("https://support.zalopay.vn/ce", "TC-MR")
        self.assertIn("TC-MR", reason)
        self.assertIn("qc-", reason)


class CoreRunCaseTest(unittest.IsolatedAsyncioTestCase):
    async def _run(self, fn, **kw):
        opts = dict(fixture=MagicMock(), open_page=AsyncMock(return_value=_page()), cs_url=QC,
                    label="TC-XX", trace_name="t", debug_prefix=Path("/tmp/_debug_core_test"),
                    timeout_s=5, dump_timeout_s=1)
        opts.update(kw)
        with patch.object(core.browser_trace, "traced_action", MagicMock(return_value=_Null())):
            return await core.run_case("TC-XX-1", {"TC-XX-1": fn}, **opts)

    async def test_pass_and_fail(self):
        async def ok(ctx):
            ctx.check("a", 1, 1)

        async def bad(ctx):
            ctx.check("a", 1, 2)
        self.assertEqual((await self._run(ok))["status"], "pass")
        r = await self._run(bad)
        self.assertEqual(r["status"], "fail")
        self.assertIn("mong đợi: 1", r["actual"])

    async def test_fixture_error_reported_as_prep_failure(self):
        async def fn(ctx):
            raise tfix.FixtureError("Chuẩn bị dữ liệu thất bại ở bước set KYC: x")
        r = await self._run(fn)
        self.assertEqual(r["status"], "fail")
        self.assertIn("set KYC", r["actual"])

    async def test_refuses_non_qc_without_opening_browser(self):
        opener = AsyncMock()

        async def fn(ctx):
            ctx.check("a", 1, 1)
        r = await self._run(fn, cs_url="https://support.zalopay.vn/ce", open_page=opener)
        self.assertEqual(r["status"], "fail")
        opener.assert_not_called()

    async def test_on_finish_called(self):
        done = MagicMock()

        async def fn(ctx):
            ctx.check("a", 1, 1)
        await self._run(fn, on_finish=done)
        done.assert_called_once()

    async def test_runs_share_one_lock_across_features(self):
        active, peak = [0], [0]

        async def fn(ctx):
            active[0] += 1
            peak[0] = max(peak[0], active[0])
            await asyncio.sleep(0.05)
            active[0] -= 1
            ctx.check("a", 1, 1)
        await asyncio.gather(self._run(fn, label="TC-FB"), self._run(fn, label="TC-MR"))
        self.assertEqual(peak[0], 1)


class DebugFilesPerCaseTest(unittest.IsolatedAsyncioTestCase):
    async def test_debug_dump_filenames_include_tc_id_so_run_all_does_not_overwrite(self):
        # Review Final findings 2026-10-05: debug_prefix cố định 1 path/feature nên "Run tất cả"
        # chạy nhiều case liên tiếp, case lỗi sau đè screenshot/HTML của case lỗi trước.
        async def bad(ctx):
            raise RuntimeError("boom")

        with tempfile.TemporaryDirectory() as d:
            prefix = Path(d) / "_debug_recovery_regression"
            with patch.object(core.browser_trace, "traced_action", MagicMock(return_value=_Null())):
                await core.run_case("TC-MR-052", {"TC-MR-052": bad}, fixture=MagicMock(),
                                    open_page=AsyncMock(return_value=_page()), cs_url=QC,
                                    label="TC-MR", trace_name="recovery-regression",
                                    debug_prefix=prefix, timeout_s=5, dump_timeout_s=1)
                await core.run_case("TC-MR-054", {"TC-MR-054": bad}, fixture=MagicMock(),
                                    open_page=AsyncMock(return_value=_page()), cs_url=QC,
                                    label="TC-MR", trace_name="recovery-regression",
                                    debug_prefix=prefix, timeout_s=5, dump_timeout_s=1)
            self.assertTrue((Path(d) / "_debug_recovery_regression_TC-MR-052.html").exists())
            self.assertTrue((Path(d) / "_debug_recovery_regression_TC-MR-054.html").exists())


class _Null:
    async def __aenter__(self):
        return None

    async def __aexit__(self, *a):
        return False


class FixtureCashResponseTest(unittest.TestCase):
    def test_fresh_user_keeps_cash_response(self):
        ulc, nfc, bkk = MagicMock(), MagicMock(), MagicMock()
        ulc.register_by_phone.return_value = "261005000000001"
        bkk.add_cash.return_value = {"returncode": 1, "transid": 261005000000777}
        fx = tfix.UserFixture(ulc=ulc, nfc=nfc, bkk=bkk)
        uid = fx.fresh_user(100_000)
        self.assertEqual(fx.cash_responses[uid]["transid"], 261005000000777)
        self.assertEqual(tfix.trans_id_of(fx.cash_responses[uid]), "261005000000777")

    def test_trans_id_of_nested_and_missing(self):
        self.assertEqual(tfix.trans_id_of({"data": {"zp_trans_id": "261005000000888"}}), "261005000000888")
        self.assertIsNone(tfix.trans_id_of({"returncode": 1}))

    def test_trans_id_of_rejects_substring_key_match_like_transtype(self):
        # Review Final findings 2026-10-05: cũ khớp bất kỳ khoá CHỨA "trans" — "transtype": 1 (đủ
        # chữ số) từng bị đọc nhầm thành TransID.
        self.assertIsNone(tfix.trans_id_of({"transtype": "261005000000777"}))

    def test_trans_id_of_rejects_value_under_12_digits(self):
        self.assertIsNone(tfix.trans_id_of({"transid": "12345"}))

    def test_trans_id_of_accepts_exact_key_names_case_insensitive(self):
        self.assertEqual(tfix.trans_id_of({"TransID": "261005000000777"}), "261005000000777")
        self.assertEqual(tfix.trans_id_of({"ZPTransId": "261005000000888"}), "261005000000888")

    def test_fresh_user_error_includes_user_id_when_step_after_register_fails(self):
        # Review Final findings 2026-10-05: đăng ký user thành công nhưng KYC/NFC/nạp tiền lỗi thì
        # message cũ không có user_id, mất dấu vết user rác trên QC.
        ulc, nfc, bkk = MagicMock(), MagicMock(), MagicMock()
        ulc.register_by_phone.return_value = "261005000000002"
        ulc.set_identity_profile.side_effect = RuntimeError("KYC lỗi")
        fx = tfix.UserFixture(ulc=ulc, nfc=nfc, bkk=bkk)
        with self.assertRaises(tfix.FixtureError) as cm:
            fx.fresh_user(100_000)
        self.assertIn("261005000000002", str(cm.exception))


if __name__ == "__main__":
    unittest.main()
