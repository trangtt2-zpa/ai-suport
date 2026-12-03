"""Thông tin tài khoản: chạy regression TC-xx (tra cứu, khoá/mở khoá, KYC...)."""
from fastapi import APIRouter
import os
import random
import asyncio
from fastapi import Request, Depends, HTTPException
from automation import browser_ekyc_request as bekycsvc
from automation import browser_userquery as buqsvc
from services import service_grpc_user_life_cycle as ulcsvc
from web_core import require_login
from web_shared import USER_QUERY_TC_CONFIG, _require_test_user_id
from routers.features import (
    _checks_to_result,
    _recorded_run,
    _resolve_override_values,
)
router = APIRouter()


EKYC_TC_RUNNERS = {
    "TC-21": lambda v: bekycsvc.tc21_open_page(),
    "TC-22": lambda v: bekycsvc.tc22_filter_options(),
    "TC-23": lambda v: bekycsvc.tc23_search_all(v["date_from"], v["date_to"]),
    "TC-24": lambda v: bekycsvc.tc24_filter_status(v["date_from"], v["date_to"], v["status"]),
    "TC-25": lambda v: bekycsvc.tc25_filter_kyc_source(v["date_from"], v["date_to"], v["kyc_source"]),
    "TC-26": lambda v: bekycsvc.tc26_search_by_info(v["date_from"], v["date_to"]),
    "TC-27": lambda v: bekycsvc.tc27_range_over_60_days(v["date_from"], v["date_to"]),
    "TC-28": lambda v: bekycsvc.tc28_empty_result(v["date_from"], v["date_to"], v["status"]),
    "TC-29": lambda v: bekycsvc.tc29_view_detail(v["date_from"], v["date_to"]),
    "TC-30": lambda v: bekycsvc.tc30_export(v["date_from"], v["date_to"]),
    "TC-32": lambda v: bekycsvc.tc32_rows_complete_over_pages(v["date_from"], v["date_to"]),
    "TC-33": lambda v: bekycsvc.tc33_update_table(v["date_from"], v["date_to"]),
    "TC-34": lambda v: bekycsvc.tc34_combine_filters(v["date_from"], v["date_to"]),
    "TC-35": lambda v: bekycsvc.tc35_repeat_search(v["date_from"], v["date_to"]),
    "TC-36": lambda v: bekycsvc.tc36_search_userid_rows(v["date_from"], v["date_to"]),
}

async def _run_ekyc_case(tc_id):
    values = _resolve_override_values("user-query", tc_id)
    try:
        result = await EKYC_TC_RUNNERS[tc_id](values)
    except bekycsvc.BrowserEkycError as e:
        raise HTTPException(status_code=400, detail=str(e))
    steps = {c["key"]: {"status": c["status"], "actual": c["actual"]} for c in result["checks"]}
    return {"passed": all(s["status"] == "pass" for s in steps.values()), "steps": steps}

# ── Thông tin tài khoản (User Query) — cùng pattern "run" 1 hành động, nhưng là hành động ĐỌC
# thuần (không tạo/sửa gì) nên rủi ro thấp nhất trong các TC đã tự động hoá. TC-07 là ngoại lệ
# GHI thật (tạo yêu cầu Khóa/Mở khóa tài khoản) — tách khỏi USER_QUERY_TC_CONFIG (chỉ dùng cho
# các TC đọc) để không lẫn với search_profile().
USER_QUERY_LOCK_DESCRIPTION = "Test tự động - CE Agent regression TC-07 (kiểm tra khóa/mở khóa)"

USER_QUERY_UNLOCK_DESCRIPTION = "Test tự động - CE Agent regression TC-07 (khôi phục sau kiểm tra)"

USER_QUERY_MMF_RESTORE_REASON = "Test tự động - CE Agent regression TC-09 (khôi phục sau kiểm tra)"

