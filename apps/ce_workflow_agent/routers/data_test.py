"""Chuẩn bị dữ liệu test (/data-test): tạo user, link bank, nạp tiền, KYC/NFC."""
from fastapi import APIRouter
import json
import secrets
import time
import random
import asyncio
from fastapi import Request, Depends
from fastapi.responses import RedirectResponse
from services import service_grpc_mmf_deposit as mmfsvc
from services import service_mmf_account as mmfaccsvc
from services import service_grpc_user_ekyc_nfc as nfcsvc
from services import service_grpc_user_life_cycle as ulcsvc
from services import service_grpc_user_profile as upsvc
from services import service_http_bookkeeping as bkksvc
from services import service_grpc_session as sessvc
from services import service_http_bank_binding as bankbindsvc
from web_core import require_login, flash, render
router = APIRouter()


@router.get("/data-test")
async def data_test_page(
    request: Request, nfc_result_token: str = "", user: str = Depends(require_login)
):
    """Trang Data Test độc lập (nhóm Tools) — gọi API THẬT (gRPC + HTTP) để tạo data test, khác
    hẳn tdfsvc (per-feature, chỉ lưu đặc tả/checklist, chưa gọi API nào). Gộp gRPC UserLifeCycle
    (trước đây nằm trong tab Data Test của "Thông tin tài khoản") vào đây vì đây là action tạo
    data chung, không gắn riêng 1 feature nào. LƯU Ý (đổi 2026-08-23): UserID tạo ở đây KHÔNG
    còn được TC-17/18/19 tự dùng nữa — theo yêu cầu người vận hành, mỗi lần Run TC-17/18/19 giờ
    luôn tự tạo UserID + SĐT MỚI HOÀN TOÀN riêng của lần chạy đó (xem
    user_query_regression_run()'s RESET_REQUEST_TC_TYPES block), không đọc/ghi session này nữa.
    Form này vẫn giữ để tạo user gRPC cho mục đích thủ công khác.

    `nfc_result_token` (query param, tuỳ chọn): gắn bởi data_test_get_user_nfc() sau khi redirect
    về đây — xem _pop_nfc_result() để biết vì sao kết quả không đi qua flash message như các action
    khác trên trang này."""
    nfc_result_zalopay_id, nfc_result_json = _pop_nfc_result(nfc_result_token)
    return _render_data_test_page(
        request, nfc_result_zalopay_id=nfc_result_zalopay_id, nfc_result_json=nfc_result_json,
    )

# Giá trị mặc định điền sẵn trên trang Data Test (yêu cầu người vận hành 2026-10-05): mỗi lần mở
# trang có sẵn 1 SĐT + 1 số giấy tờ ngẫu nhiên đúng định dạng và PIN 111111 — người dùng sửa nếu
# muốn, không thì bấm luôn. SĐT dạng 84 + đầu số di động VN + 7 số; số giấy tờ theo cấu trúc CCCD
# 12 số: mã tỉnh 001–096, 1 số thế kỷ/giới tính (0/1 = sinh 1900s, 2/3 = sinh 2000s), 2 số năm
# sinh (1960–1999 hoặc 2000–2006 để đủ 18 tuổi), 6 số ngẫu nhiên. Ngẫu nhiên nên có thể (hiếm) trùng
# SĐT đã có trên QC — RegisterByPhone sẽ báo ALREADY_EXISTS, tải lại trang để lấy số khác.
DATA_TEST_DEFAULT_PIN = "111111"

VN_MOBILE_PREFIXES = (
    "32", "33", "34", "35", "36", "37", "38", "39", "56", "58", "59", "70", "76", "77", "78", "79",
    "81", "82", "83", "84", "85", "86", "88", "89", "90", "91", "92", "93", "94", "96", "97", "98", "99",
)

def _random_test_phone() -> str:
    return "84" + random.choice(VN_MOBILE_PREFIXES) + "".join(random.choices("0123456789", k=7))

def _random_identity_number() -> str:
    province = f"{random.randint(1, 96):03d}"
    century = random.choice("0123")
    year = random.randint(60, 99) if century in "01" else random.randint(0, 6)
    return f"{province}{century}{year:02d}" + "".join(random.choices("0123456789", k=6))

