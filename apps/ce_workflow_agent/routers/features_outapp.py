"""Quản lý chứng từ (Out-App Ticket): chạy regression ①②③ qua API hoặc browser."""
from fastapi import APIRouter
import os
import json
import functools
import asyncio
from pathlib import Path
from fastapi import Depends, Form, HTTPException
from services import service_outapp as osvc
from automation import browser_outapp as bosvc
from automation import browser_userquery as buqsvc
from automation import outapp_fixture
from automation import test_fixture as tfx
from config.tc_configs import OUTAPP_TC_CONFIG
from web_core import require_login
from web_shared import OUTAPP_LIST_TC_RUNNERS, _require_test_user_id
from routers.features import (
    _checks_to_result,
    _recorded_run,
)
router = APIRouter()


@router.post("/features/outapp-ticket/regression/{tc_id}/run")
async def outapp_list_regression_run(tc_id: str, user: str = Depends(require_login)):
    if tc_id not in OUTAPP_LIST_TC_RUNNERS:
        raise HTTPException(status_code=404, detail=f"{tc_id} không có chế độ Run đơn lẻ")

    async def _impl():
        try:
            return _checks_to_result(await OUTAPP_LIST_TC_RUNNERS[tc_id]())
        except bosvc.BrowserOutAppError as e:
            raise HTTPException(status_code=400, detail=str(e))
    return await _recorded_run("outapp-ticket", tc_id, user, _impl)

# ── TC-01..TC-07 (7 request type của Out-App Ticket) — case regression chạy thật, 2 chế độ ──
#
# "api": gọi thẳng REST API owl-out-app-ticket-core (service_outapp.py) — nhanh, không cửa
#        sổ, cần OUTAPP_TICKET_CORE_URL/BFF_URL/SESSION_TOKEN trong .env. CHƯA verify với hệ
#        thống thật, và chỉ hỗ trợ ① (không tự submit chứng từ được — không có browser tab).
# "browser": mở 1 cửa sổ Chromium thật (headed, browser_outapp.py) điều khiển CS Tool y hệt
#        user thật — chậm hơn nhưng nhìn thấy trực tiếp. CHỈ TC-01 (Xác minh chính chủ) đã
#        verify end-to-end thật (2026-07-29) cả 3 nút ①②③ liên tiếp thành công tới "Hoàn thành".
#        TC-02..TC-07 dùng CHUNG code với TC-01 (create_ticket()/submit_documents()/
#        approve_ticket() trong browser_outapp.py đều nhận request_type/bank_source_label/
#        expected_final_status tham số qua OUTAPP_TC_CONFIG dưới đây) nhưng CHƯA chạy thật lần
#        nào — coi là khung sườn, cần chạy live qua UI rồi sửa lại OUTAPP_TC_CONFIG/selector
#        theo DOM/hành vi thật của từng loại (xem docs/features/outapp_ticket.md để biết loại
#        nào đã có mô tả flow, loại nào chưa).
#
# Tên field JSON / status code trong service_outapp.py là suy đoán hợp lý từ tài liệu
# Confluence, CHƯA verify với response thật — cần chỉnh lại sau lần gọi thật đầu tiên.
OUTAPP_STATUS_PENDING = "PENDING"   # "Chờ xử lý"

OUTAPP_STATUS_DONE = "DONE"         # "Hoàn thành"

# ticket_id -> user_id của user MỚI do outapp_fixture tạo ở bước ① — ② Submit chứng từ và ③ Duyệt
# chỉ nhận ticket_id từ trình duyệt nên tra ngược user từ đây; không có (server restart giữa
# chừng, ticket tạo tay) thì rơi về OUTAPP_TICKET_TEST_USER_ID dùng chung như trước.
_OUTAPP_TICKET_USERS_FILE = Path(__file__).resolve().parent / ".data" / "outapp_ticket_users.json"

def _outapp_remember_ticket_user(ticket_id, user_id):
    """Ghi ra file (không chỉ trong bộ nhớ) để ② ③ vẫn tìm đúng user sau khi restart server."""
    try:
        data = json.loads(_OUTAPP_TICKET_USERS_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        data = {}
    data[str(ticket_id)] = str(user_id)
    _OUTAPP_TICKET_USERS_FILE.parent.mkdir(parents=True, exist_ok=True)
    tmp = _OUTAPP_TICKET_USERS_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, _OUTAPP_TICKET_USERS_FILE)

