import asyncio
import os
import re
import sys
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

APP_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(APP_DIR))
os.environ.setdefault("WEB_PASSWORD", "test-password")
os.environ.setdefault("WEB_SECRET_KEY", "test-secret-key")

import app as webapp  # noqa: E402
import web_shared  # noqa: E402
from routers import features as feature_routes  # noqa: E402
from automation import regression_recovery as rr  # noqa: E402
from services import service_test_design as tdsvc  # noqa: E402
from automation import recovery_form as rf  # noqa: E402

MR_TD = APP_DIR / "docs" / "features" / "test_design" / "money_recovery.md"
DOT1 = [f"TC-MR-{n:03d}" for n in (1, 2, 3, 5, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 19, 20, 21,
                                    22, 23, 24, 25, 26, 27, 28, 29, 30, 32, 33, 35, 39, 41, 42, 43,
                                    44, 47, 50, 52, 53, 54, 55, 58, 59, 60, 61, 62, 63, 64, 68)]


class TypeTableTest(unittest.TestCase):
    def test_reads_request_type_table_from_test_design(self):
        table = rr.type_table()
        self.assertEqual(sorted(table), list(range(1, 12)))
        self.assertEqual(table[4]["name"], "Xử lý giao dịch lỗi do nội bộ")
        self.assertEqual(table[4]["desc"], "Zalopay xử lý giao dịch lỗi")
        self.assertEqual(table[6]["desc"], "Thu hồi từ yêu cầu {{ticket_id}}")
        self.assertEqual(table[11]["name"], "Thu hồi do lỗi giao dịch Số dư sinh lời")
        self.assertTrue(table[1]["receiver_locked"])
        self.assertFalse(table[4]["receiver_locked"])

    def _type_table_md(self, name):
        return ("# Test design\n\n"
                "| Mã | Loại yêu cầu (nguồn Ví) | Mô tả mặc định | Khoá thêm | User ID nhận tiền |\n"
                "|---|---|---|---|---|\n"
                f"| 1 | {name} | Mô tả | - | - |\n")

    def test_type_table_picks_up_test_design_tab_edits_without_restart(self):
        # Review Final findings 2026-10-05: type_table() dùng lru_cache theo path nên sửa file
        # test design qua tab Test Design (web app) không có hiệu lực tới khi restart server.
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "money_recovery.md"
            path.write_text(self._type_table_md("Tên cũ"), encoding="utf-8")
            os.utime(path, (1_700_000_000, 1_700_000_000))
            first = rr.type_table(path=path)
            self.assertEqual(first[1]["name"], "Tên cũ")
            path.write_text(self._type_table_md("Tên mới"), encoding="utf-8")
            os.utime(path, (1_700_000_100, 1_700_000_100))
            second = rr.type_table(path=path)
            self.assertEqual(second[1]["name"], "Tên mới")


class RecoveryWiringTest(unittest.TestCase):
    def test_tc_mr_cases_built_from_approved_rows(self):
        with patch.dict(rr.HANDLERS, {"TC-MR-001": AsyncMock()}, clear=True), \
             patch.object(webapp.runsvc, "latest", return_value={}):
            cases = webapp._grouped_regression_cases("money-recovery")
        ids = [c["id"] for c in cases]
        approved = [c["id"] for c in tdsvc.approved_testcases(MR_TD)]
        self.assertEqual(ids[:len(approved)], approved)
        by_id = {c["id"]: c for c in cases}
        self.assertEqual(by_id["TC-MR-001"]["automated"], "single")
        self.assertEqual(by_id["TC-MR-002"]["automated"], "pending")
        self.assertTrue(by_id["TC-MR-001"]["history"])
        # TC-01 cũ bị TC-MR-001 thay (đã duyệt + có handler); TC-02, TC-17 vẫn còn.
        self.assertNotIn("TC-01", ids)
        self.assertIn("TC-02", ids)
        self.assertIn("TC-17", ids)

    def test_legacy_shown_when_no_handler(self):
        with patch.dict(rr.HANDLERS, {}, clear=True), patch.object(webapp.runsvc, "latest", return_value={}):
            ids = [c["id"] for c in webapp._grouped_regression_cases("money-recovery")]
        for legacy in ("TC-01", "TC-02", "TC-03", "TC-04", "TC-16", "TC-25"):
            self.assertIn(legacy, ids)

    def test_legacy_map_targets_exist_in_file(self):
        approved = {c["id"] for c in tdsvc.approved_testcases(MR_TD)}
        for legacy, new_ids in webapp.RECOVERY_LEGACY_REPLACED_BY.items():
            self.assertTrue(set(new_ids) <= approved, legacy)