def _render_data_test_page(request: Request, **extra):
    """Helper dùng chung giữa data_test_page() (GET) và các POST route render lại trang này.
    `grpc_phone_number`/`grpc_identity_number` (cùng `grpc_created_user_id`) lưu theo session để
    form "Link Bank" phía dưới tự điền sẵn từ đúng giá trị đã dùng lúc "Tạo user"/"Set KYC" — luồng
    làm từ trên xuống dưới không cần gõ lại (yêu cầu người vận hành 2026-08-28). `default_*` là giá
    trị điền sẵn (sửa được) cho các form tạo user / set KYC — xem _random_test_phone()."""
    return render(
        request, "data_test.html", section="data-test",
        grpc_created_user_id=request.session.get("user_query_grpc_user_id"),
        grpc_phone_number=request.session.get("user_query_grpc_phone_number"),
        grpc_identity_number=request.session.get("user_query_grpc_identity_number"),
        bookkeeping_configured=bool(bkksvc.BOOKKEEPING_HASH_KEY),
        default_phone=_random_test_phone(),
        default_identity=_random_identity_number(),
        default_pin=DATA_TEST_DEFAULT_PIN,
        **extra,
    )

# Cache tạm 1-lần-dùng cho kết quả "Lấy data NFC" (data_test_get_user_nfc()) — nfc_raw.dg2 (ảnh,
# base64) dài tới ~20.000 ký tự, vượt xa giới hạn ~4KB của session cookie (SessionMiddleware ký
# cookie, không có storage phía server) nên không thể đi qua flash() như mọi action khác trên
# trang /data-test. Thay vào đó: route POST lưu kết quả vào dict trong process (KHÔNG phải
# session/cookie), redirect kèm 1 token ngẫu nhiên trong query string, GET /data-test đọc + XOÁ
# ngay (dùng 1 lần) qua _pop_nfc_result(). TTL 5 phút là lưới an toàn cho tab bị bỏ dở giữa chừng
# (redirect luôn xảy ra ngay lập tức trong flow bình thường, không thực sự cần chờ lâu).
_NFC_RESULT_CACHE: dict = {}

_NFC_RESULT_TTL_S = 300

def _stash_nfc_result(zalopay_id: str, result_json: str) -> str:
    token = secrets.token_urlsafe(16)
    _NFC_RESULT_CACHE[token] = (time.time() + _NFC_RESULT_TTL_S, zalopay_id, result_json)
    return token

def _pop_nfc_result(token: str):
    if not token:
        return None, None
    entry = _NFC_RESULT_CACHE.pop(token, None)
    if not entry:
        return None, None
    expires_at, zalopay_id, result_json = entry
    if time.time() > expires_at:
        return None, None
    return zalopay_id, result_json