def _outapp_user_for(ticket_id):
    try:
        found = json.loads(_OUTAPP_TICKET_USERS_FILE.read_text(encoding="utf-8")).get(str(ticket_id))
    except (OSError, ValueError):
        found = None
    return found or _require_test_user_id()

def _require_outapp_tc_config(tc_id):
    cfg = OUTAPP_TC_CONFIG.get(tc_id)
    if cfg is None:
        raise HTTPException(status_code=404, detail=f"Không có cấu hình automation cho {tc_id}")
    return cfg

# Text cố định cho 2 action browser_userquery.create_account_request() tự chạy quanh TC-04 (xem
# "lock_before_create"/"unlock_after_approve" ở OUTAPP_TC_CONFIG) — tách hằng số để dễ chỉnh sửa
# nếu cần thêm ngữ cảnh, không lặp lại chuỗi literal ở 2 route bên dưới.
OUTAPP_LOCK_ACCOUNT_DESCRIPTION = ("Test tự động - CE Agent regression: khoá tài khoản trước khi "
                                   "test Mở khoá tài khoản (TC-04)")

OUTAPP_UNLOCK_ACCOUNT_DESCRIPTION = ("Test tự động - CE Agent regression: mở khoá lại tài khoản "
                                     "dùng chung sau khi chạy xong TC-04")

# TC-01/02/03 có step "create" tách riêng theo checkpoint thật của _do_create(); TC-04/07/12
# chỉ có 1 dòng "create" trong REGRESSION_CASES nên gộp cả 5 checkpoint thành 1 chuỗi.
_OUTAPP_CREATE_MULTI_STEP_TCS = {"TC-01", "TC-02", "TC-03"}

_OUTAPP_CREATE_CHECKPOINT_ORDER = ("login", "navigate", "fill", "submit_api", "open_hash_link")

def _outapp_create_steps(tc_id, result, lock_note=None):
    checkpoints = result.get("checkpoints") or {}
    if tc_id in _OUTAPP_CREATE_MULTI_STEP_TCS:
        return {
            key: {"status": "pass", "actual": checkpoints.get(key, "Không có dữ liệu checkpoint")}
            for key in _OUTAPP_CREATE_CHECKPOINT_ORDER
        }
    combined = " → ".join(
        checkpoints.get(key, "?") for key in _OUTAPP_CREATE_CHECKPOINT_ORDER
    )
    if lock_note:
        combined = f"{lock_note} → {combined}"
    return {"create": {"status": "pass", "actual": combined}}

@router.post("/features/outapp-ticket/regression/{tc_id}/create")
async def outapp_regression_create(tc_id: str, mode: str = Form("browser"), user: str = Depends(require_login)):
    return await _recorded_run("outapp-ticket", tc_id, user, lambda: _outapp_regression_create_impl(tc_id, mode, user),
                               step_label="① Tạo ticket:", final=False)