class RecoveryRouteTest(unittest.IsolatedAsyncioTestCase):
    async def test_route_dispatches_tc_mr_without_legacy_test_user(self):
        result = {"status": "pass", "actual": "✅ x", "checks": [], "started_at": "2026-10-05T10:00:00",
                  "duration_s": 1.0}
        with patch.dict(rr.HANDLERS, {"TC-MR-001": AsyncMock()}, clear=True), \
             patch.object(webapp.rrsvc, "run_case", AsyncMock(return_value=result)) as run, \
             patch.object(webapp.runsvc, "record") as record, \
             patch.object(web_shared, "_require_test_user_id", side_effect=AssertionError("không được gọi")), \
             patch.object(feature_routes, "_require_test_user_id", side_effect=AssertionError("không được gọi")):
            out = await webapp.money_recovery_regression_run("TC-MR-001", user="qc")
        run.assert_awaited_once_with("TC-MR-001")
        record.assert_called_once()
        self.assertEqual(out["steps"]["run"]["status"], "pass")

    async def test_unknown_tc_mr_is_404(self):
        with patch.dict(rr.HANDLERS, {}, clear=True):
            with self.assertRaises(webapp.HTTPException) as e:
                await webapp.money_recovery_regression_run("TC-MR-001", user="qc")
        self.assertEqual(e.exception.status_code, 404)


class RecoveryTemplateTest(unittest.TestCase):
    def test_case_select_enabled_for_money_recovery(self):
        t = (APP_DIR / "templates" / "feature_detail.html").read_text(encoding="utf-8")
        self.assertIn("{% set case_select = slug in ('freeze-balance', 'money-recovery', 'user-query', 'outapp-ticket', 'tpe-transaction') %}", t)


class RecoveryFormPureTest(unittest.TestCase):
    def test_created_id_and_error(self):
        ok = {"url": "https://x/requests:create", "status": 200, "body": {"data": {"id": 10101, "request_type": 4}}}
        bad = {"url": "https://x/requests:create", "status": 200,
               "body": {"error": {"code": 9, "error_message": "FailedPrecondition: sai"}}}
        other = {"url": "https://x/users:read", "status": 200, "body": {}}
        result = {"posts": [other, ok]}
        self.assertEqual(rf.create_calls(result), [ok])
        self.assertEqual(rf.created_id(ok), "10101")
        self.assertEqual(rf.created_data(ok)["request_type"], 4)
        self.assertEqual(rf.error_of(ok), "")
        self.assertIsNone(rf.created_id(bad))
        self.assertIn("FailedPrecondition", rf.error_of(bad))

    def test_labels_cover_all_keys(self):
        for key in ("creator", "requestDate", "source", "type", "department", "issueBy", "userFrom",
                    "receiver", "transId", "transDate", "amount", "recovered", "remaining",
                    "attachment", "reason", "eform", "note"):
            self.assertIn(key, rf.LABELS)


class RecoveryDropdownOptionsTest(unittest.IsolatedAsyncioTestCase):
    async def test_autocomplete_cleared_then_restored(self):
        calls = []
        open_list = AsyncMock(side_effect=lambda page, key: calls.append(("open", key)) or "BC")
        collect = AsyncMock(side_effect=lambda page: calls.append(("collect",)) or ["BC - x", "CS - y"])
        close = AsyncMock(side_effect=lambda page: calls.append(("close",)))
        restore = AsyncMock(side_effect=lambda page, key, prev: calls.append(("restore", key, prev)))
        with patch.object(rf, "_open_list", open_list), patch.object(rf, "_collect_options", collect), \
             patch.object(rf, "_close_dropdown", close), patch.object(rf, "_restore_autocomplete", restore):
            out = await rf.dropdown_options(MagicMock(), "issueBy")
        self.assertEqual(out, ["BC - x", "CS - y"])
        self.assertEqual(calls, [("open", "issueBy"), ("collect",), ("close",), ("restore", "issueBy", "BC")])

    async def test_restore_runs_even_if_collect_fails(self):
        restore = AsyncMock()
        with patch.object(rf, "_open_list", AsyncMock(return_value="CS")), \
             patch.object(rf, "_collect_options", AsyncMock(side_effect=RuntimeError("x"))), \
             patch.object(rf, "_restore_autocomplete", restore):
            with self.assertRaises(RuntimeError):
                await rf.dropdown_options(MagicMock(), "department")
        restore.assert_awaited_once()
        self.assertEqual(restore.await_args.args[1:], ("department", "CS"))

    async def test_restore_noop_for_plain_select_or_empty(self):
        page = MagicMock()
        await rf._restore_autocomplete(page, "source", "Ví")
        await rf._restore_autocomplete(page, "issueBy", "")
        page.locator.assert_not_called()