@router.post("/data-test/quick-full-setup")
async def data_test_quick_full_setup(request: Request, user: str = Depends(require_login)):
    """Tạo nhanh 1 user test ĐẦY ĐỦ trong 1 lần bấm — chạy tuần tự đúng 4 hành động THẬT đã có
    sẵn riêng lẻ trên trang này (Tạo user gRPC -> Set KYC -> Set NFC -> Link Bank), tái dùng thẳng
    các hàm service hiện có (không viết lại logic). Nếu 1 bước fail giữa chừng, các bước TRƯỚC ĐÓ
    đã THẬT SỰ xảy ra rồi (không rollback) — flash báo rõ bước nào fail và UserID đã tạo (nếu có)
    để biết trạng thái dở dang, đồng thời vẫn ghi session để các form riêng lẻ phía dưới tự điền
    sẵn đúng UserID/SĐT/Số giấy tờ, tiếp tục thủ công từ bước bị fail."""
    form = await request.form()
    phone_number = str(form.get("phone_number") or "").strip()
    pin = str(form.get("pin") or "").strip()
    identity_number = str(form.get("identity_number") or "").strip()
    bank_name = str(form.get("bank") or "").strip()
    if not phone_number or not pin or not identity_number or not bank_name:
        flash(
            request,
            "Cần điền đủ Số điện thoại, PIN, Số giấy tờ và chọn Bank để tạo nhanh.", "error",
        )
        return RedirectResponse(url="/data-test", status_code=303)

    try:
        new_user_id = str(await asyncio.to_thread(ulcsvc.register_by_phone, phone_number, pin))
    except ulcsvc.UserLifeCycleError as exc:
        flash(request, f"[1/4] Tạo user thất bại: {exc}", "error")
        return RedirectResponse(url="/data-test", status_code=303)
    request.session["user_query_grpc_user_id"] = new_user_id
    request.session["user_query_grpc_phone_number"] = phone_number

    try:
        await asyncio.to_thread(ulcsvc.set_identity_profile, new_user_id, identity_number)
    except ulcsvc.UserLifeCycleError as exc:
        flash(
            request,
            f"Đã tạo UserID {new_user_id}, nhưng [2/4] Set KYC thất bại: {exc}", "error",
        )
        return RedirectResponse(url="/data-test", status_code=303)
    request.session["user_query_grpc_identity_number"] = identity_number

    try:
        await asyncio.to_thread(nfcsvc.set_user_nfc, new_user_id)
    except nfcsvc.UserEkycNfcError as exc:
        flash(
            request,
            f"UserID {new_user_id} đã Set KYC, nhưng [3/4] Set NFC thất bại: {exc}", "error",
        )
        return RedirectResponse(url="/data-test", status_code=303)

    try:
        zlp_token = await asyncio.to_thread(sessvc.create_session, new_user_id)
        result = await asyncio.to_thread(
            bankbindsvc.link_card_bank, zlp_token, phone_number, identity_number, bank_name,
        )
    except (sessvc.SessionServiceError, bankbindsvc.BankBindingError) as exc:
        flash(
            request,
            f"UserID {new_user_id} đã Set NFC, nhưng [4/4] Link Bank thất bại: {exc}", "error",
        )
        return RedirectResponse(url="/data-test", status_code=303)

    flash(
        request,
        f"✓ Đã tạo nhanh đầy đủ UserID {new_user_id}: Set KYC + Set NFC + Link Bank "
        f"{result['bank_name']} ({result['bank_code']}, accountNo={result['account_no']}).",
    )
    return RedirectResponse(url="/data-test", status_code=303)

@router.post("/data-test/create-user-grpc")
async def data_test_create_user_via_grpc(request: Request, user: str = Depends(require_login)):
    """Tạo user test MỚI qua gRPC thật (service_grpc_user_life_cycle.py, RPC
    RegisterByZaloAndPhone/RegisterByPhone) cho mục đích thủ công. LƯU Ý (đổi 2026-08-23):
    UserID ghi vào session ở đây KHÔNG còn được TC-17/18/19 (Thông tin tài khoản) tự dùng nữa —
    mỗi lần Run 3 TC đó giờ luôn tự tạo UserID + SĐT mới riêng của lần chạy, không đọc session
    này (xem user_query_regression_run())."""
    form = await request.form()
    zalo_id = str(form.get("zalo_id") or "").strip()
    phone_number = str(form.get("phone_number") or "").strip()
    pin = str(form.get("pin") or "").strip()
    display_name = str(form.get("display_name") or "").strip()
    if not phone_number or not pin:
        flash(request, "Cần điền Số điện thoại và PIN để tạo user mới.", "error")
        return RedirectResponse(url="/data-test", status_code=303)
    try:
        if zalo_id:
            new_user_id = await asyncio.to_thread(
                ulcsvc.register_by_zalo_and_phone, zalo_id, phone_number, pin, display_name,
            )
        else:
            new_user_id = await asyncio.to_thread(ulcsvc.register_by_phone, phone_number, pin)
        # Ghi UserID mới vào session (không phải .env/global) — chỉ áp dụng cho trình duyệt/session
        # hiện tại, để TC-17/18/19 tự động dùng UserID này thay vì UserID mặc định dùng chung, xem
        # user_query_regression_run()'s RESET_REQUEST_TC_TYPES block.
        request.session["user_query_grpc_user_id"] = str(new_user_id)
        # Ghi kèm SĐT — để form "Link Bank" phía dưới tự điền sẵn (yêu cầu người vận hành
        # 2026-08-28, luồng làm từ trên xuống: Tạo user -> Set KYC -> Link Bank không cần gõ lại).
        request.session["user_query_grpc_phone_number"] = phone_number
        flash(
            request,
            f"Đã tạo user test mới qua gRPC (UserLifeCycle): UserID {new_user_id}.",
        )
    except ulcsvc.UserLifeCycleError as exc:
        flash(request, f"Không thể tạo user qua gRPC: {exc}", "error")
    return RedirectResponse(url="/data-test", status_code=303)