async def _outapp_regression_create_impl(tc_id: str, mode: str, user: str):
    cfg = _require_outapp_tc_config(tc_id)
    fresh_user = None
    if outapp_fixture.enabled() and not (cfg.get("user_profile") or {}).get("shared_user"):
        # User MỚI với điều kiện đầu (KYC 3 + NFC + nhiều bank + số dư > 200.000) cho mỗi lần
        # chạy ① — không dùng account dùng chung. Lỗi chuẩn bị báo rõ bước và user_id đã tạo.
        try:
            make_user = outapp_fixture.get_or_create_user if cfg.get("reuse_user") else outapp_fixture.create_user
            fresh_user = await asyncio.to_thread(
                functools.partial(make_user, cfg.get("user_profile"), topup=cfg.get("topup_on_reuse", 0))
                if cfg.get("reuse_user") else functools.partial(make_user, cfg.get("user_profile")))
        except tfx.FixtureError as e:
            raise HTTPException(status_code=400, detail=str(e))
        test_user_id = fresh_user["user_id"]
    else:
        test_user_id = _require_test_user_id()
    if mode == "api":
        try:
            result = await asyncio.to_thread(
                osvc.create_ticket, test_user_id, cfg["request_type_enum"],
            )
        except osvc.OutAppTicketError as e:
            raise HTTPException(status_code=400, detail=str(e))
        api_ticket_id = result.get("ticketId") or result.get("id")
        if fresh_user and api_ticket_id:
            _outapp_remember_ticket_user(api_ticket_id, test_user_id)
        return {
            "ticket_id": api_ticket_id,
            "hash_link": result.get("hashLink") or result.get("link"),
            "detail_url": f"{bosvc.OUTAPP_TICKET_CS_URL}/{api_ticket_id}" if api_ticket_id else None,
            "status": result.get("status"),
            "user_id": test_user_id,
        }
    lock_note = None
    if cfg.get("lock_before_create"):
        # TC-04 cần account THẬT SỰ đang bị khoá để verify hết được flow "Mở khóa tài khoản" —
        # xem ghi chú ở OUTAPP_TC_CONFIG["TC-04"]. Khoá qua trang Thông tin tài khoản TRƯỚC khi
        # tạo ticket — nếu bước này lỗi thì dừng luôn, không tạo ticket trên 1 account chưa chắc
        # đã bị khoá thật.
        try:
            await buqsvc.create_account_request(
                test_user_id, "Khóa tài khoản", OUTAPP_LOCK_ACCOUNT_DESCRIPTION,
                reason=buqsvc.DEFAULT_LOCK_REASON,
            )
        except buqsvc.BrowserUserQueryError as e:
            raise HTTPException(
                status_code=400,
                detail=f"Không khoá được tài khoản trước khi tạo ticket Mở khoá tài khoản: {e}",
            )
        lock_note = "Đã khoá tài khoản thành công trước khi tạo ticket"
    try:
        result = await bosvc.create_ticket(test_user_id, request_type=cfg["request_type_label"])
    except bosvc.BrowserOutAppError as e:
        raise HTTPException(status_code=400, detail=str(e))
    if fresh_user and result.get("ticket_id"):
        _outapp_remember_ticket_user(result["ticket_id"], test_user_id)
    result["user_id"] = test_user_id
    result["steps"] = _outapp_create_steps(tc_id, result, lock_note=lock_note)
    if fresh_user:
        result["fresh_user"] = fresh_user["description"]
    return result

def _outapp_stage_text(stage):
    uploads = stage.get("uploads") or []
    detail = ", ".join(f"{'✅' if u.get('ok') else '❌'} {u.get('label')}" for u in uploads)
    return (
        f"{stage.get('stage')}: {stage.get('slots_set')}/{stage.get('slots_found')} ảnh set — "
        f"{detail}"
    )

def _outapp_stage_ok(stage):
    uploads = stage.get("uploads") or []
    return bool(uploads) and all(u.get("ok") for u in uploads)

# Số stage THẬT ổn định đã quan sát được cho TC-01/02 (2: "Xác minh nguồn gốc số dư Ví" rồi
# CCCD/chân dung) và TC-03 (1: không có bước "Xác minh nguồn gốc", vào thẳng 4 ảnh) — nhưng số
# giai đoạn nói chung KHÔNG cố định (phụ thuộc điều kiện thật của user), nên nếu số stage thật
# khác kỳ vọng này, _outapp_submit_steps() tự rơi về nhánh gộp 1 key thay vì cố ép vào
# submit_1/submit_2/submit_final và lỗi index.
_OUTAPP_SUBMIT_EXPECTED_STAGES = {"TC-01": 2, "TC-02": 2, "TC-03": 1}

def _outapp_liquidation_cfg(cfg):
    """Thông tin màn cuối "Thanh lý số dư" (phương án + ngân hàng + tài khoản) của TC, hoặc None."""
    if "liquidate_option" not in cfg:
        return None
    return {"option": cfg["liquidate_option"], "bank": cfg.get("liquidate_bank"),
            "full_name": cfg.get("liquidate_full_name"), "account_no": cfg.get("liquidate_account_no"),
            "name_differs": cfg.get("liquidate_name_differs", False), "phone": cfg.get("liquidate_phone")}