READONLY = [f"TC-MR-{n:03d}" for n in (2, 3, 15, 16, 17, 19, 26, 27, 28, 32, 35, 41, 42, 43, 47, 50,
                                       52, 54, 55, 58, 59, 61, 62)]


class ReadonlyHandlersRegisteredTest(unittest.TestCase):
    def test_registered(self):
        for tc_id in READONLY:
            self.assertIn(tc_id, rr.HANDLERS)


class LiteralsInTestDesignTest(unittest.TestCase):
    def test_every_hardcoded_expectation_is_in_the_file(self):
        text = MR_TD.read_text(encoding="utf-8")
        for literal in rr.LITERALS:
            self.assertIn(literal, text, literal)


class DescWithTransTest(unittest.TestCase):
    def test_mapping_matches_tc_059(self):
        t = "260818000001295"
        self.assertEqual(rr._desc_with_trans(4, t), "Zalopay xử lý giao dịch lỗi từ giao dịch " + t)
        self.assertEqual(rr._desc_with_trans(10, t), "Zalopay xử lý giao dịch lỗi từ giao dịch " + t)
        self.assertEqual(rr._desc_with_trans(9, t), "Zalopay xử lý giao dịch chuyển nhầm tiền " + t)
        self.assertEqual(rr._desc_with_trans(3, t), "Yêu cầu tất toán tài khoản theo yêu cầu khách hàng")
        self.assertEqual(rr._desc_with_trans(6, t), "Thu hồi từ yêu cầu {{ticket_id}}")


def _patch_form(**overrides):
    """Patch toàn bộ recovery_form bằng AsyncMock (giá trị mặc định rỗng) + các override."""
    from automation import recovery_form as form
    names = ["open_create_form", "close_form", "cancel", "reset", "modal_open", "modal_title",
             "modal_buttons", "required_labels", "value", "placeholder", "is_locked",
             "dropdown_opens", "dropdown_options", "select_text", "fill", "type_into", "paste",
             "field_error", "help_lines", "fill_user", "fill_trans_id", "freeze_toggle_state",
             "set_freeze_toggle", "freeze_ticket_options", "upload_attachment", "fill_standard",
             "submit", "ticket_count", "find_row", "open_detail", "blur"]
    patches = [patch.object(form, n, overrides.get(n, AsyncMock(return_value=None))) for n in names]
    return patches