@router.post("/data-test/reset-grpc-user")
async def data_test_reset_grpc_user(request: Request, user: str = Depends(require_login)):
    """Bỏ UserID gRPC hiện tại (tạo thủ công qua form trên) khỏi session — chỉ ảnh hưởng phần
    hiển thị/thủ công trên trang này. KHÔNG còn ảnh hưởng TC-17/18/19 (mỗi lần Run 3 TC đó đã tự
    tạo UserID mới riêng của lần chạy từ 2026-08-23, không đọc UserID này nữa). Xoá kèm
    phone_number/identity_number đã nhớ theo — reset lại toàn bộ luồng auto-fill từ đầu."""
    request.session.pop("user_query_grpc_user_id", None)
    request.session.pop("user_query_grpc_phone_number", None)
    request.session.pop("user_query_grpc_identity_number", None)
    flash(request, "Đã xoá UserID hiện tại.")
    return RedirectResponse(url="/data-test", status_code=303)

@router.post("/data-test/set-identity-profile")
async def data_test_set_identity_profile(request: Request, user: str = Depends(require_login)):
    """Set KYC identity profile THẬT qua gRPC (service_grpc_user_life_cycle.py, RPC
    SetIdentityProfile) cho 1 user test — dùng ngay sau khi tạo user mới ở form trên để user đó
    có hồ sơ định danh, phục vụ các flow cần KYC. Data mẫu (họ tên/ảnh/ngày cấp...) cố định —
    chỉ UserID/Số giấy tờ đổi theo từng lần gọi, xem service_grpc_user_life_cycle.py."""
    form = await request.form()
    target_user_id = str(form.get("user_id") or "").strip()
    identity_number = str(form.get("identity_number") or "").strip()
    if not target_user_id or not identity_number:
        flash(request, "Cần điền UserID và Số giấy tờ để set KYC.", "error")
        return RedirectResponse(url="/data-test", status_code=303)
    try:
        await asyncio.to_thread(ulcsvc.set_identity_profile, target_user_id, identity_number)
        # Ghi lại Số giấy tờ — để form "Link Bank" phía dưới tự điền sẵn (yêu cầu người vận hành
        # 2026-08-28, cùng lý do với phone_number ở data_test_create_user_via_grpc()).
        request.session["user_query_grpc_identity_number"] = identity_number
        flash(
            request,
            f"Đã set KYC (SetIdentityProfile) cho UserID {target_user_id}, số giấy tờ "
            f"{identity_number}.",
        )
    except ulcsvc.UserLifeCycleError as exc:
        flash(request, f"Không thể set KYC: {exc}", "error")
    return RedirectResponse(url="/data-test", status_code=303)

@router.post("/data-test/set-user-nfc")
async def data_test_set_user_nfc(request: Request, user: str = Depends(require_login)):
    """Set data NFC (chip CCCD) THẬT cho 1 user qua gRPC (service_grpc_user_ekyc_nfc.py, RPC
    SetUserNFC, service UserEkycNfc — khác service UserLifeCycle của 'Set KYC' ở trên). Dùng data
    mẫu cố định (1 bộ NFCDG13 + NFCRaw hợp lệ đã ký thật) — chỉ zalopay_id đổi theo từng lần gọi."""
    form = await request.form()
    zalopay_id = str(form.get("zalopay_id") or "").strip()
    if not zalopay_id:
        flash(request, "Cần điền Zalopay ID để set NFC.", "error")
        return RedirectResponse(url="/data-test", status_code=303)
    try:
        await asyncio.to_thread(nfcsvc.set_user_nfc, zalopay_id)
        flash(request, f"Đã set data NFC (SetUserNFC) cho Zalopay ID {zalopay_id}.")
    except nfcsvc.UserEkycNfcError as exc:
        flash(request, f"Không thể set NFC: {exc}", "error")
    return RedirectResponse(url="/data-test", status_code=303)