# TC-14/TC-15 — hậu kiểm KYC (browser_userquery.review_kyc_post_check()). KHÁC mọi TC khác:
# thao tác trên hồ sơ eKYC THẬT của khách hàng thật đang chờ hậu kiểm (dòng đầu danh sách tại
# thời điểm chạy), không phải OUTAPP_TICKET_TEST_USER_ID — đã xác nhận với người vận hành trước
# khi thêm 2 TC này.
USER_QUERY_KYC_DESCRIPTION = "Test tự động - CE Agent regression"

# TC-17/18/19 — tạo yêu cầu Reset Mật khẩu thanh toán/Reset Profile Level/Reset KYC từ THẲNG menu
# "Yêu cầu" (browser_userquery.create_and_process_user_request()) rồi Xử lý ngay. UserID tự tạo
# mới qua gRPC ngay trong lúc Run (xem user_query_regression_run()) — không còn dùng 1 UserID cố
# định dùng chung nữa, vì account dùng chung từng bị đổi/thiếu SĐT hợp lệ giữa các lần chạy.
USER_QUERY_RESET_REQUEST_DESCRIPTION = "Test tự động - CE Agent regression"

USER_QUERY_RESET_REQUEST_PROCESS_DESCRIPTION = "Test tự động - CE Agent regression (xử lý)"

# PIN dùng khi TC-17/18/19 tự tạo UserID mới qua gRPC (RegisterByPhone) — xem
# service_grpc_user_life_cycle.py: định dạng/hash PIN thật server yêu cầu CHƯA xác nhận (server
# trả INVALID_ARGUMENT "Pin is empty or has invalid length" với PIN dạng số thuần bất kể độ dài),
# nên bước tạo user tự động này vẫn có thể fail cho tới khi có xác nhận từ team quản lý service.
USER_QUERY_GRPC_AUTO_CREATE_PIN = os.getenv("USER_QUERY_GRPC_AUTO_CREATE_PIN", "111111")

def _generate_test_phone_number() -> str:
    """Sinh SĐT test ngẫu nhiên (84 + 9 chữ số) cho mỗi lần tự tạo UserID mới qua gRPC — không thể
    dùng lại 1 SĐT cố định vì RegisterByPhone yêu cầu SĐT chưa từng đăng ký."""
    return "84" + "".join(str(random.randint(0, 9)) for _ in range(9))

def _kyc_face_query_step(query: dict) -> dict:
    """Dựng nội dung dòng step 'query' (lọc Trạng thái hậu kiểm) hiển thị trên UI, dùng chung
    cho TC-14/15 (review_kyc_post_check, có thêm 'first_action') và TC-16
    (review_face_authen_post_check, chỉ có 'row_count')."""
    detail = f"Lọc \"Trạng thái hậu kiểm\" = \"{query['status_filter']}\": {query['row_count']} hồ sơ"
    if "first_action" in query:
        detail += f", dòng đầu action cell = \"{query['first_action']}\""
    return {"status": "pass" if query.get("passed") else "fail", "actual": detail}

def _kyc_face_verify_step(post_verify: dict) -> dict:
    """Dựng nội dung dòng step 'verify' (kiểm tra lại hành động hậu kiểm vừa thực hiện có đúng
    chưa, bằng cách lọc lại theo verdict + tìm theo UserID rồi đối chiếu hồ sơ) — dùng chung cho
    TC-14/15/16, xem browser_userquery.py's _verify_reviewed_row()."""
    if post_verify is None:
        return {"status": "fail", "actual": "Không có dữ liệu verify."}
    if post_verify.get("error"):
        return {
            "status": "fail",
            "actual": f"Lỗi khi verify lại: {post_verify['error']}",
        }
    filter_text = f"Lọc \"Trạng thái hậu kiểm\" = \"{post_verify['filter']}\", tìm theo UserID: "
    if post_verify.get("found"):
        detail = (
            filter_text + f"tìm thấy đúng hồ sơ vừa xử lý — Người hậu kiểm/xử lý="
            f"\"{post_verify.get('reviewer')}\", Ngày={post_verify.get('reviewed_at')}"
        )
        return {"status": "pass", "actual": detail}
    return {
        "status": "fail",
        "actual": filter_text + "KHÔNG tìm thấy hồ sơ vừa xử lý trong danh sách đã lọc.",
    }

