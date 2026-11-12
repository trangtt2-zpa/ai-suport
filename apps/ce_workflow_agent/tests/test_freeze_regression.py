import os
import sys
import unittest
from pathlib import Path

APP_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(APP_DIR))
os.environ.setdefault("WEB_PASSWORD", "test-password")
os.environ.setdefault("WEB_SECRET_KEY", "test-secret-key")

from services import service_test_design as tdsvc  # noqa: E402

import tempfile  # noqa: E402
from unittest.mock import MagicMock, patch  # noqa: E402

from automation import freeze_fixture as ffix  # noqa: E402
from automation import test_fixture as tfix  # noqa: E402

import asyncio  # noqa: E402
from unittest.mock import AsyncMock  # noqa: E402

from automation import regression_freeze as rf  # noqa: E402

FREEZE_TD = APP_DIR / "docs" / "features" / "test_design" / "freeze_balance.md"
DOT1 = [f"TC-FB-{n:03d}" for n in (1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 12, 13, 14, 15, 16, 17,
                                    19, 20, 24, 25, 26, 27, 28, 29, 30, 31, 32, 33, 36)]


class ApprovedTestcasesTest(unittest.TestCase):
    def test_reads_only_approved_rows_with_scenario_names(self):
        cases = tdsvc.approved_testcases(FREEZE_TD)
        ids = [c["id"] for c in cases]
        self.assertEqual(len(ids), 58)
        for tc_id in DOT1:
            self.assertIn(tc_id, ids)
        self.assertNotIn("TC-FB-018", ids)  # Chờ PO
        first = cases[0]
        self.assertEqual(first["id"], "TC-FB-001")
        self.assertEqual(first["scenario"], "SC-FB-01.1")
        self.assertEqual(first["scenario_name"], "Tạo phong toả dương khi số tiền không vượt số dư")
        self.assertEqual(first["title"], "Tạo phong toả dương với giá trị mặc định")
        self.assertTrue(first["steps"].startswith("1) Vào Phong toả & Thu hồi"))
        self.assertIn("Đã phong toả", first["expected"])
        self.assertEqual(first["priority"], "P1")

    def test_missing_testcase_table_returns_empty(self):
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "x.md"
            p.write_text("# Tiêu đề\n\n| A | B |\n|---|---|\n| 1 | 2 |\n", encoding="utf-8")
            self.assertEqual(tdsvc.approved_testcases(p), [])


class CategoryTreeTest(unittest.TestCase):
    def test_tree_matches_live_code_table(self):
        tree = tdsvc.category_tree(FREEZE_TD)
        self.assertEqual(list(tree), [
            "Lỗi phát sinh từ bên ngoài", "Lỗi phát sinh nội bộ", "Lỗi phát sinh từ chủ ví",
            "Giao dịch gian lận", "Yêu cầu của cơ quan có thẩm quyền",
        ])
        self.assertEqual(sum(len(d) for d in tree.values()), 10)
        self.assertEqual(sum(len(r) for d in tree.values() for r in d.values()), 19)
        self.assertEqual(tree["Lỗi phát sinh nội bộ"]["FA"], ["Refund nhầm giao dịch", "Refund nhầm số tiền"])
        self.assertEqual(
            tree["Lỗi phát sinh nội bộ"]["OPs"][0],
            "Top up trao giải nhầm số điện thoại User (lỗi của ZP)",
        )