class ReadonlyHandlerLogicTest(unittest.IsolatedAsyncioTestCase):
    async def _run(self, tc_id, **overrides):
        ctx = rr.Ctx(MagicMock(), MagicMock(), tc_id)
        ps = _patch_form(**overrides)
        for p in ps:
            p.start()
        try:
            await rr.HANDLERS[tc_id](ctx)
        finally:
            for p in ps:
                p.stop()
        return ctx

    async def test_027_dot_blocked_digits_kept_passes(self):
        ctx = await self._run("TC-MR-027",
                              type_into=AsyncMock(return_value=["1", "10", "100", "1,000", "1,000", "10,005"]),
                              value=AsyncMock(return_value="10,005"))
        self.assertTrue(all(c["ok"] for c in ctx.checks))

    async def test_027_dot_accepted_fails(self):
        ctx = await self._run("TC-MR-027",
                              type_into=AsyncMock(return_value=["1", "10", "100", "1,000", "1,000.", "1,000.5"]),
                              value=AsyncMock(return_value="1,000.5"))
        self.assertFalse(all(c["ok"] for c in ctx.checks))

    async def test_028_minus_blocked_digits_kept_passes(self):
        ctx = await self._run("TC-MR-028",
                              type_into=AsyncMock(return_value=["", "1", "10", "100", "1,000"]),
                              value=AsyncMock(return_value="1,000"))
        self.assertTrue(all(c["ok"] for c in ctx.checks), ctx.checks)

    async def test_028_minus_accepted_fails(self):
        ctx = await self._run("TC-MR-028",
                              type_into=AsyncMock(return_value=["-", "-1", "-10", "-100", "-1,000"]),
                              value=AsyncMock(return_value="-1,000"))
        self.assertFalse(all(c["ok"] for c in ctx.checks))

    async def test_055_no_lookup_and_message(self):
        ctx = await self._run("TC-MR-055", fill_trans_id=AsyncMock(
            return_value={"lookups": 0, "error": "TransID phải là số nguyên dương", "link": ""}))
        self.assertTrue(all(c["ok"] for c in ctx.checks), ctx.checks)

    async def test_015_type_locked_then_ten_options(self):
        names = [rr.type_name(c) for c in range(1, 11)]
        ctx = await self._run("TC-MR-015", dropdown_opens=AsyncMock(return_value=False),
                              dropdown_options=AsyncMock(return_value=names))
        self.assertTrue(all(c["ok"] for c in ctx.checks), ctx.checks)


BLOCKED = [f"TC-MR-{n:03d}" for n in (20, 21, 22, 23, 24, 25, 29, 33, 53)]