# TC-01/02/04/05/06 đều gọi chung buqsvc.search_profile(), vốn chỉ trả về 1 dict flat — nhưng
# test_steps trên UI của các TC này có 2-5 dòng riêng, trước đây đều gán chung "key": "run" nên
# JS đổ CÙNG 1 text JSON thô vào MỌI dòng (bug thật gặp: TC-01 chạy xong cả 5 dòng cùng 1 actual
# giống nhau). Build lại đúng breakdown theo dữ liệu THẬT đã có sẵn trong `result`
# (fields/sections/kyc_detail) — không cần thêm automation mới.
_USER_QUERY_LOOKUP_STEP_TCS = {"TC-01", "TC-02", "TC-04", "TC-05", "TC-06"}

def _user_query_lookup_steps(tc_id: str, result: dict) -> dict | None:
    """Dựng dict 'steps' cho các TC tra cứu profile theo 1 trong 5 info_type. TC-02/04/05/06 chỉ
    có 2 bước chung (search/verify_userid); TC-01 (ZALOPAY_ID) có thêm 2 bước riêng
    (kyc_modal/sections) vì search_profile() chỉ verify 2 phần đó ở dạng card, xem
    browser_userquery.py's _verify_kyc_detail_modal()/_verify_expandable_sections(). search_profile()
    đã tự raise BrowserUserQueryError nếu UserID không khớp hoặc có section lỗi — tới được đây
    nghĩa là các verify đó đã pass thật, không cần tự đánh giá lại pass/fail."""
    if tc_id not in _USER_QUERY_LOOKUP_STEP_TCS:
        return None
    fields = result.get("fields") or {}
    userid = fields.get("UserID", result.get("user_id"))
    fields_summary = "; ".join(f"{k}: {v}" for k, v in fields.items()) or "(không đọc được field nào)"
    steps = {
        "search": {"status": "pass", "actual": f"Kết quả tra cứu thật: {fields_summary}"},
        "verify_userid": {
            "status": "pass",
            "actual": f"UserID trong kết quả ({userid}) khớp đúng UserID đã tra cứu — "
                      "search_profile() đã tự verify khi chạy, không tới được đây nếu không khớp.",
        },
    }
    if tc_id == "TC-01":
        steps["login"] = {
            "status": "pass",
            "actual": "Đăng nhập CS Tool (session chung) và vào đúng module Thông tin tài "
                      "khoản, vào được form tra cứu — không lỗi.",
        }
        kyc_detail = result.get("kyc_detail")
        steps["kyc_modal"] = {
            "status": "pass",
            "actual": (
                "Modal 'Thông tin định danh' mở và đóng lại thành công."
                if kyc_detail else
                "Field 'KYC Level' không có tag 'Chi tiết' để bấm (KYC level thấp/chưa định "
                "danh) — bỏ qua bước này, không phải lỗi."
            ),
        }
        sections = result.get("sections") or []
        steps["sections"] = {
            "status": "pass",
            "actual": (
                f"{len(sections)}/{len(sections)} section mở OK: "
                + ", ".join(s["title"] for s in sections)
                if sections else
                "Không có section Collapse để verify (kết quả dạng bảng, không phải card)."
            ),
        }
    return steps

@router.post("/features/user-query/regression/{tc_id}/run")
async def user_query_regression_run(request: Request, tc_id: str, user: str = Depends(require_login)):
    return await _recorded_run("user-query", tc_id, user, lambda: _user_query_run_impl(request, tc_id, user))