@router.post("/data-test/get-user-nfc")
async def data_test_get_user_nfc(request: Request, user: str = Depends(require_login)):
    """Lấy data NFC (chip CCCD) THẬT của 1 user ĐÃ set NFC rồi qua gRPC (service_grpc_user_ekyc_nfc.py,
    RPC GetUserNFC) — dùng khi cần xem/copy lại data NFC cũ để tái sử dụng làm mẫu cho 'Set NFC'.

    Kết quả KHÔNG đi qua flash() như các action khác trên trang này — chứa nfc_raw.dg2 (ảnh,
    base64) dài tới ~20.000 ký tự, vượt xa giới hạn ~4KB của session cookie (SessionMiddleware ký
    cookie, không có storage phía server) và sẽ làm hỏng cả cookie session nếu nhét vào đó. Thay
    vào đó stash qua _stash_nfc_result() (cache trong process, không phải cookie) rồi redirect
    kèm token — giữ đúng pattern redirect-về-/data-test như mọi action khác (khác 1 lần thử ban
    đầu là render thẳng trang tại URL POST này — bị lỗi vì response.url sau đó trỏ vào URL POST-
    only, F5 lại sẽ ăn 405). Trường hợp lỗi (message ngắn) vẫn dùng flash+redirect như thường lệ."""
    form = await request.form()
    zalopay_id = str(form.get("zalopay_id") or "").strip()
    if not zalopay_id:
        flash(request, "Cần điền Zalopay ID để lấy data NFC.", "error")
        return RedirectResponse(url="/data-test", status_code=303)
    try:
        nfc_data = await asyncio.to_thread(nfcsvc.get_user_nfc, zalopay_id)
    except nfcsvc.UserEkycNfcError as exc:
        flash(request, f"Không thể lấy data NFC: {exc}", "error")
        return RedirectResponse(url="/data-test", status_code=303)
    token = _stash_nfc_result(zalopay_id, json.dumps(nfc_data, ensure_ascii=False, indent=2))
    return RedirectResponse(url=f"/data-test?nfc_result_token={token}", status_code=303)

@router.post("/data-test/get-identity-profile")
async def data_test_get_identity_profile(request: Request, user: str = Depends(require_login)):
    """Lấy data eKYC THẬT của 1 user ĐÃ KYC rồi qua gRPC (service_grpc_user_profile.py, RPC
    QueryByUserId, cờ identity_profile=True) — dùng khi cần xem/copy lại data eKYC 1 user cũ, vì
    SetIdentityProfile (ở form 'Set KYC' trên) chỉ set được 1 lần/user, không set đè lại được.
    Kết quả hiển thị qua flash dạng JSON (đã đổi tên 6 field khác tên so với
    SetIdentityProfileRequest — xem service_grpc_user_profile.py), copy được để tái sử dụng."""
    form = await request.form()
    target_user_id = str(form.get("user_id") or "").strip()
    if not target_user_id:
        flash(request, "Cần điền UserID để lấy data eKYC.", "error")
        return RedirectResponse(url="/data-test", status_code=303)
    try:
        profile = await asyncio.to_thread(upsvc.get_identity_profile, target_user_id)
        flash(
            request,
            f"Data eKYC của UserID {target_user_id}: "
            f"{json.dumps(profile, ensure_ascii=False)}",
        )
    except upsvc.UserProfileError as exc:
        flash(request, f"Không thể lấy data eKYC: {exc}", "error")
    return RedirectResponse(url="/data-test", status_code=303)

@router.post("/data-test/push-money")
async def data_test_push_money(request: Request, user: str = Depends(require_login)):
    """Nạp tiền THẬT vào ví 1 user test qua HTTP (service_http_bookkeeping.py,
    add-cash-bookkeeping) — dùng cho data test cần sẵn số dư (Freeze Balance, Thu hồi tiền, TPE
    Transaction...)."""
    form = await request.form()
    target_user_id = str(form.get("user_id") or "").strip()
    amount = str(form.get("amount") or "").strip()
    pmc_id = str(form.get("pmc_id") or "38").strip() or "38"
    trans_type = str(form.get("trans_type") or "1").strip() or "1"
    if not target_user_id or not amount:
        flash(request, "Cần điền UserID và Số tiền để nạp.", "error")
        return RedirectResponse(url="/data-test", status_code=303)
    try:
        result = await asyncio.to_thread(bkksvc.add_cash, target_user_id, amount, pmc_id, trans_type)
        flash(
            request,
            f"Đã gọi add-cash-bookkeeping cho UserID {target_user_id}, số tiền {amount}. "
            f"Response: {result}",
        )
    except bkksvc.BookkeepingError as exc:
        flash(request, f"Không thể nạp tiền: {exc}", "error")
    return RedirectResponse(url="/data-test", status_code=303)