class BlockedHandlersTest(unittest.IsolatedAsyncioTestCase):
    def test_registered(self):
        for tc_id in BLOCKED:
            self.assertIn(tc_id, rr.HANDLERS)

    async def test_expect_blocked_counts_new_tickets(self):
        ctx = rr.Ctx(MagicMock(), MagicMock(), "TC-MR-029")
        with patch.object(rr.rf, "field_error", AsyncMock(return_value="")), \
             patch.object(rr.rf, "close_form", AsyncMock()), \
             patch.object(rr.rf, "ticket_count", AsyncMock(return_value=1)):
            await rr._expect_blocked(ctx, "U1", {"posts": []}, "amount", before=0)
        self.assertFalse(ctx.checks[0]["ok"])  # 1 ticket mới dù response không có id
        self.assertFalse(ctx.checks[1]["ok"])  # không có lỗi dưới Số tiền
        ctx.fixture.mark_dirty.assert_called_once_with("U1")

    async def test_053_without_cash_trans_id_is_prep_failure(self):
        fixture = MagicMock()
        fixture.fresh_user.return_value = "U53"
        fixture.cash_responses = {"U53": {"returncode": 1}}
        ctx = rr.Ctx(MagicMock(), fixture, "TC-MR-053")
        with self.assertRaises(rr.tfix.FixtureError):
            await rr.HANDLERS["TC-MR-053"](ctx)

    async def test_021_create_call_fails_even_without_ticket(self):
        # Dòng TC-MR-021 ghi "không gửi requests:create" — request tạo bị backend từ chối vẫn FAIL.
        fixture = MagicMock()
        fixture.fresh_user.return_value = "U21"
        ctx = rr.Ctx(MagicMock(), fixture, "TC-MR-021")
        result = {"posts": [{"url": "x/requests:create", "status": 400, "body": {"error": {"message": "x"}}}],
                  "notices": [], "modal_open": True}
        with patch.object(rr.rf, "ticket_count", AsyncMock(return_value=0)), \
             patch.object(rr.rf, "open_create_form", AsyncMock()), \
             patch.object(rr.rf, "fill_standard", AsyncMock()), \
             patch.object(rr.rf, "submit", AsyncMock(return_value=result)), \
             patch.object(rr.rf, "field_error", AsyncMock(return_value="Please enter Bộ phận tạo yêu cầu")), \
             patch.object(rr.rf, "close_form", AsyncMock()), \
             patch.object(rr, "_attachment", AsyncMock(return_value="a.jpg")):
            await rr.HANDLERS["TC-MR-021"](ctx)
        self.assertEqual([c["ok"] for c in ctx.checks], [True, True, False])

    async def test_024_stale_balance_line_fails_bug_mr_04(self):
        page = MagicMock()
        page.route, page.unroute = AsyncMock(), AsyncMock()
        ctx = rr.Ctx(page, MagicMock(), "TC-MR-024")
        old = [rr.SHARED_USER_LABEL, "Số dư ví: 213,456"]
        with patch.object(rr.rf, "ticket_count", AsyncMock(return_value=0)), \
             patch.object(rr, "_open_wallet_internal", AsyncMock()), \
             patch.object(rr.rf, "fill_user", AsyncMock(side_effect=[{"lines": old}, {"lines": old[1:]}])), \
             patch.object(rr.rf, "field_error", AsyncMock(return_value="User không tồn tại")), \
             patch.object(rr.rf, "select_text", AsyncMock()), patch.object(rr.rf, "fill", AsyncMock()), \
             patch.object(rr.rf, "upload_attachment", AsyncMock()), \
             patch.object(rr.rf, "submit", AsyncMock(return_value={"posts": [], "notices": []})), \
             patch.object(rr.rf, "close_form", AsyncMock()), \
             patch.object(rr, "_attachment", AsyncMock(return_value="a.jpg")):
            await rr.HANDLERS["TC-MR-024"](ctx)
        stale = [c for c in ctx.checks if c["check"].startswith("Xoá thông tin user trước")]
        self.assertFalse(stale[0]["ok"])
        self.assertTrue(all(c["ok"] for c in ctx.checks if c is not stale[0]), ctx.checks)
        page.route.assert_awaited_once()

    async def test_024_route_guard_aborts_requests_carrying_shared_user(self):
        # Review Final findings 2026-10-05: guard bấm page.route() chưa được unit test trực tiếp
        # — bắt callback thật truyền cho page.route() rồi gọi tay với request giả để xác nhận nó
        # abort() đúng request mang SHARED_USER và continue_() mọi request khác.
        page = MagicMock()
        page.route, page.unroute = AsyncMock(), AsyncMock()
        ctx = rr.Ctx(page, MagicMock(), "TC-MR-024")
        old = [rr.SHARED_USER_LABEL, "Số dư ví: 213,456"]
        with patch.object(rr.rf, "ticket_count", AsyncMock(return_value=0)), \
             patch.object(rr, "_open_wallet_internal", AsyncMock()), \
             patch.object(rr.rf, "fill_user", AsyncMock(side_effect=[{"lines": old}, {"lines": []}])), \
             patch.object(rr.rf, "field_error", AsyncMock(return_value="User không tồn tại")), \
             patch.object(rr.rf, "select_text", AsyncMock()), patch.object(rr.rf, "fill", AsyncMock()), \
             patch.object(rr.rf, "upload_attachment", AsyncMock()), \
             patch.object(rr.rf, "submit", AsyncMock(return_value={"posts": [], "notices": []})), \
             patch.object(rr.rf, "close_form", AsyncMock()), \
             patch.object(rr, "_attachment", AsyncMock(return_value="a.jpg")):
            await rr.HANDLERS["TC-MR-024"](ctx)
        guard = page.route.call_args.args[1]

        blocked = MagicMock()
        blocked.request.post_data = f"userFrom={rr.SHARED_USER}&amount=1000"
        blocked.abort, blocked.continue_ = AsyncMock(), AsyncMock()
        await guard(blocked)
        blocked.abort.assert_awaited_once()
        blocked.continue_.assert_not_called()

        allowed = MagicMock()
        allowed.request.post_data = f"userFrom={rr.UNKNOWN_USER}&amount=1000"
        allowed.abort, allowed.continue_ = AsyncMock(), AsyncMock()
        await guard(allowed)
        allowed.continue_.assert_awaited_once()
        allowed.abort.assert_not_called()


CREATED = [f"TC-MR-{n:03d}" for n in (1, 5, 7, 8, 9, 10, 11, 12, 13, 14, 30, 39, 44, 60, 63)]