async def _user_query_run_impl(request: Request, tc_id: str, user: str):
    if tc_id in EKYC_TC_RUNNERS:  # trang Yêu cầu KYC — không cần user test cố định
        return await _run_ekyc_case(tc_id)
    if tc_id == "TC-31":
        try:
            return _checks_to_result(await buqsvc.verify_wallet_balance_vs_statement(
                _resolve_override_values("user-query", "TC-31")["user_id"]))
        except buqsvc.BrowserUserQueryError as e:
            raise HTTPException(status_code=400, detail=str(e))
    test_user_id = _require_test_user_id()

    if tc_id == "TC-07":
        values = _resolve_override_values("user-query", "TC-07")
        try:
            await buqsvc.create_account_request(
                values["user_id"], "Khóa tài khoản", USER_QUERY_LOCK_DESCRIPTION,
                reason=values["lock_reason"],
            )
            locked = await buqsvc.search_profile(values["user_id"], info_type="ZALOPAY_ID")
            locked_status = locked["fields"].get("Trạng thái", "")
        except buqsvc.BrowserUserQueryError as e:
            raise HTTPException(status_code=400, detail=f"Lỗi khi tạo yêu cầu khóa: {e}")

        try:
            await buqsvc.create_account_request(
                values["user_id"], "Mở khóa tài khoản", USER_QUERY_UNLOCK_DESCRIPTION,
            )
            unlocked = await buqsvc.search_profile(values["user_id"], info_type="ZALOPAY_ID")
            unlocked_status = unlocked["fields"].get("Trạng thái", "")
        except buqsvc.BrowserUserQueryError as e:
            raise HTTPException(
                status_code=400,
                detail=f"Đã khóa thành công (Trạng thái: {locked_status}) NHƯNG mở khóa lại thất "
                       f"bại: {e} — cần vào CS Tool mở khóa tay trước khi chạy các TC khác.",
            )

        passed = "khóa" in locked_status.lower() and unlocked_status.strip() == "Đang hoạt động"
        return {
            "passed": passed, "locked_status": locked_status, "unlocked_status": unlocked_status,
            "steps": {
                "lock": {
                    "status": "pass" if "khóa" in locked_status.lower() else "fail",
                    "actual": f"Trạng thái sau khi tạo yêu cầu khóa: {locked_status}",
                },
                "unlock": {
                    "status": "pass" if unlocked_status.strip() == "Đang hoạt động" else "fail",
                    "actual": f"Trạng thái sau khi tạo yêu cầu mở khóa: {unlocked_status}",
                },
            },
        }

    if tc_id == "TC-08":
        values = _resolve_override_values("user-query", "TC-08")
        try:
            marked = await buqsvc.set_fraud_status(values["user_id"], True, values["fraud_comment"])
        except buqsvc.BrowserUserQueryError as e:
            raise HTTPException(status_code=400, detail=f"Lỗi khi đánh dấu gian lận: {e}")

        try:
            unmarked = await buqsvc.set_fraud_status(values["user_id"], False, values["fraud_comment"])
        except buqsvc.BrowserUserQueryError as e:
            raise HTTPException(
                status_code=400,
                detail=f"Đã đánh dấu gian lận thành công NHƯNG bỏ đánh dấu lại thất bại: {e} — "
                       "cần vào CS Tool bỏ đánh dấu tay trước khi chạy các TC khác.",
            )

        passed = marked["mark_fraud"] is True and unmarked["mark_fraud"] is False
        return {
            "passed": passed,
            "marked_entry": marked["latest_entry"],
            "unmarked_entry": unmarked["latest_entry"],
            "steps": {
                "mark": {
                    "status": "pass" if marked["mark_fraud"] is True else "fail",
                    "actual": f"Dòng lịch sử mới nhất sau khi đánh dấu: {marked['latest_entry']}",
                },
                "unmark": {
                    "status": "pass" if unmarked["mark_fraud"] is False else "fail",
                    "actual": f"Dòng lịch sử mới nhất sau khi bỏ đánh dấu: {unmarked['latest_entry']}",
                },
            },
        }

    if tc_id == "TC-09":
        values = _resolve_override_values("user-query", "TC-09")
        try:
            toggled = await buqsvc.toggle_mmf_lock(values["user_id"], values["toggle_reason"])
        except buqsvc.BrowserUserQueryError as e:
            raise HTTPException(status_code=400, detail=f"Lỗi khi khóa/mở khóa MMF: {e}")

        try:
            restored = await buqsvc.toggle_mmf_lock(values["user_id"], USER_QUERY_MMF_RESTORE_REASON)
        except buqsvc.BrowserUserQueryError as e:
            raise HTTPException(
                status_code=400,
                detail=f"Đã đổi trạng thái MMF thành công (→ {toggled['status_after']}) NHƯNG "
                       f"khôi phục lại thất bại: {e} — cần vào CS Tool đổi tay trước khi chạy "
                       "các TC khác.",
            )

        passed = (
            toggled["status_after"] != toggled["status_before"]
            and restored["status_after"] == toggled["status_before"]
        )
        return {
            "passed": passed,
            "status_before": toggled["status_before"],
            "status_toggled": toggled["status_after"],
            "status_restored": restored["status_after"],
            "steps": {
                "toggle": {
                    "status": "pass" if toggled["status_after"] != toggled["status_before"] else "fail",
                    "actual": f"Trạng thái đổi {toggled['status_before']} → {toggled['status_after']}",
                },
                "restore": {
                    "status": "pass" if restored["status_after"] == toggled["status_before"] else "fail",
                    "actual": f"Trạng thái đổi {toggled['status_after']} → {restored['status_after']}",
                },
            },
        }

    if tc_id == "TC-10":
        try:
            result = await buqsvc.open_device_activity_log(_resolve_override_values("user-query", "TC-10")["user_id"])
        except buqsvc.BrowserUserQueryError as e:
            raise HTTPException(status_code=400, detail=str(e))
        # Cả 2 step hardcode "pass" vì open_device_activity_log() đã raise BrowserUserQueryError
        # trước khi trả kết quả nếu không mở được tab hoặc không có dòng nào khớp user_id — tới
        # được đây nghĩa là cả "open" lẫn "verify_userid" chắc chắn đã thành công.
        return {
            "passed": True, **result,
            "steps": {
                "open": {
                    "status": "pass",
                    "actual": f"Tab mới mở đúng URL {result['url']}, bảng có "
                              f"{result['row_count']} dòng",
                },
                "verify_userid": {
                    "status": "pass",
                    "actual": f"Dòng khớp UserID: {' | '.join(result['matched_row'])}",
                },
            },
        }

    if tc_id == "TC-11":
        try:
            result = await buqsvc.search_request_list(
                request_type="Mở khóa tài khoản",
                search_value=_resolve_override_values("user-query", "TC-11")["user_id"], status="DONE",
                verify_export=True,
            )
        except buqsvc.BrowserUserQueryError as e:
            raise HTTPException(status_code=400, detail=str(e))
        return {
            "passed": result["count"] > 0 and result["exports"] is not None, **result,
            "steps": {
                "filter": {
                    "status": "pass" if result["count"] > 0 else "fail",
                    "actual": (
                        f"Trả về {result['count']} dòng, tất cả khớp đúng cả 3 điều kiện lọc "
                        "(Yêu cầu/UserId/Trạng thái)"
                        if result["count"] > 0
                        else "Trả về 0 dòng — không có yêu cầu nào khớp bộ lọc"
                    ),
                },
                "export": {
                    "status": "pass" if result["exports"] is not None else "fail",
                    "actual": (
                        ", ".join(
                            f"{label}: {info['kind']} ({info['size']} bytes)"
                            for label, info in result["exports"].items()
                        )
                        if result["exports"] is not None
                        else "Không export được file nào"
                    ),
                },
            },
        }

    if tc_id == "TC-12":
        try:
            rows = await buqsvc.bulk_toggle_account_via_file(_resolve_override_values("user-query", "TC-12")["file_path"])
        except buqsvc.BrowserUserQueryError as e:
            raise HTTPException(status_code=400, detail=str(e))
        # "passed" = automation hoàn tất, MỌI dòng có status rõ ràng (đảm bảo sẵn bởi
        # bulk_toggle_account_via_file(), raise nếu không) — KHÔNG có nghĩa mọi dòng đều
        # SUCCESS, vì 1 dòng FAIL do lỗi nghiệp vụ thật (VD unlock account chưa bị khoá) là kết
        # quả hợp lệ cần thấy, không phải lỗi automation.
        return {"passed": True, "rows": rows}

    if tc_id == "TC-13":
        try:
            result = await buqsvc.bulk_toggle_mmf_via_file(_resolve_override_values("user-query", "TC-13")["file_path"])
        except buqsvc.BrowserUserQueryError as e:
            raise HTTPException(status_code=400, detail=str(e))
        return {"passed": result["submitted"], **result}

    if tc_id == "TC-14":
        try:
            result = await buqsvc.review_kyc_post_check(
                "Yêu cầu định danh", "Đạt", USER_QUERY_KYC_DESCRIPTION,
            )
        except buqsvc.BrowserUserQueryError as e:
            raise HTTPException(status_code=400, detail=str(e))
        run_passed = "thành công" in result["message"].lower()
        return {
            "passed": run_passed, **result,
            # Hồ sơ thật xử lý lần này (danh sách đổi liên tục, khác value tĩnh ví dụ trong
            # REGRESSION_CASES) — frontend dùng field này để tự cập nhật dòng "Hồ sơ" của Test
            # Data (xem saveTestDataValue() trong feature_detail.html), theo yêu cầu người vận hành.
            "profile_display": f"UserID {result['user_id']}, EkycID {result['ekyc_id']}",
            "steps": {
                "query": _kyc_face_query_step(result["query"]),
                "run": {"status": "pass" if run_passed else "fail", "actual": result["message"]},
                "verify": _kyc_face_verify_step(result.get("post_verify")),
            },
        }

    if tc_id == "TC-15":
        try:
            result = await buqsvc.review_kyc_post_check(
                "Cập nhật định danh", "Không đạt", USER_QUERY_KYC_DESCRIPTION,
                reason="Số giấy tờ bị mờ",
            )
        except buqsvc.BrowserUserQueryError as e:
            raise HTTPException(status_code=400, detail=str(e))
        run_passed = "thành công" in result["message"].lower()
        return {
            "passed": run_passed, **result,
            "profile_display": f"UserID {result['user_id']}, EkycID {result['ekyc_id']}",
            "steps": {
                "query": _kyc_face_query_step(result["query"]),
                "run": {"status": "pass" if run_passed else "fail", "actual": result["message"]},
                "verify": _kyc_face_verify_step(result.get("post_verify")),
            },
        }

    if tc_id == "TC-16":
        try:
            result = await buqsvc.review_face_authen_post_check("Accept", row_index=-1)
        except buqsvc.BrowserUserQueryError as e:
            raise HTTPException(status_code=400, detail=str(e))
        run_passed = "thành công" in result["message"].lower()
        return {
            "passed": run_passed, **result,
            # Khác TC-14/15: review_face_authen_post_check() không trả ekyc_id, chỉ user_id.
            "profile_display": f"UserID {result['user_id']}",
            "steps": {
                "query": _kyc_face_query_step(result["query"]),
                "run": {"status": "pass" if run_passed else "fail", "actual": result["message"]},
                "verify": _kyc_face_verify_step(result.get("post_verify")),
            },
        }

    if tc_id == "TC-20":
        try:
            result = await buqsvc.view_tap2pay_card_history(_resolve_override_values("user-query", "TC-20")["user_id"])
        except buqsvc.BrowserUserQueryError as e:
            raise HTTPException(status_code=400, detail=str(e))
        return {
            **result,
            "steps": {
                "open": {
                    "status": "pass",
                    "actual": f"Modal '{result['modal_title']}' mở đúng sau khi bấm Card "
                              "Reference ID",
                },
                "search": {
                    "status": "pass",
                    "actual": (
                        f"Bấm 'Tìm kiếm' xong, không lỗi — {result['row_count']} dòng"
                        + (f", hiện '{result['empty_text']}'" if result["empty_text"] else "")
                    ),
                },
                "close": {
                    "status": "pass" if result.get("modal_closed") else "fail",
                    "actual": "Đã đóng modal 'Lịch sử thẻ'" if result.get("modal_closed")
                              else "Modal không xác nhận đã đóng",
                },
            },
        }

    RESET_REQUEST_TC_TYPES = {
        "TC-17": "Reset Mật khẩu thanh toán",
        "TC-18": "Reset Profile Level",
        "TC-19": "Reset KYC",
    }
    if tc_id in RESET_REQUEST_TC_TYPES:
        # Tự tạo UserID MỚI HOÀN TOÀN qua gRPC (RegisterByPhone, SĐT mới mỗi lần — xem
        # _generate_test_phone_number()) ở MỌI lần Run, không tái dùng gì cả — giải quyết đúng
        # vấn đề gốc: UserID cố định dùng chung có thể đã đổi/thiếu SĐT hợp lệ giữa các lần chạy
        # (xem TC-17/18 ở docs/features/user_query.md). Đổi 2026-08-23 (theo yêu cầu người vận
        # hành, sau khi thử phương án "mỗi TC giữ lại UserID riêng của nó" thì đổi ý muốn LUÔN
        # tạo mới): không còn đọc/ghi session cho nhánh này nữa — UserID + SĐT chung
        # (`user_query_grpc_user_id`, tạo qua form "Tạo user qua gRPC" ở /data-test) KHÔNG còn
        # được dùng làm fallback cho TC-17/18/19 nữa, dù form đó vẫn còn và vẫn hoạt động cho
        # mục đích thủ công khác.
        phone_number = _generate_test_phone_number()
        try:
            new_user_id = await asyncio.to_thread(
                ulcsvc.register_by_phone, phone_number, USER_QUERY_GRPC_AUTO_CREATE_PIN,
            )
        except ulcsvc.UserLifeCycleError as exc:
            raise HTTPException(
                status_code=400,
                detail=f"Không thể tự tạo UserID mới qua gRPC trước khi chạy {tc_id}: {exc}",
            )
        effective_user_id = str(new_user_id)
        try:
            result = await buqsvc.create_and_process_user_request(
                effective_user_id, RESET_REQUEST_TC_TYPES[tc_id],
                USER_QUERY_RESET_REQUEST_DESCRIPTION, USER_QUERY_RESET_REQUEST_PROCESS_DESCRIPTION,
            )
        except buqsvc.BrowserUserQueryError as e:
            raise HTTPException(status_code=400, detail=str(e))
        return {
            **result,
            "user_id_used": effective_user_id,
            "phone_number_used": phone_number,
            "steps": {
                "create": {
                    "status": "pass" if result["created_ticket_id"] else "fail",
                    "actual": f"UserID {effective_user_id} — " + result["create_message"]
                              + " — dòng trong danh sách: " + str(result["query_row"]),
                },
                "run": {
                    "status": "pass" if result["passed"] else "fail",
                    "actual": result["process_message"] + f" (trạng thái cuối: {result['final_status']})",
                },
            },
        }

    cfg = USER_QUERY_TC_CONFIG.get(tc_id)
    if cfg is None:
        raise HTTPException(status_code=404, detail=f"Không có cấu hình automation cho {tc_id}")
    values = _resolve_override_values("user-query", tc_id)
    lookup_user_id = values.get("user_id", test_user_id)
    lookup_search_value = values.get("search_value", cfg["search_value"])
    try:
        result = await buqsvc.search_profile(lookup_user_id, info_type=cfg["info_type"],
                                              search_value=lookup_search_value,
                                              expect_not_found=cfg["expect_not_found"])
    except buqsvc.BrowserUserQueryError as e:
        raise HTTPException(status_code=400, detail=str(e))
    steps = _user_query_lookup_steps(tc_id, result)
    return {**result, "steps": steps} if steps else result