class FreezeFixtureUserTest(unittest.TestCase):
    def _fixture(self):
        ulc, nfc, bkk = MagicMock(), MagicMock(), MagicMock()
        ulc.register_by_phone.side_effect = ["111", "222", "333"]
        bkk.add_cash.return_value = {"returncode": 1, "returnmessage": "Successful"}
        return ffix.FreezeFixture(ulc=ulc, nfc=nfc, bkk=bkk), ulc, nfc, bkk

    def test_add_cash_error_body_with_http_200_raises(self):
        # add_cash() chỉ raise khi lỗi HTTP/kết nối — HTTP 200 với returncode lỗi trả về im lặng.
        fx, _, _, bkk = self._fixture()
        bkk.add_cash.return_value = {"returncode": -17, "returnmessage": "INVALID_CLIENT_SIGNATURE"}
        with self.assertRaisesRegex(ffix.FixtureError,
                                    r"nạp 100000đ.*returncode=-17.*INVALID_CLIENT_SIGNATURE"):
            fx.fresh_user(100_000)
        self.assertEqual(fx.created, [])

    def test_add_cash_non_dict_response_raises(self):
        fx, _, _, bkk = self._fixture()
        bkk.add_cash.return_value = {}
        with self.assertRaisesRegex(ffix.FixtureError, "nạp 100000đ.*returncode=None"):
            fx.fresh_user(100_000)

    def test_register_without_user_id_raises(self):
        fx, ulc, _, _ = self._fixture()
        ulc.register_by_phone.side_effect = [""]
        with self.assertRaisesRegex(ffix.FixtureError, "RegisterByPhone.*không trả user_id"):
            fx.fresh_user()

    def test_fresh_user_registers_kyc_nfc_and_funds(self):
        fx, ulc, nfc, bkk = self._fixture()
        self.assertEqual(fx.fresh_user(100_000), "111")
        ulc.set_identity_profile.assert_called_once()
        nfc.set_user_nfc.assert_called_once_with("111")
        bkk.add_cash.assert_called_once_with("111", 100_000)
        self.assertEqual(fx.created[0]["user_id"], "111")

    def test_zero_amount_skips_add_cash(self):
        fx, _, _, bkk = self._fixture()
        fx.fresh_user(0)
        bkk.add_cash.assert_not_called()

    def test_shared_user_cached_until_dirty(self):
        fx, _, _, _ = self._fixture()
        self.assertEqual(fx.shared_user(), "111")
        self.assertEqual(fx.shared_user(), "111")
        fx.mark_dirty("999")  # user khác: không ảnh hưởng
        self.assertEqual(fx.shared_user(), "111")
        fx.mark_dirty("111")
        self.assertEqual(fx.shared_user(), "222")

    def test_phone_already_exists_retries_with_new_phone(self):
        # Live Task 10 run 2: SĐT ngẫu nhiên trùng user QC có sẵn → ALREADY_EXISTS.
        fx, ulc, _, _ = self._fixture()
        ulc.register_by_phone.side_effect = [
            RuntimeError("RegisterByPhone thất bại: StatusCode.ALREADY_EXISTS — Unknown"), "222"]
        self.assertEqual(fx.fresh_user(), "222")
        phones = [c.args[0] for c in ulc.register_by_phone.call_args_list]
        self.assertEqual(len(phones), 2)
        self.assertNotEqual(phones[0], phones[1])

    def test_phone_already_exists_gives_up_after_limit(self):
        fx, ulc, _, _ = self._fixture()
        ulc.register_by_phone.side_effect = RuntimeError("StatusCode.ALREADY_EXISTS — Unknown")
        with self.assertRaisesRegex(ffix.FixtureError, "RegisterByPhone.*ALREADY_EXISTS"):
            fx.fresh_user()
        self.assertEqual(ulc.register_by_phone.call_count, ffix.REGISTER_ATTEMPTS)

    def test_add_cash_zas_id_not_found_retried(self):
        # Live 2026-10-05 (Thu hồi tiền Task 8 lần 2): user vừa tạo chưa có ZasId ở bookkeeping
        # → "MapDirectoryException ... ZasId not found"; lần nạp sau vài giây thì được.
        fx, _, _, bkk = self._fixture()
        not_found = {"returncode": 0, "returnmessage":
                     "MapDirectoryException: zalopay.exception.MapDirectoryException: ZasId not found"}
        bkk.add_cash.side_effect = [not_found, {"returncode": 1, "returnmessage": "Successful"}]
        with patch.object(tfix, "CASH_RETRY_DELAY_S", 0):
            self.assertEqual(fx.fresh_user(100_000), "111")
        self.assertEqual(bkk.add_cash.call_count, 2)

    def test_add_cash_zas_id_not_found_gives_up_after_limit(self):
        fx, _, _, bkk = self._fixture()
        bkk.add_cash.return_value = {"returncode": 0, "returnmessage": "ZasId not found"}
        with patch.object(tfix, "CASH_RETRY_DELAY_S", 0):
            with self.assertRaisesRegex(ffix.FixtureError, "ZasId not found"):
                fx.fresh_user(100_000)
        self.assertEqual(bkk.add_cash.call_count, tfix.CASH_ATTEMPTS)

    def test_other_add_cash_error_not_retried(self):
        fx, _, _, bkk = self._fixture()
        bkk.add_cash.return_value = {"returncode": -17, "returnmessage": "INVALID_CLIENT_SIGNATURE"}
        with self.assertRaises(ffix.FixtureError):
            fx.fresh_user(100_000)
        self.assertEqual(bkk.add_cash.call_count, 1)

    def test_other_register_error_not_retried(self):
        fx, ulc, _, _ = self._fixture()
        ulc.register_by_phone.side_effect = RuntimeError("StatusCode.UNAVAILABLE — down")
        with self.assertRaises(ffix.FixtureError):
            fx.fresh_user()
        self.assertEqual(ulc.register_by_phone.call_count, 1)

    def test_failure_names_the_step(self):
        fx, _, nfc, _ = self._fixture()
        nfc.set_user_nfc.side_effect = RuntimeError("boom")
        with self.assertRaisesRegex(ffix.FixtureError, "set NFC.*boom"):
            fx.fresh_user()


class FreezeFixtureFilesTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        jpeg = Path(self.tmp.name) / "src.jpg"
        jpeg.write_bytes(b"\xff\xd8\xff\xe0fake-jpeg\xff\xd9")
        self.patchers = [
            patch.object(tfix, "FILES_DIR", Path(self.tmp.name) / "files"),
            patch.object(tfix, "JPEG_SOURCE", jpeg),
        ]
        for p in self.patchers:
            p.start()

    def tearDown(self):
        for p in self.patchers:
            p.stop()
        self.tmp.cleanup()

    def test_doc_files_cover_8_formats_under_3mb(self):
        files = ffix.doc_files()
        self.assertEqual(list(files), ffix.DOC_FORMATS)
        for ext, path in files.items():
            self.assertEqual(path.suffix, "." + ext)
            self.assertTrue(0 < path.stat().st_size < 3_000_000)

    def test_sized_pdfs_have_exact_sizes(self):
        self.assertEqual(ffix.sized_pdf("2.9MB").stat().st_size, 2_900_000)
        self.assertEqual(ffix.sized_pdf("3.1MB").stat().st_size, 3_250_586)
        self.assertTrue(ffix.sized_pdf("2.9MB").read_bytes().startswith(b"%PDF-1.4"))

    def test_invalid_and_png_files(self):
        self.assertEqual([p.suffix for p in ffix.invalid_files()], [".exe", ".zip", ".gif"])
        pngs = ffix.png_files(6)
        self.assertEqual(len({p.read_bytes() for p in pngs}), 6)  # 6 file khác nội dung
        self.assertTrue(all(p.read_bytes().startswith(b"\x89PNG") for p in pngs))

    def test_missing_jpeg_source_raises_fixture_error(self):
        with patch.object(tfix, "JPEG_SOURCE", Path(self.tmp.name) / "none.jpg"):
            with self.assertRaises(ffix.FixtureError):
                ffix.doc_files()


