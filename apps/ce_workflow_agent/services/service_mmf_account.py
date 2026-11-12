"""Tạo tài khoản MMF (Số dư sinh lời) cho 1 user test — bước chạy NGẦM trước khi nạp tiền MMF trên
Data Test. `ConfirmOrderDeposit` (service_grpc_mmf_deposit.py) chỉ nạp được cho user ĐÃ có MMF,
còn user chưa có trả "user not existed" (sub_code 1065) — nên route nạp MMF gọi `ensure_mmf_account()`
trước.

Luồng lấy từ TestAZ Procedure #25 "Create MMF account & deposit MMF balance" (2 bước đầu, đúng
những gì app ZaloPay làm khi user bấm đăng ký MMF), host QC `https://qcmmf-user.zalopay.vn`:
  1. `service_grpc_session.create_session()` → zlp_token (Cookie `zlp_token=...`)
  2. GET  /api/v1/users/identity-info              → thông tin giấy tờ (đã eKYC) của user
  3. POST /api/v1/users/binding/submit_user_info   → mở tài khoản MMF (account_type vietqr_only)
User phải đã eKYC (có giấy tờ) — không có thì identity-info rỗng và không mở được MMF."""

import json
import os
import time
import urllib.error
import urllib.request

from services import service_grpc_session as sessionsvc

MMF_USER_URL = os.getenv("MMF_USER_URL", "https://qcmmf-user.zalopay.vn").rstrip("/")
MMF_USER_TIMEOUT_S = float(os.getenv("MMF_USER_TIMEOUT_S", "20"))
# TestAZ procedure chờ 6s sau khi tạo để tài khoản MMF kịp active trước khi nạp.
POST_CREATE_DELAY_S = float(os.getenv("MMF_USER_POST_CREATE_DELAY_S", "6"))

REQUIRED_IDENTITY_FIELDS = ("full_name", "id_number")  # các field còn lại có thể rỗng (vd permanent_address)


class MmfAccountError(Exception):
    def __init__(self, message, already_exists=False):
        super().__init__(message)
        self.already_exists = already_exists


# detail_code 1071 "user already existed" (HTTP 409) — user đã có MMF, không phải lỗi.
ALREADY_EXISTS_DETAIL_CODE = 1071


def _call(method, path, zlp_token, body=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(
        f"{MMF_USER_URL}{path}", data=data, method=method,
        headers={"Cookie": f"zlp_token={zlp_token}", "Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=MMF_USER_TIMEOUT_S) as resp:
            raw = resp.read().decode()
    except urllib.error.HTTPError as e:
        raw = e.read().decode(errors="replace")
        already = False
        try:
            already = (json.loads(raw).get("details") or {}).get("detail_code") == ALREADY_EXISTS_DETAIL_CODE
        except (ValueError, AttributeError):
            pass
        raise MmfAccountError(
            f"{method} {path} trả HTTP {e.code}: {raw[:300]}", already_exists=already
        ) from e
    except urllib.error.URLError as e:
        raise MmfAccountError(f"{method} {path} lỗi kết nối: {e.reason}") from e
    try:
        return json.loads(raw)
    except ValueError as e:
        raise MmfAccountError(f"{method} {path} trả dữ liệu không phải JSON: {raw[:300]}") from e


def create_mmf_account(zalopay_id):
    """Mở tài khoản MMF cho `zalopay_id` bằng giấy tờ eKYC sẵn có. Trả về response của
    submit_user_info. Raise MmfAccountError nếu thiếu session/giấy tờ hoặc API lỗi."""
    try:
        token = sessionsvc.create_session(str(zalopay_id))
    except sessionsvc.SessionServiceError as e:
        raise MmfAccountError(f"Không tạo được session cho {zalopay_id}: {e}") from e

    info = (_call("GET", "/api/v1/users/identity-info", token) or {}).get("data") or {}
    missing = [f for f in REQUIRED_IDENTITY_FIELDS if not info.get(f)]
    if missing:
        raise MmfAccountError(
            f"User {zalopay_id} chưa có đủ giấy tờ eKYC (thiếu {', '.join(missing)}) — "
            "cần eKYC trước khi mở MMF."
        )
    result = _call("POST", "/api/v1/users/binding/submit_user_info", token, {
        "full_name": info["full_name"],
        "identity_code": info["id_number"],
        "identity_issued_date": info.get("issued_date", ""),
        "identity_issued_location": info.get("issued_place", ""),
        "address": info.get("permanent_address", ""),
        "m_uid": "",
        "origin": "",
        "account_type": "vietqr_only",
    })
    time.sleep(POST_CREATE_DELAY_S)
    return result


def ensure_mmf_account(zalopay_id):
    """Cố tạo MMF trước khi nạp; KHÔNG fail cứng — user đã có MMF thì API tạo có thể báo lỗi
    "đã tồn tại", khi đó vẫn nạp tiếp được. Trả (created: bool, note: str); lỗi thật (vd user
    chưa eKYC) được trả trong `note` để caller hiển thị nếu bước nạp sau đó cũng thất bại."""
    try:
        result = create_mmf_account(zalopay_id)
    except MmfAccountError as e:
        if e.already_exists:
            return False, "User đã có tài khoản MMF từ trước, bỏ qua bước tạo."
        return False, str(e)
    code = result.get("code") if isinstance(result, dict) else None
    if code in (None, 0, 1):
        return True, "Đã tạo tài khoản MMF."
    msg = result.get("message") or result
    return False, f"submit_user_info trả code={code}: {msg}"