def _outapp_ui_expect_checks(tc_id, stages):
    """Đối chiếu UI màn upload với kỳ vọng theo điều kiện user của TC (OUTAPP_TC_CONFIG[tc]
    ["ui_expect"]): bank_frames (số khung ảnh bank; 0 = không có section bank), device_field
    (True/False/None=không kiểm), id_and_selfie (True = có ô 2 mặt giấy tờ + ảnh chân dung).
    Trả list (tên, mong đợi, thực tế, ok)."""
    expect = (OUTAPP_TC_CONFIG.get(tc_id) or {}).get("ui_expect")
    if not expect:
        return []
    uis = [(st, st.get("ui") or {}) for st in stages]
    checks = []
    if "bank_frames" in expect:
        want = expect["bank_frames"]
        bank = next((st for st, ui in uis if ui.get("bank_section")), None)
        got = bank["slots_found"] if bank else 0
        checks.append(("Số khung upload ảnh Bank", str(want), str(got), got == want))
    if expect.get("device_field") is not None:
        want = expect["device_field"]
        got = any(ui.get("device_field") for _, ui in uis)
        checks.append(("Ô Thiết bị từng giao dịch hoặc đăng nhập", "có" if want else "không có",
                       "có" if got else "không có", got == want))
    if expect.get("id_and_selfie"):
        got = any(ui.get("id_section") and ui.get("selfie_section") for _, ui in uis)
        checks.append(("Ô hình chụp 2 mặt giấy tờ tùy thân và hình chân dung", "có",
                       "có" if got else "không có", got))
    return checks

def _outapp_submit_steps(tc_id, result):
    steps = _outapp_submit_steps_core(tc_id, result)
    liq = result.get("liquidation")
    if liq:
        ok = bool(liq.get("success_screen"))
        key = "submit_final" if "submit_final" in steps else next(iter(steps))
        steps[key] = {
            "status": "pass" if steps[key]["status"] == "pass" and ok else "fail",
            "actual": (f"{steps[key]['actual']} | Thanh lý: {liq.get('option')} → {liq.get('bank')}, "
                       f"STK {liq.get('account_no')}, chủ TK {liq.get('full_name')} "
                       + ("→ ✅ Bổ sung thông tin thành công" if ok else "→ ❌ không thấy màn thành công")),
        }
    checks = _outapp_ui_expect_checks(tc_id, result.get("stages") or [])
    if checks:
        text = " | ".join(
            f"{'✅' if ok else '❌'} {name}: {got}" + ("" if ok else f" (mong đợi: {want})")
            for name, want, got, ok in checks)
        all_ok = all(ok for *_, ok in checks)
        last = "submit_final" if "submit_final" in steps else next(iter(steps))
        steps[last] = {
            "status": "pass" if steps[last]["status"] == "pass" and all_ok else "fail",
            "actual": f"{steps[last]['actual']} | UI: {text}",
        }
        result["ui_checks"] = [{"check": n, "expected": w, "actual": g, "ok": ok} for n, w, g, ok in checks]
    return steps

def _outapp_submit_steps_core(tc_id, result):
    stages = result.get("stages") or []
    final_status = result.get("final_status")
    search_error = result.get("search_error")
    final_actual = (
        f"Lỗi khi tìm lại ticket để verify status cuối: {search_error}" if search_error
        else f"Ticket chuyển status: {final_status}"
    )
    final_ok = (not search_error) and final_status == "Chờ xử lý"

    expected_n = _OUTAPP_SUBMIT_EXPECTED_STAGES.get(tc_id)
    if expected_n is not None and len(stages) == expected_n:
        steps = {
            f"submit_{i + 1}": {
                "status": "pass" if _outapp_stage_ok(stages[i]) else "fail",
                "actual": _outapp_stage_text(stages[i]),
            }
            for i in range(expected_n)
        }
        steps["submit_final"] = {"status": "pass" if final_ok else "fail", "actual": final_actual}
        return steps

    combined = "; ".join(_outapp_stage_text(s) for s in stages) + f" | {final_actual}"
    all_ok = all(_outapp_stage_ok(s) for s in stages) and final_ok
    # TC-01/02/03's test_steps rows are keyed submit_1/submit_2/submit_final (no row keyed
    # literally "submit") — if the real stage count doesn't match _OUTAPP_SUBMIT_EXPECTED_STAGES
    # for these 3, falling back to a "submit" key would match 0 rows and leave the whole group
    # stuck on "pending" forever. Anchor to submit_final (always present for these 3) instead, so
    # at least 1 row shows the real combined result. TC-04/07/12/13/14 (expected_n is None) keep
    # the original "submit" key, which does match their only row.
    fallback_key = "submit_final" if expected_n is not None else "submit"
    return {fallback_key: {"status": "pass" if all_ok else "fail", "actual": combined}}