class CreatedHandlersTest(unittest.IsolatedAsyncioTestCase):
    def test_registered(self):
        for tc_id in CREATED:
            self.assertIn(tc_id, rr.HANDLERS)

    def test_expect_created_aborts_without_id(self):
        ctx = rr.Ctx(MagicMock(), MagicMock(), "TC-MR-001")
        bad = {"posts": [{"url": "x/requests:create", "status": 200, "body": {"error": {"error_message": "sai"}}}]}
        with self.assertRaises(rr.CaseAbort):
            rr._expect_created(ctx, "U1", bad)
        self.assertFalse(ctx.checks[0]["ok"])

    def test_expect_created_marks_dirty(self):
        ctx = rr.Ctx(MagicMock(), MagicMock(), "TC-MR-001")
        ok = {"posts": [{"url": "x/requests:create", "status": 200, "body": {"data": {"id": 10200}}}]}
        self.assertEqual(rr._expect_created(ctx, "U1", ok), "10200")
        ctx.fixture.mark_dirty.assert_called_once_with("U1")

    def test_content_pattern(self):
        today = datetime.now().strftime("%y%m%d")
        self.assertTrue(rr._content_ok(f"TH-{today}10200 Thu hồi 1000 từ U1 qua {rr.RECEIVER}", "10200", "U1", 1000))
        self.assertFalse(rr._content_ok(f"TH-{today}10200 Thu hồi 1000 từ U2 qua {rr.RECEIVER}", "10200", "U1", 1000))

    def test_detail_note_label_is_ghi_chu(self):
        # Verify sống Task 3: trang chi tiết gọi field "Mô tả" của form tạo là "Ghi chú".
        self.assertEqual(rr.DETAIL["note"], "Ghi chú")

    def test_first_approval_status(self):
        self.assertTrue(rr._first_approval_status("WAITING_FOR_OP_APPROVEMENT"))
        self.assertTrue(rr._first_approval_status("Chờ phê duyệt của Trưởng phòng Vận hành"))
        for bad in ("", "INIT", "Khởi tạo yêu cầu", "SUCCESS"):
            self.assertFalse(rr._first_approval_status(bad), bad)

    def test_trans_date_parsing(self):
        self.assertEqual(rr._shown_date("01/09/2026"), "2026-09-01")
        self.assertEqual(rr._shown_date("01-09-2026 - 00:00:00"), "2026-09-01")
        self.assertEqual(rr._shown_date("2026-09-01"), "2026-09-01")
        # UTC thô lệch ngày (BUG-MR-13) → đọc đúng chữ hiển thị, không tự cộng múi giờ.
        self.assertEqual(rr._shown_date("2026-08-31T17:00:00Z"), "2026-08-31")
        self.assertIsNone(rr._shown_date(""))

    async def _run_063(self, shown):
        ctx = rr.Ctx(MagicMock(), MagicMock(), "TC-MR-063")
        with patch.object(rr, "_open_wallet_internal", AsyncMock()), \
             patch.object(rr.rf, "fill", AsyncMock()), \
             patch.object(rr.rf, "field_error", AsyncMock(return_value="Sai định dạng")), \
             patch.object(rr.rf, "close_form", AsyncMock()), \
             patch.object(rr, "_create_type", AsyncMock(return_value=("10200", "U1", {}))), \
             patch.object(rr, "_detail", AsyncMock(return_value={"Ngày giao dịch": shown})):
            await rr.HANDLERS["TC-MR-063"](ctx)
        return ctx

    async def test_063_raw_utc_fails_bug_mr_13(self):
        ctx = await self._run_063("2026-09-01T00:00:00Z")
        bug = [c for c in ctx.checks if "BUG-MR-13" in c["check"]]
        self.assertEqual(len(bug), 1)
        self.assertFalse(bug[0]["ok"])

    async def test_063_vn_format_passes(self):
        ctx = await self._run_063("01/09/2026")
        self.assertTrue(all(c["ok"] for c in ctx.checks), ctx.checks)

    async def test_010_issue_by_must_be_cs_code(self):
        ctx = rr.Ctx(MagicMock(), MagicMock(), "TC-MR-010")
        with patch.object(rr, "_detail", AsyncMock(return_value={
                rr.DETAIL["issueBy"]: "CSX", rr.DETAIL["reason"]: "Thu hồi từ yêu cầu 10200"})):
            await rr._type6_extra(ctx, "10200", "U1")
        self.assertEqual([c["ok"] for c in ctx.checks], [False, True])


class FreshUserNoteTest(unittest.IsolatedAsyncioTestCase):
    async def test_fresh_user_is_noted(self):
        fixture = MagicMock()
        fixture.fresh_user.return_value = "261005000000099"
        ctx = rr.Ctx(MagicMock(), fixture, "TC-MR-001")
        self.assertEqual(await ctx.fresh_user(), "261005000000099")
        self.assertIn("ℹ️ User test tạo mới: 261005000000099", ctx._lines)