async def _noop_check(ctx):
    ctx.check("x", 1, 1)


def _fake_page():
    page = MagicMock()
    page.screenshot = AsyncMock()
    page.content = AsyncMock(return_value="<html></html>")
    return page


class RunCaseTest(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        # run_case chỉ chạy trên QC — cố định URL để test không phụ thuộc CS_URL của máy chạy.
        p = patch.object(rf.bfsvc, "CS_ROOT_URL", "https://qc-support.zalopay.vn/ce/master/v4")
        p.start()
        self.addCleanup(p.stop)

    async def test_open_page_failure_is_fail_result(self):
        called = []

        async def h(ctx):
            called.append(1)
        with patch.dict(rf.HANDLERS, {"TC-FB-999": h}, clear=False):
            r = await rf.run_case("TC-FB-999", fixture=MagicMock(),
                                  open_page=AsyncMock(side_effect=RuntimeError("launch boom")))
        self.assertEqual(r["status"], "fail")
        self.assertIn("❌ Lỗi mở trình duyệt / đăng nhập CS Tool: launch boom", r["actual"])
        self.assertEqual(called, [])
        self.assertIn("started_at", r)

    async def test_refuses_non_qc_cs_url_without_browser(self):
        open_page = AsyncMock(return_value=_fake_page())
        with patch.dict(rf.HANDLERS, {"TC-FB-999": _noop_check}, clear=False), \
                patch.object(rf.bfsvc, "CS_ROOT_URL", "https://support.zalopay.vn/ce/master/v4"):
            r = await rf.run_case("TC-FB-999", fixture=MagicMock(), open_page=open_page)
        self.assertEqual(r["status"], "fail")
        self.assertIn("chỉ chạy trên QC", r["actual"])
        self.assertIn("support.zalopay.vn", r["actual"])
        open_page.assert_not_called()

    async def test_concurrent_runs_are_serialized(self):
        active, peak = [0], [0]

        async def h(ctx):
            active[0] += 1
            peak[0] = max(peak[0], active[0])
            await asyncio.sleep(0.05)
            active[0] -= 1
            ctx.check("x", 1, 1)
        with patch.dict(rf.HANDLERS, {"TC-FB-999": h}, clear=False), \
                patch.object(rf, "DEBUG_DIR", Path(tempfile.mkdtemp())):
            rs = await asyncio.gather(*(rf.run_case("TC-FB-999", fixture=MagicMock(),
                                                    open_page=AsyncMock(return_value=_fake_page()))
                                        for _ in range(2)))
        self.assertEqual([r["status"] for r in rs], ["pass", "pass"])
        self.assertEqual(peak[0], 1)

    async def test_default_open_page_logs_in_before_case_timer(self):
        # Chờ SSO (tới ~5 phút) không được tính vào timeout 300s của case.
        page = _fake_page()

        async def slow_login(_page):
            await asyncio.sleep(0.2)
        session = MagicMock()
        session.ensure_ready = AsyncMock()
        session.page = page
        with patch.dict(rf.HANDLERS, {"TC-FB-999": _noop_check}, clear=False), \
                patch.object(rf.bfsvc, "_session", session), \
                patch.object(rf.bfsvc, "_ensure_logged_in", AsyncMock(side_effect=slow_login)) as login, \
                patch.object(rf, "CASE_TIMEOUT_S", 0.1):
            r = await rf.run_case("TC-FB-999", fixture=MagicMock())
        self.assertEqual(r["status"], "pass", r["actual"])
        login.assert_awaited_once_with(page)
        session.schedule_idle_close.assert_called_once()

    async def _run(self, fn, fixture=None):
        page = _fake_page()
        with patch.dict(rf.HANDLERS, {"TC-FB-999": fn}, clear=False), \
             patch.object(rf, "DEBUG_DIR", Path(tempfile.mkdtemp())):
            return await rf.run_case("TC-FB-999", fixture=fixture or MagicMock(),
                                     open_page=AsyncMock(return_value=page))

    async def test_all_checks_ok_is_pass(self):
        async def h(ctx):
            ctx.check("Số tiền", "1,000", "1,000")
            ctx.note("ghi chú")
        r = await self._run(h)
        self.assertEqual(r["status"], "pass")
        self.assertIn("✅ Số tiền: 1,000", r["actual"])
        self.assertIn("ℹ️ ghi chú", r["actual"])
        self.assertEqual(len(r["checks"]), 1)

    async def test_failed_check_shows_expected(self):
        async def h(ctx):
            ctx.check("Số tiền", "1,000", "10,005")
        r = await self._run(h)
        self.assertEqual(r["status"], "fail")
        self.assertIn("❌ Số tiền: 10,005 (mong đợi: 1,000)", r["actual"])

    async def test_no_checks_is_fail(self):
        async def h(ctx):
            return None
        r = await self._run(h)
        self.assertEqual(r["status"], "fail")

    async def test_abort_keeps_previous_checks(self):
        async def h(ctx):
            ctx.check("ZasID", "có", "có", ok=True)
            raise rf.CaseAbort("không tạo được ticket")
        r = await self._run(h)
        self.assertEqual(r["status"], "fail")
        self.assertIn("✅ ZasID", r["actual"])
        self.assertIn("❌ Dừng: không tạo được ticket", r["actual"])

    async def test_fixture_error_is_prep_failure(self):
        async def h(ctx):
            await ctx.fresh_user()
        fx = MagicMock()
        fx.fresh_user.side_effect = rf.ffix.FixtureError("Chuẩn bị dữ liệu thất bại ở bước set NFC: x")
        r = await self._run(h, fixture=fx)
        self.assertEqual(r["status"], "fail")
        self.assertIn("❌ Chuẩn bị dữ liệu thất bại ở bước set NFC", r["actual"])

    async def test_unexpected_error_is_automation_failure(self):
        async def h(ctx):
            raise ValueError("selector không thấy")
        r = await self._run(h)
        self.assertEqual(r["status"], "fail")
        self.assertIn("❌ Lỗi automation (không phải kết quả nghiệp vụ): selector không thấy", r["actual"])

    async def test_timeout_is_fail(self):
        async def h(ctx):
            await asyncio.sleep(5)
        with patch.object(rf, "CASE_TIMEOUT_S", 0.05):
            r = await self._run(h)
        self.assertEqual(r["status"], "fail")
        self.assertIn("Timeout", r["actual"])

    async def test_hanging_debug_dump_is_bounded(self):
        # Live run 2 (Task 10, mất mạng nội bộ): page.content() treo ~11 phút SAU timeout case.
        async def h(ctx):
            await asyncio.sleep(5)
        async def hang():
            await asyncio.sleep(60)
        page = _fake_page()
        page.content = AsyncMock(side_effect=hang)
        with patch.dict(rf.HANDLERS, {"TC-FB-999": h}, clear=False), \
             patch.object(rf, "DEBUG_DIR", Path(tempfile.mkdtemp())), \
             patch.object(rf, "CASE_TIMEOUT_S", 0.05), \
             patch.object(rf, "DEBUG_DUMP_TIMEOUT_S", 0.1):
            r = await asyncio.wait_for(
                rf.run_case("TC-FB-999", fixture=MagicMock(), open_page=AsyncMock(return_value=page)),
                timeout=3)
        self.assertEqual(r["status"], "fail")
        self.assertIn("Timeout", r["actual"])

    async def test_unknown_case_raises_key_error(self):
        with self.assertRaises(KeyError):
            await rf.run_case("TC-FB-000", fixture=MagicMock(), open_page=AsyncMock())


class HandlerRegistryTest(unittest.TestCase):
    def test_every_handler_is_an_approved_case(self):
        approved = {c["id"] for c in tdsvc.approved_testcases(FREEZE_TD)}
        self.assertTrue(set(rf.HANDLERS) <= approved, set(rf.HANDLERS) - approved)

    def test_validation_handlers_registered(self):
        for n in (2, 8, 10, 12, 13, 14, 15, 16, 19, 20, 24, 25, 26, 27):
            self.assertIn(f"TC-FB-{n:03d}", rf.HANDLERS)

    def test_detail_description_label(self):
        self.assertEqual(rf.DETAIL["description"], "Mô tả chi tiết")


class ExpectBlockedTest(unittest.IsolatedAsyncioTestCase):
    def _patches(self, err, count):
        return (patch.object(rf.ff, "field_error", AsyncMock(return_value=err)),
                patch.object(rf.ff, "close_form", AsyncMock()),
                patch.object(rf.ff, "ticket_count", AsyncMock(return_value=count)))

    async def test_created_ticket_marks_user_dirty_and_fails(self):
        ctx = rf.Ctx(MagicMock(), MagicMock(), "TC-FB-016")
        result = {"posts": [{"url": "x/ticket:create", "status": 200,
                             "body": {"blockade_dto": {"request_id": "R1"}}}], "notices": []}
        a, b, c = self._patches("Số tiền phải lớn hơn 0", 1)
        with a, b, c:
            await rf._expect_blocked(ctx, "U1", result, "amount", "Số tiền", "Số tiền phải lớn hơn 0",
                                     before=0)
        ctx.fixture.mark_dirty.assert_called_once_with("U1")
        self.assertEqual([c["ok"] for c in ctx.checks], [False, True])

    async def test_ticket_persisted_without_request_id_is_detected(self):
        # Bug số tiền 0: response chỉ có "error", không request_id, nhưng danh sách tăng 0 → 1.
        ctx = rf.Ctx(MagicMock(), MagicMock(), "TC-FB-016")
        result = {"posts": [{"url": "x/ticket:create", "status": 200,
                             "body": {"error": {"code": 2, "error_message": "Invalid amount"}}}],
                  "notices": ["Tạo ticket thất bại"]}
        a, b, c = self._patches("", 1)
        with a, b, c as count:
            await rf._expect_blocked(ctx, "U1", result, "amount", "Số tiền", "Số tiền phải lớn hơn 0",
                                     before=0)
        count.assert_awaited_once()
        ctx.fixture.mark_dirty.assert_called_once_with("U1")
        no_create = next(x for x in ctx.checks if x["check"] == "Không tạo ticket")
        self.assertFalse(no_create["ok"])
        self.assertIn("1 ticket mới", no_create["actual"])

    async def test_blocked_without_new_ticket_passes(self):
        ctx = rf.Ctx(MagicMock(), MagicMock(), "TC-FB-024")
        a, b, c = self._patches("Vui lòng nhập số ngày", 2)
        with a, b, c:
            await rf._expect_blocked(ctx, "U1", {"posts": [], "notices": []}, "freezePeriod",
                                     "Số ngày", before=2)
        ctx.fixture.mark_dirty.assert_not_called()
        self.assertTrue(all(x["ok"] for x in ctx.checks))


class CheckOptionsTest(unittest.TestCase):
    def test_order_mismatch_fails_showing_both_lists(self):
        ctx = rf.Ctx(MagicMock(), MagicMock(), "TC-FB-025")
        rf._check_options(ctx, "Lý do", ["a", "b"], ["b", "a"])
        self.assertFalse(ctx.checks[0]["ok"])
        text = summary_text(ctx)
        self.assertIn("['b', 'a']", text)
        self.assertIn("['a', 'b']", text)

    def test_missing_option_fails(self):
        ctx = rf.Ctx(MagicMock(), MagicMock(), "TC-FB-025")
        rf._check_options(ctx, "Lý do", ["a", "b"], ["a"])
        self.assertFalse(ctx.checks[0]["ok"])


def summary_text(ctx):
    return rf.summarize(ctx)["actual"]


import json  # noqa: E402

import app as webapp  # noqa: E402
import web_shared  # noqa: E402


async def _noop(ctx):
    ctx.check("x", 1, 1)


class FreezeRegressionWiringTest(unittest.TestCase):
    def test_cases_built_from_approved_rows_grouped_by_scenario(self):
        with patch.dict(webapp.rfsvc.HANDLERS, {"TC-FB-001": _noop}, clear=True), \
             patch.object(webapp.runsvc, "latest", return_value={}), \
             patch.object(webapp.tdovsvc, "list_overrides", return_value={}):
            cases = webapp._grouped_regression_cases("freeze-balance")
        fb = [c for c in cases if c["id"].startswith("TC-FB-")]
        self.assertEqual(len(fb), 58)
        c1 = fb[0]
        self.assertEqual(c1["id"], "TC-FB-001")
        self.assertEqual(c1["automated"], "single")
        self.assertEqual(c1["group"], "SC-FB-01.1 · Tạo phong toả dương khi số tiền không vượt số dư")
        self.assertEqual(c1["group_key"], "sc-fb-01-1")
        self.assertEqual(c1["test_steps"][0]["key"], "run")
        self.assertTrue(c1["test_steps"][0]["step"].startswith("1) Vào Phong toả"))
        self.assertEqual(next(c for c in fb if c["id"] == "TC-FB-002")["automated"], "pending")

    def test_legacy_case_hidden_only_when_all_replacements_automated(self):
        handlers = {"TC-FB-001": _noop, "TC-FB-028": _noop, "TC-FB-006": _noop}
        with patch.dict(webapp.rfsvc.HANDLERS, handlers, clear=True), \
             patch.object(webapp.runsvc, "latest", return_value={}), \
             patch.object(webapp.tdovsvc, "list_overrides", return_value={}):
            ids = [c["id"] for c in webapp._grouped_regression_cases("freeze-balance")]
        self.assertNotIn("TC-01", ids)
        self.assertNotIn("TC-02", ids)
        for legacy in ("TC-03", "TC-04", "TC-05"):
            self.assertIn(legacy, ids)

    def _ids_with(self, handlers, **patches):
        with patch.dict(webapp.rfsvc.HANDLERS, handlers, clear=True), \
             patch.object(webapp.runsvc, "latest", patches.get("latest", MagicMock(return_value={}))), \
             patch.object(webapp.tdovsvc, "list_overrides", return_value={}), \
             patch.object(webapp.tdsvc, "approved_testcases",
                          patches.get("approved", tdsvc.approved_testcases)), \
             patch.object(web_shared, "_test_design_file",
                          patches.get("td_file", webapp._test_design_file)):
            return [c["id"] for c in webapp._grouped_regression_cases("freeze-balance")]

    def test_legacy_shown_when_replacement_handler_not_approved(self):
        rows = [r for r in tdsvc.approved_testcases(FREEZE_TD) if r["id"] != "TC-FB-006"]
        handlers = {"TC-FB-001": _noop, "TC-FB-028": _noop, "TC-FB-006": _noop}
        ids = self._ids_with(handlers, approved=MagicMock(return_value=rows))
        self.assertNotIn("TC-01", ids)
        self.assertIn("TC-02", ids)  # TC-FB-006 có handler nhưng bị bỏ duyệt → giữ TC cũ

    def test_legacy_shown_when_test_design_file_missing(self):
        handlers = {"TC-FB-001": _noop, "TC-FB-028": _noop, "TC-FB-006": _noop}
        ids = self._ids_with(handlers, td_file=MagicMock(return_value=None))
        self.assertEqual(ids, ["TC-01", "TC-02", "TC-03", "TC-04", "TC-05"])

    def test_test_design_parse_error_falls_back_to_legacy(self):
        handlers = {"TC-FB-001": _noop, "TC-FB-028": _noop, "TC-FB-006": _noop}
        with self.assertLogs("app", level="ERROR"):
            ids = self._ids_with(handlers, approved=MagicMock(side_effect=ValueError("bảng hỏng")))
        self.assertEqual(ids, ["TC-01", "TC-02", "TC-03", "TC-04", "TC-05"])

    def test_history_db_error_still_shows_cases_without_last_run(self):
        with self.assertLogs("app", level="ERROR"):
            with patch.dict(webapp.rfsvc.HANDLERS, {"TC-FB-001": _noop}, clear=True), \
                 patch.object(webapp.runsvc, "latest", side_effect=RuntimeError("db locked")), \
                 patch.object(webapp.tdovsvc, "list_overrides", return_value={}):
                cases = webapp._grouped_regression_cases("freeze-balance")
        c1 = cases[0]
        self.assertEqual(c1["id"], "TC-FB-001")
        self.assertIsNone(c1["last_run"])
        self.assertEqual(c1["test_steps"][0]["status"], "pending")

    def test_test_design_cases_are_server_backed(self):
        with patch.dict(webapp.rfsvc.HANDLERS, {"TC-FB-001": _noop}, clear=True), \
             patch.object(webapp.runsvc, "latest", return_value={}), \
             patch.object(webapp.tdovsvc, "list_overrides", return_value={}):
            cases = webapp._grouped_regression_cases("freeze-balance")
        self.assertTrue(all(c.get("history") is True for c in cases if c["id"].startswith("TC-FB-")))
        self.assertFalse(any(c.get("history") for c in cases if not c["id"].startswith("TC-FB-")))

    def test_template_page_load_skips_local_storage_for_server_backed_cases(self):
        t = (APP_DIR / "templates" / "feature_detail.html").read_text(encoding="utf-8")
        loop = t[t.index("REGRESSION_CASES.forEach(tc => {\n    if (tc.history)"):]
        guard = loop[:loop.index("loadLastRun(tc.id)")]
        self.assertIn("recomputeStatus(tc.id);", guard)
        self.assertIn("return;", guard)

    def test_last_run_prefills_step_row(self):
        run = {"started_at": "2026-10-04T10:00:00", "duration_s": 9.0, "status": "fail",
               "summary": "❌ a", "user": "qe"}
        with patch.dict(webapp.rfsvc.HANDLERS, {"TC-FB-001": _noop}, clear=True), \
             patch.object(webapp.runsvc, "latest", return_value={"TC-FB-001": run}), \
             patch.object(webapp.tdovsvc, "list_overrides", return_value={}):
            c1 = webapp._grouped_regression_cases("freeze-balance")[0]
        self.assertEqual(c1["test_steps"][0]["status"], "fail")
        self.assertEqual(c1["test_steps"][0]["actual"], "❌ a")
        self.assertEqual(c1["last_run"], "04/10/2026 10:00 · FAIL · 9.0s")

    def test_template_handles_pending_cases(self):
        t = (APP_DIR / "templates" / "feature_detail.html").read_text(encoding="utf-8")
        self.assertIn('tc.automated == "pending"', t)
        self.assertIn("Chưa tự động hoá", t)
        self.assertEqual(t.count("tc.automated === 'pending'"), 2)  # Run tất cả + Run nhóm


class FreezeRegressionRouteTest(unittest.IsolatedAsyncioTestCase):
    async def test_runs_handler_and_records_history(self):
        result = {"status": "pass", "actual": "✅ x: 1", "checks": [{"ok": True}],
                  "started_at": "2026-10-04T10:00:00", "duration_s": 3.2}
        with patch.dict(webapp.rfsvc.HANDLERS, {"TC-FB-001": _noop}, clear=True), \
             patch.object(webapp.rfsvc, "run_case", AsyncMock(return_value=result)), \
             patch.object(webapp.runsvc, "record") as record:
            body = await webapp.freeze_balance_regression_run("TC-FB-001", user="qe")
        self.assertEqual(body["steps"]["run"], {"status": "pass", "actual": "✅ x: 1"})
        record.assert_called_once_with("freeze-balance", "TC-FB-001", "2026-10-04T10:00:00",
                                       3.2, "pass", "✅ x: 1", "qe")

    async def test_404_for_case_without_handler_or_not_approved(self):
        with patch.dict(webapp.rfsvc.HANDLERS, {"TC-FB-018": _noop}, clear=True):
            for tc_id in ("TC-FB-002", "TC-FB-018"):
                with self.assertRaises(webapp.HTTPException) as cm:
                    await webapp.freeze_balance_regression_run(tc_id, user="qe")
                self.assertEqual(cm.exception.status_code, 404)


class CreateHandlersRegisteredTest(unittest.TestCase):
    def test_create_handlers_registered(self):
        for n in (1, 3, 4, 5, 6, 7, 9, 17, 28, 33, 36):
            self.assertIn(f"TC-FB-{n:03d}", rf.HANDLERS)


class ExpectCreatedTest(unittest.IsolatedAsyncioTestCase):
    async def test_aborts_without_request_id(self):
        ctx = rf.Ctx(MagicMock(), MagicMock(), "TC-FB-001")
        result = {"posts": [{"url": "x/ticket:create", "status": 200,
                             "body": {"error_dto": {"code": 1}}}], "notices": []}
        with self.assertRaises(rf.CaseAbort):
            rf._expect_created(ctx, "U1", result)
        self.assertFalse(ctx.checks[0]["ok"])

    async def test_success_marks_user_dirty(self):
        fixture = MagicMock()
        ctx = rf.Ctx(MagicMock(), fixture, "TC-FB-001")
        result = {"posts": [{"url": "x/ticket:create", "status": 200,
                             "body": {"data": {"blockade_dto": {"request_id": "R1"}}}}], "notices": []}
        self.assertEqual(rf._expect_created(ctx, "U1", result), "R1")
        self.assertTrue(ctx.checks[0]["ok"])
        fixture.mark_dirty.assert_called_once_with("U1")

    def test_check_row_money(self):
        ctx = rf.Ctx(MagicMock(), MagicMock(), "TC-FB-017")
        rf._check_row(ctx, {"Số tiền phong toả": "1"}, rf.COL["frozen"], 1, as_money=True)
        rf._check_row(ctx, {}, rf.COL["type"], "Phong toả âm")
        self.assertEqual([c["ok"] for c in ctx.checks], [True, False])
        self.assertIn("không có cột", ctx.checks[1]["actual"])


class DoubleSubmitHandlerTest(unittest.IsolatedAsyncioTestCase):
    async def test_counts_list_rows_and_reports_clicks(self):
        fixture = MagicMock()
        fixture.fresh_user.return_value = "U36"
        ctx = rf.Ctx(MagicMock(), fixture, "TC-FB-036")
        result = {"posts": [{"url": "x/ticket:create", "status": 200,
                             "body": {"data": {"blockade_dto": {"request_id": "R1"}}}}],
                  "notices": [], "button_busy": False, "clicked": 3}
        with patch.object(rf, "_form_for", AsyncMock(return_value={"zas_id": "Z"})), \
                patch.object(rf.ff, "select_category", AsyncMock()), \
                patch.object(rf.ff, "set_description", AsyncMock()), \
                patch.object(rf.ff, "submit", AsyncMock(return_value=result)), \
                patch.object(rf.ff, "close_form", AsyncMock()), \
                patch.object(rf.ff, "ticket_count", AsyncMock(return_value=2)):
            await rf.HANDLERS["TC-FB-036"](ctx)
        self.assertFalse(ctx.checks[0]["ok"])  # 2 dòng trên danh sách dù response chỉ 1 Request ID
        self.assertIn("2 dòng", ctx.checks[0]["actual"])
        self.assertFalse(ctx.checks[1]["ok"])
        self.assertIn("3/3", ctx.checks[1]["actual"])
        fixture.mark_dirty.assert_called_once_with("U36")


class AttachmentHandlersRegisteredTest(unittest.TestCase):
    def test_all_dot1_cases_registered(self):
        self.assertEqual(sorted(rf.HANDLERS), sorted(DOT1))


def _up(items, messages=(), uploads=()):
    return {"count": len(items), "done": sum(1 for _, st in items if st == "done"),
            "items": [list(i) for i in items], "messages": list(messages), "uploads": list(uploads)}


class AttachmentHandlerLogicTest(unittest.IsolatedAsyncioTestCase):
    async def _run(self, tc_id, uploads, count=0, **extra):
        ctx = rf.Ctx(MagicMock(), MagicMock(), tc_id)
        patches = [patch.object(rf.ff, "open_create_form", AsyncMock()),
                   patch.object(rf.ff, "close_form", AsyncMock()),
                   patch.object(rf.ff, "upload_count", AsyncMock(return_value=count)),
                   patch.object(rf.ff, "upload", AsyncMock(side_effect=uploads))]
        patches += [patch.object(rf.ffix, k, MagicMock(return_value=v)) for k, v in extra.items()]
        for p in patches:
            p.start()
        try:
            await rf.HANDLERS[tc_id](ctx)
        finally:
            for p in patches:
                p.stop()
        return ctx

    async def test_031_stuck_upload_in_list_is_not_accepted(self):
        small, big = Path("chung_tu_2_9MB.pdf"), Path("chung_tu_3_1MB.pdf")
        with patch.object(rf.ffix, "sized_pdf", MagicMock(side_effect=[small, big])):
            ctx = await self._run("TC-FB-031", [
                _up([(small.name, "uploading")], ["Lỗi\nTải lên thất bại"], [413]),
                _up([(small.name, "uploading"), (big.name, "uploading")], ["Lỗi\nTải lên thất bại"], [413]),
            ])
        self.assertFalse(ctx.checks[0]["ok"])  # 413, item kẹt uploading: không phải "được nhận"
        self.assertIn("HTTP upload-file: 413", ctx.checks[0]["actual"])
        self.assertFalse(ctx.checks[1]["ok"])  # file 3,1MB vẫn vào danh sách

    async def test_031_size_message_required(self):
        small, big = Path("chung_tu_2_9MB.pdf"), Path("chung_tu_3_1MB.pdf")
        with patch.object(rf.ffix, "sized_pdf", MagicMock(side_effect=[small, big])):
            ctx = await self._run("TC-FB-031", [
                _up([(small.name, "done")], [], [200]),
                _up([(small.name, "done")], ["Lỗi\nTải lên thất bại"]),
            ])
        self.assertTrue(ctx.checks[0]["ok"])
        self.assertFalse(ctx.checks[1]["ok"])  # thông báo chung, không nói vượt dung lượng

    async def test_030_same_message_each_file_passes(self):
        files = [Path("a.exe"), Path("a.zip"), Path("a.gif")]
        msg = ["Lỗi\nFile đính kèm không hợp lệ"]
        ctx = await self._run("TC-FB-030", [_up([], msg)] * 3, invalid_files=files)
        self.assertEqual([c["ok"] for c in ctx.checks], [True, True, True])
        self.assertIn("Lỗi - File đính kèm không hợp lệ", ctx.checks[0]["actual"])

    async def test_032_sixth_blocked(self):
        pngs = [Path(f"anh_{i}.png") for i in range(1, 7)]
        five = [(p.name, "done") for p in pngs[:5]]
        ctx = await self._run("TC-FB-032", [_up(five), _up(five, ["Lỗi\nSố lượng File quá giới hạn"])],
                              png_files=pngs)
        self.assertEqual([c["ok"] for c in ctx.checks], [True, True])

    async def test_029_missing_attachment_fails_without_download(self):
        tmp = Path(tempfile.mkdtemp())
        files = {}
        for ext in ("pdf", "png"):
            files[ext] = tmp / f"chung_tu_test.{ext}"
            files[ext].write_bytes(ext.encode())
        ctx = rf.Ctx(MagicMock(), MagicMock(), "TC-FB-029")
        ctx.fixture.fresh_user.return_value = "U29"
        created = {"posts": [{"url": "x/ticket:create", "status": 200,
                              "body": {"data": {"blockade_dto": {"request_id": "R29"}}}}],
                   "notices": [], "button_busy": False, "clicked": 1}
        download = AsyncMock(return_value=("chung_tu_test.pdf", b"pdf"))
        with patch.object(rf.ffix, "doc_files", MagicMock(return_value=files)), \
                patch.object(rf, "_form_for", AsyncMock(return_value={"zas_id": "Z"})), \
                patch.object(rf.ff, "upload", AsyncMock(return_value=_up([(p.name, "done") for p in files.values()]))), \
                patch.object(rf.ff, "select_category", AsyncMock()), \
                patch.object(rf.ff, "set_description", AsyncMock()), \
                patch.object(rf.ff, "submit", AsyncMock(return_value=created)), \
                patch.object(rf.ff, "open_detail", AsyncMock(return_value={})), \
                patch.object(rf.ff, "attachment_names", AsyncMock(return_value=["chung_tu_test.pdf"])), \
                patch.object(rf.ff, "download_attachment", download), \
                patch.object(rf.ff, "close_form", AsyncMock()):
            await rf.HANDLERS["TC-FB-029"](ctx)
        by_name = {c["check"]: c for c in ctx.checks}
        self.assertTrue(by_name["Tải lại chung_tu_test.pdf"]["ok"])
        self.assertFalse(by_name["Tải lại chung_tu_test.png"]["ok"])
        self.assertIn("không có file", by_name["Tải lại chung_tu_test.png"]["actual"])
        download.assert_awaited_once()


class _FakeUploadPage:
    """Page giả cho freeze_form.upload(): wait_for_timeout tăng đồng hồ ảo và bắn các sự kiện mạng
    (request / requestfinished / response) đã hẹn giờ tới listener mà upload() đăng ký."""

    def __init__(self, events):
        self.t = 0.0
        self.events = sorted(events, key=lambda e: e[0])  # [(giây, tên event, status)]
        self.handlers = {}
        loc = MagicMock()
        loc.evaluate_all = AsyncMock()
        loc.all_inner_texts = AsyncMock(return_value=[])
        self.locator = MagicMock(return_value=loc)

    def clock(self):
        return self.t

    def on(self, event, fn):
        self.handlers.setdefault(event, []).append(fn)

    def remove_listener(self, event, fn):
        self.handlers[event].remove(fn)

    async def wait_for_timeout(self, ms):
        end = self.t + ms / 1000
        while self.events and self.events[0][0] <= end:
            at, event, status = self.events.pop(0)
            self.t = at
            obj = MagicMock(url="https://qc/ce/freeze-balance/upload-file", status=status)
            for fn in list(self.handlers.get(event, [])):
                fn(obj)
        self.t = end


class UploadSettleWaitTest(unittest.IsolatedAsyncioTestCase):
    async def _upload(self, page, listed):
        from automation import freeze_form as ff
        modal = MagicMock()
        modal.locator.return_value.first.set_input_files = AsyncMock()
        with patch.object(ff, "modal", MagicMock(return_value=modal)), \
                patch.object(ff, "upload_count", AsyncMock(side_effect=lambda _p: 0 if page.t == 0 else listed)), \
                patch.object(ff, "upload_items", AsyncMock(return_value=[])), \
                patch.object(ff, "field_error", AsyncMock(return_value="")):
            return await ff.upload(page, ["a.pdf", "b.doc"], clock=page.clock)

    async def test_waits_for_second_request_after_gap_longer_than_settle(self):
        # File thứ 2 bắt đầu sau khoảng trống 1,8s > settle 1,5s — logic cũ thoát ở ~1,5s và chỉ
        # thấy 1 response.
        page = _FakeUploadPage([
            (0.1, "request", None), (0.4, "response", 200), (0.5, "requestfinished", None),
            (2.3, "request", None), (2.5, "response", 200), (2.6, "requestfinished", None),
        ])
        up = await self._upload(page, listed=2)
        self.assertEqual(up["uploads"], [200, 200])
        self.assertFalse(page.events)
        self.assertGreaterEqual(page.t, 2.6 + 1.5)

    async def test_rejected_files_do_not_wait_full_timeout(self):
        # File bị FE chặn không vào danh sách, không có request — chỉ chờ settle, không chờ 20s.
        page = _FakeUploadPage([])
        up = await self._upload(page, listed=0)
        self.assertEqual(up["uploads"], [])
        self.assertLess(page.t, 3.0)


class FreezeCaseSelectTemplateTest(unittest.TestCase):
    """Phong toả số dư: không nút Run nhóm; có ô chọn ở từng case + "Run đã chọn"; nút Run từng
    case vẫn giữ."""

    def setUp(self):
        self.t = (APP_DIR / "templates" / "feature_detail.html").read_text(encoding="utf-8")

    def test_freeze_balance_has_no_group_buttons_but_has_case_select(self):
        t = self.t
        self.assertIn("{% set case_select = slug in ('freeze-balance', 'money-recovery', 'user-query', 'outapp-ticket', 'tpe-transaction') %}", t)
        self.assertIn("{% for g in regression_groups if not case_select %}", t)
        self.assertIn('id="btn-run-selected-tc" onclick="runSelectedTestCases()"', t)
        self.assertIn('{% if case_select and (tc.automated == true or tc.automated == "single") %}', t)
        self.assertIn('class="tc-select" data-tc-id="{{ tc.id }}"', t)
        # Nút Run từng case không còn bị ẩn theo feature.
        self.assertNotIn("run_all_only", t)

    def test_run_selected_only_runs_checked_automated_cases(self):
        body = self.t[self.t.index("async function runSelectedTestCases"):self.t.index("function updateTcSummary")]
        self.assertIn("ids.has(tc.id) && (tc.automated === 'single' || tc.automated === true)", body)
        self.assertIn("else await runSingleAutomatedCase(cases[i].id, SLUG)", body)
        # Quản lý chứng từ chạy đủ ①②③ như Run tất cả.
        self.assertIn("if (cases[i].automated === true) await outappRunAll(cases[i].id)", body)
        self.assertIn("closeBrowserNow()", body)


if __name__ == "__main__":
    unittest.main()