@router.post("/features/outapp-ticket/regression/{tc_id}/submit-documents")
async def outapp_regression_submit_documents(tc_id: str, ticket_id: str = Form(...), mode: str = Form("browser"),
                                              user: str = Depends(require_login)):
    return await _recorded_run("outapp-ticket", tc_id, user, lambda: _outapp_regression_submit_documents_impl(tc_id, ticket_id, mode, user),
                               step_label="② Submit chứng từ:", final=False)

async def _outapp_regression_submit_documents_impl(tc_id: str, ticket_id: str, mode: str,
                                              user: str):
    cfg = _require_outapp_tc_config(tc_id)
    if mode == "api":
        raise HTTPException(status_code=400,
                             detail="Chưa hỗ trợ tự động submit chứng từ ở mode Gọi API — chỉ "
                                    "browser mode có tab thật để thao tác upload ảnh.")
    test_user_id = _outapp_user_for(ticket_id)
    try:
        result = await bosvc.submit_documents(ticket_id, user_id=test_user_id,
                                               bank_source_label=cfg["bank_source_label"],
                                               extra_fields=cfg.get("extra_fields"),
                                               bank_binding_evidence_choice=cfg.get("bank_binding_evidence_choice", "Có"),
                                               liquidation=_outapp_liquidation_cfg(cfg))
    except bosvc.BrowserOutAppError as e:
        raise HTTPException(status_code=400, detail=str(e))
    result["steps"] = _outapp_submit_steps(tc_id, result)
    return result

def _outapp_reject_steps(result):
    old, new = result.get("old_ticket") or {}, result.get("new_ticket")
    verify_ok = bool(result.get("rejected"))
    verify_actual = (f"Lý do: {result.get('reason')} | Trạng thái ticket cũ {old.get('id')} sau khi từ chối: "
                     f"{result.get('status')}")
    if new is None:
        final_ok, final_actual = False, "Không thấy ticket mới nào ở trạng thái 'Tạo mới' của user sau khi từ chối"
    else:
        diffs = result.get("diffs") or []
        count = result.get("new_ticket_count")
        final_ok = not diffs and count == 1
        final_actual = (f"Ticket mới {new.get('id')} trạng thái Tạo mới (hash_link {new.get('hash_link')}); "
                        + ("thông tin giống ticket cũ " + ", ".join(OUTAPP_REJECT_FIELDS) if not diffs else
                           "KHÁC ticket cũ: " + "; ".join(f"{d['field']}: {d['old']} → {d['new']}" for d in diffs))
                        + ("" if count == 1 else f" | có {count} ticket mới (kỳ vọng đúng 1)"))
    return {"verify": {"status": "pass" if verify_ok else "fail", "actual": verify_actual},
            "final": {"status": "pass" if final_ok else "fail", "actual": final_actual}}

OUTAPP_REJECT_FIELDS = bosvc.REJECT_COMPARE_FIELDS