if __name__ == "__main__":
    unittest.main()


class FreezeLinkHandlersTest(unittest.IsolatedAsyncioTestCase):
    def test_registered(self):
        for tc_id in ("TC-MR-064", "TC-MR-068"):
            self.assertIn(tc_id, rr.HANDLERS)

    async def test_user_with_freezes_fails_prep_when_freeze_not_created(self):
        fixture = MagicMock()
        fixture.fresh_user.return_value = "UF"
        ctx = rr.Ctx(MagicMock(), fixture, "TC-MR-064")
        session = MagicMock()
        session.ensure_ready = AsyncMock()
        session.page = MagicMock()
        with patch.object(rr.bfsvc, "_session", session), \
             patch.object(rr.ff, "open_create_form", AsyncMock()), \
             patch.object(rr.ff, "fill_user", AsyncMock(return_value={"balance": "100,000", "zas_id": "Z"})), \
             patch.object(rr.ff, "set_amount", AsyncMock()), \
             patch.object(rr.ff, "select_category", AsyncMock()), \
             patch.object(rr.ff, "set_description", AsyncMock()), \
             patch.object(rr.ff, "close_form", AsyncMock()), \
             patch.object(rr.ff, "submit", AsyncMock(return_value={"posts": [], "notices": []})):
            with self.assertRaises(rr.tfix.FixtureError):
                await rr._user_with_freezes(ctx, [10_000, 20_000])

    async def _run_064(self, options, lines, tickets_read=True):
        ctx = rr.Ctx(MagicMock(), MagicMock(), "TC-MR-064")
        listeners = []
        ctx.page.on = MagicMock(side_effect=lambda ev, fn: listeners.append(fn))
        ctx.page.remove_listener = MagicMock()

        async def toggle(page, checked):
            if tickets_read:
                resp = MagicMock()
                resp.url = "https://x/ce/recover-money/unfreeze-balance-tickets:read?user_id=UF"
                for fn in listeners:
                    fn(resp)

        with patch.object(rr, "_user_with_freezes", AsyncMock(return_value=("UF", ["R1", "R2"]))), \
             patch.object(rr, "_open_wallet_internal", AsyncMock()), \
             patch.object(rr.rf, "fill_user", AsyncMock(return_value={"lines": lines})), \
             patch.object(rr.rf, "set_freeze_toggle", AsyncMock(side_effect=toggle)), \
             patch.object(rr.rf, "freeze_ticket_options", AsyncMock(return_value=options)), \
             patch.object(rr.rf, "close_form", AsyncMock()):
            await rr.HANDLERS["TC-MR-064"](ctx)
        return ctx

    async def test_064_passes_with_two_unticked_tickets(self):
        opts = [{"text": "R1 - 10,000", "checked": False}, {"text": "R2 - 20,000", "checked": False}]
        ctx = await self._run_064(opts, ["Trang - 84", "Số dư ví: 100,000", "Số dư bị phong tỏa: 30,000"])
        self.assertTrue(all(c["ok"] for c in ctx.checks), ctx.checks)

    async def test_064_fails_when_ticket_pre_ticked_or_no_api_call(self):
        opts = [{"text": "R1 - 10,000", "checked": True}, {"text": "R2 - 20,000", "checked": False}]
        ctx = await self._run_064(opts, ["Trang - 84", "Số dư ví: 100,000", "Số dư bị phong tỏa: 30,000"], tickets_read=False)
        failed = [c["check"] for c in ctx.checks if not c["ok"]]
        self.assertIn("Các ticket phong toả chưa tick", failed)
        self.assertTrue(any("unfreeze-balance-tickets:read" in f for f in failed), failed)

    async def test_064_fails_when_frozen_line_differs(self):
        opts = [{"text": "R1 - 10,000", "checked": False}, {"text": "R2 - 20,000", "checked": False}]
        ctx = await self._run_064(opts, ["Số dư ví: 100,000", "Số dư bị phong tỏa: 0"])
        failed = [c["check"] for c in ctx.checks if not c["ok"]]
        self.assertEqual(failed, ['Dòng "Số dư bị phong tỏa: 30,000"'])


class Dot1RegisteredTest(unittest.TestCase):
    def test_all_dot1_cases_registered(self):
        self.assertEqual(sorted(rr.HANDLERS), sorted(DOT1))