@router.post("/data-test/confirm-mmf-deposit")
async def data_test_confirm_mmf_deposit(request: Request, user: str = Depends(require_login)):
    """Nạp tiền THẬT vào MMF (Micro Money Fund) cho 1 user qua gRPC (service_grpc_mmf_deposit.py,
    RPC ConfirmOrderDeposit) — dùng cho data test cần sẵn số dư MMF (khác 'Nạp tiền' ở trên, nạp
    thẳng vào ví ZaloPay qua HTTP bookkeeping-proxy)."""
    form = await request.form()
    zalopay_id = str(form.get("zalopay_id") or "").strip()
    amount = str(form.get("amount") or "").strip()
    deposit_flow = str(form.get("deposit_flow") or "auto_p2p").strip() or "auto_p2p"
    payment_method = str(form.get("payment_method") or "1").strip() or "1"
    if not zalopay_id or not amount:
        flash(request, "Cần điền Zalopay ID và Số tiền để nạp MMF.", "error")
        return RedirectResponse(url="/data-test", status_code=303)
    try:
        # Bước ngầm: ConfirmOrderDeposit chỉ nạp được cho user ĐÃ có MMF (chưa có → sub_code 1065
        # "user not existed"), nên tạo MMF trước. Lỗi/"đã có sẵn" không chặn việc nạp.
        created, create_note = await asyncio.to_thread(mmfaccsvc.ensure_mmf_account, zalopay_id)
        result = await asyncio.to_thread(
            mmfsvc.confirm_order_deposit, zalopay_id, amount, deposit_flow, payment_method,
        )
        if result["code"] == 0:
            flash(
                request,
                f"{'Đã tạo MMF và n' if created else 'N'}ạp MMF cho Zalopay ID {zalopay_id}, số tiền {amount}: "
                f"{result['message']} (product_code={result['data']['product_code']}, "
                f"app_trans_id={result['data']['app_trans_id']}).",
            )
        else:
            flash(
                request,
                f"ConfirmOrderDeposit trả về lỗi business: code={result['code']} "
                f"sub_code={result['sub_code']} — {result['message']}"
                + ("" if created else f" (bước tạo MMF: {create_note})"),
                "error",
            )
    except mmfsvc.MmfDepositError as exc:
        flash(request, f"Không thể nạp MMF: {exc}", "error")
    return RedirectResponse(url="/data-test", status_code=303)

@router.post("/data-test/link-bank")
async def data_test_link_bank(request: Request, user: str = Depends(require_login)):
    """Link 1 thẻ CARD ảo vào user test THẬT — 2 bước: (1) gRPC SessionService.CreateSession lấy
    zlp_token cho user_id đã tồn tại (service_grpc_session.py, không cần Phone+PIN), (2) HTTP bank
    simulator + bank-mapping-pci web-flow sinh thẻ ảo và bind, xác thực OTP giả lập cố định
    (service_http_bank_binding.py). Chỉ hỗ trợ bank type CARD — xem CARD_BANKS."""
    form = await request.form()
    user_id = str(form.get("user_id") or "").strip()
    phone_number = str(form.get("phone_number") or "").strip()
    identity_number = str(form.get("identity_number") or "").strip()
    bank_name = str(form.get("bank") or "").strip()
    if not user_id or not phone_number or not identity_number or not bank_name:
        flash(request, "Cần điền đủ UserID, Số điện thoại, Số giấy tờ và chọn Bank để link.", "error")
        return RedirectResponse(url="/data-test", status_code=303)
    try:
        zlp_token = await asyncio.to_thread(sessvc.create_session, user_id)
    except sessvc.SessionServiceError as exc:
        flash(request, f"Không thể tạo session cho UserID {user_id}: {exc}", "error")
        return RedirectResponse(url="/data-test", status_code=303)
    try:
        result = await asyncio.to_thread(
            bankbindsvc.link_card_bank, zlp_token, phone_number, identity_number, bank_name,
        )
    except bankbindsvc.BankBindingError as exc:
        flash(request, f"Không thể link bank {bank_name} cho UserID {user_id}: {exc}", "error")
        return RedirectResponse(url="/data-test", status_code=303)
    flash(
        request,
        f"Đã link bank {result['bank_name']} ({result['bank_code']}) cho UserID {user_id}: "
        f"accountNo={result['account_no']}.",
    )
    return RedirectResponse(url="/data-test", status_code=303)