def _outapp_update_link_steps(result):
    verify_ok = bool(result.get("waiting_customer"))
    rows = result.get("link_update_rows") or []
    final_ok = bool(result.get("link_update_created"))
    up = result.get("update_submit")
    if up is None:
        update_step = {"status": "fail", "actual": "Không mở được link cập nhật để nộp ảnh (không đọc được URL từ Lịch sử)"}
    else:
        stage_text = "; ".join(
            f"{st.get('stage')}: {st.get('slots_set')}/{st.get('slots_found')} ảnh"
            + (" — " + ", ".join(f"{'✅' if u.get('ok') else '❌'} {u.get('label')}" for u in st.get("uploads", []))
               if st.get("uploads") else " (chỉ điền thông tin)")
            for st in up.get("stages", [])) or "không có giai đoạn nào"
        screen = (f"✅ {up.get('success_text')}" if up.get("success_screen")
                  else "❌ không thấy màn 'Bổ sung thông tin thành công'")
        want = result.get("expected_update_slots")
        got = sum(st.get("slots_found") or 0 for st in up.get("stages", []))
        slots_ok = want is None or got == want
        slots_text = "" if want is None else f" | Số ảnh cần nộp: {got} ({'✅' if slots_ok else '❌ mong đợi ' + str(want)})"
        update_step = {"status": "pass" if up.get("submitted_ok") and slots_ok else "fail",
                       "actual": f"{up.get('url')} | {stage_text}{slots_text} | {screen}"}
    return {
        "update": update_step,
        "verify": {"status": "pass" if verify_ok else "fail",
                   "actual": f"Trạng thái ticket sau khi bấm 'Chờ khách hàng': {result.get('status')}"},
        "final": {"status": "pass" if final_ok else "fail",
                  "actual": (f"Nhóm thông tin đã chọn: {result.get('chosen_group')} | "
                             f"Lý do đã chọn (ngẫu nhiên): {result.get('chosen_reason') or '(không có lý do)'} | "
                             + (f"Lịch sử có: {rows[0][:200]}" if rows else
                                "Lịch sử KHÔNG có dòng 'Link update'"))},
    }

def _outapp_approve_steps(tc_id, result):
    vba = result.get("verified_before_approve") or {}
    verify_actual = (
        f"Loại yêu cầu: {vba.get('request_type')}, Trạng thái trước duyệt: {vba.get('status_before')}, "
        f"có chứng từ: {vba.get('has_documents')}, bình luận đã lưu: {result.get('comment_posted')}"
    )
    verify_ok = bool(vba) and bool(result.get("comment_posted"))
    final_actual = f"Trạng thái sau khi duyệt: {result.get('status')}"
    if result.get("restore_warning"):
        final_actual += f" | {result['restore_warning']}"
    final_ok = bool(result.get("passed"))

    if tc_id == "TC-07":
        return {"approve": {
            "status": "pass" if verify_ok and final_ok else "fail",
            "actual": f"{verify_actual} | {final_actual}",
        }}
    return {
        "verify": {"status": "pass" if verify_ok else "fail", "actual": verify_actual},
        "final": {"status": "pass" if final_ok else "fail", "actual": final_actual},
    }

@router.post("/features/outapp-ticket/regression/{tc_id}/check-and-approve")
async def outapp_regression_check_and_approve(tc_id: str, ticket_id: str = Form(...), mode: str = Form("browser"),
                                               user: str = Depends(require_login)):
    return await _recorded_run("outapp-ticket", tc_id, user, lambda: _outapp_regression_check_and_approve_impl(tc_id, ticket_id, mode, user),
                               step_label="③ Duyệt:", final=True)

async def _outapp_regression_check_and_approve_impl(tc_id: str, ticket_id: str, mode: str,
                                               user: str):
    cfg = _require_outapp_tc_config(tc_id)
    if mode == "api":
        try:
            detail = await asyncio.to_thread(osvc.get_detail, ticket_id)
        except osvc.OutAppTicketError as e:
            raise HTTPException(status_code=400, detail=str(e))

        status = detail.get("status")
        if status != OUTAPP_STATUS_PENDING:
            return {"passed": False, "status": status,
                    "detail": f"Ticket chưa ở trạng thái Chờ xử lý (hiện tại: {status}) — "
                              f"có thể user chưa hoàn tất submit chứng từ qua hash link (mode api "
                              f"không tự submit được — dùng mode browser với nút ②)."}

        try:
            await asyncio.to_thread(osvc.approve_ticket, ticket_id)
            final = await asyncio.to_thread(osvc.get_detail, ticket_id)
        except osvc.OutAppTicketError as e:
            raise HTTPException(status_code=400, detail=str(e))

        final_status = final.get("status")
        passed = final_status == OUTAPP_STATUS_DONE
        return {"passed": passed, "status": final_status, "detail": f"Trạng thái cuối: {final_status}"}

    test_user_id = _outapp_user_for(ticket_id)
    if cfg.get("final_action") == "wait_customer_update_link":
        try:
            result = await bosvc.wait_customer_and_create_update_link(
                ticket_id, user_id=test_user_id, expected_request_type=cfg["request_type_label"],
                update_group=cfg.get("update_group"))
        except bosvc.BrowserOutAppError as e:
            raise HTTPException(status_code=400, detail=str(e))
        result["expected_update_slots"] = cfg.get("update_slots")
        result["steps"] = _outapp_update_link_steps(result)
        up = result.get("update_submit") or {}
        result["passed"] = bool(result["waiting_customer"] and result["link_update_created"]
                                and result["steps"]["update"]["status"] == "pass")
        return result
    if cfg.get("final_action") == "reject":
        try:
            result = await bosvc.reject_ticket(ticket_id, user_id=test_user_id,
                                               reason=cfg["reject_reason"],
                                               expected_request_type=cfg["request_type_label"])
        except bosvc.BrowserOutAppError as e:
            raise HTTPException(status_code=400, detail=str(e))
        result["steps"] = _outapp_reject_steps(result)
        result["passed"] = bool(result["rejected"] and result["same_info"] and result["new_ticket_count"] == 1)
        return result
    try:
        result = await bosvc.approve_ticket(ticket_id, user_id=test_user_id,
                                             expected_request_type=cfg["request_type_label"],
                                             expected_final_status=cfg["expected_final_status"],
                                             settle_seconds=cfg.get("approve_settle_seconds", 0))
        approve_error = None
    except bosvc.BrowserOutAppError as e:
        result = None
        approve_error = str(e)

    unlock_warning = None
    if cfg.get("unlock_after_approve"):
        # OUTAPP_TICKET_TEST_USER_ID dùng chung cho mọi TC khác — LUÔN trả về trạng thái hoạt
        # động sau TC-04 bất kể ③ ở trên pass hay fail, để không kẹt các TC khác chạy sau. Lỗi ở
        # bước này KHÔNG được che mất kết quả approve gốc — chỉ đính kèm cảnh báo.
        try:
            await buqsvc.create_account_request(
                test_user_id, "Mở khóa tài khoản", OUTAPP_UNLOCK_ACCOUNT_DESCRIPTION,
            )
        except buqsvc.BrowserUserQueryError as e:
            unlock_warning = (
                f"Đã thử tạo lại yêu cầu 'Mở khóa tài khoản' để trả account dùng chung về trạng "
                f"thái hoạt động NHƯNG THẤT BẠI: {e} — cần vào CS Tool mở khoá tay trước khi chạy "
                f"các TC khác."
            )

    if approve_error is not None:
        detail = approve_error if not unlock_warning else f"{approve_error} | {unlock_warning}"
        raise HTTPException(status_code=400, detail=detail)
    if unlock_warning:
        result["restore_warning"] = unlock_warning
    result["steps"] = _outapp_approve_steps(tc_id, result)
    if cfg.get("recovery_approve") and result.get("passed"):
        try:
            rec = await bosvc.approve_liquidation_recovery(ticket_id)
        except bosvc.BrowserOutAppError as e:
            raise HTTPException(status_code=400, detail=f"Duyệt ticket Thu hồi nối tiếp thất bại: {e}")
        result["recovery"] = {k: rec[k] for k in ("recovery_id", "approvals", "recovery_status", "final_status")}
        result["steps"]["approve"] = result["steps"].pop("final")  # "Chờ thanh lý số dư" sau Chấp thuận
        result["steps"].update({c["key"]: {"status": c["status"], "actual": c["actual"]} for c in rec["checks"]})
        result["passed"] = all(v["status"] == "pass" for v in result["steps"].values())
        result["status"] = rec["final_status"] or result.get("status")
    return result
