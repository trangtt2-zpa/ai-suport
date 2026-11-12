"""gRPC client cho service `UserProfile` (`proto/UM/user_profile_20251104.proto`) — ĐỌC data
profile thật (basic/identity/lock/pin/kyc/ref/fd/merchant) qua gRPC, khác hẳn service
`UserLifeCycle` (`service_grpc_user_life_cycle.py`, GHI data). Dùng để lấy lại data eKYC THẬT của
1 user ĐÃ KYC rồi — hữu ích vì `SetIdentityProfile` (service_grpc_user_life_cycle.py) chỉ set
được 1 lần/user (verify thật 2026-08-27), nên khi cần data eKYC của 1 user cũ, phải ĐỌC lại qua
service này thay vì set lại.

Stub Python (`_pb2.py`/`_pb2_grpc.py`) compile SẴN từ file proto, commit thẳng vào `grpc_stubs/`
(cùng pattern service_grpc_user_life_cycle.py, không có build step ở runtime). Regenerate lại
bằng lệnh sau nếu file .proto đổi:

    .venv/bin/python -m grpc_tools.protoc -I apps/ce_workflow_agent/proto/UM \\
        --python_out=apps/ce_workflow_agent/grpc_stubs \\
        --grpc_python_out=apps/ce_workflow_agent/grpc_stubs \\
        apps/ce_workflow_agent/proto/UM/user_profile_20251104.proto

Verify THẬT 2026-08-27 (`get_identity_profile()` gọi thành công thật, trả đúng data eKYC của 1
user quen thuộc trong session test — TRẦN THỊ TRANG, khớp đúng số giấy tờ 040300018544 đã biết từ
trước): endpoint thật `qcgrpc-user-profile.zalopay.vn:443` (LƯU Ý: KHÁC `internal-socialdev.
zalopay.vn:443` — 1 host tưởng chừng hợp lý khác đã thử trước, trả `UNIMPLEMENTED`/404, không
phải service này), cặp `client-id`/`client-key` dùng ĐÚNG pattern + giá trị đã verify thật của
service_grpc_user_life_cycle.py (cùng nằm trong `proto/UM/`, xác nhận đúng là cùng 1 gRPC gateway
nội bộ dùng chung 1 credential — không cần cặp riêng cho từng service UM). LƯU Ý: KHÔNG phải cùng
loại HMAC-SHA256 S2S theo `client_id` của `owl-user-profile` mô tả ở docs/features/user_query.md
— đó là 1 service HTTP tầng aggregator khác hẳn service gRPC `UserProfile` ở đây.

Ánh xạ tên field: response `IdentityProfile` dùng tên KHÁC `SetIdentityProfileRequest`
(service_grpc_user_life_cycle.py) cho cùng 6 field cùng ý nghĩa — `id_number`/`id_type`/
`country_code`/`avatar_image_uri`/`front_image_uri`/`back_image_uri` ở đây tương ứng
`identity_number`/`identity_type`/`nationality`/`selfie_url`/`id_front_img_url`/
`id_back_img_url` bên set. Các field còn lại trùng tên ở cả 2 phía. `get_identity_profile()` dưới
đây trả về dict đã đổi tên đúng 6 field này, dùng thẳng được làm input tham khảo cho
`set_identity_profile()`."""

import os
import sys
from pathlib import Path
from app_paths import APP_DIR

import grpc

sys.path.insert(0, str(APP_DIR / "grpc_stubs"))
import user_profile_20251104_pb2 as pb2  # noqa: E402
import user_profile_20251104_pb2_grpc as pb2_grpc  # noqa: E402

GRPC_ADDR = os.getenv("USER_PROFILE_GRPC_ADDR", "")
GRPC_USE_TLS = os.getenv("USER_PROFILE_GRPC_USE_TLS", "true").strip().lower() == "true"
GRPC_TIMEOUT_S = float(os.getenv("USER_PROFILE_GRPC_TIMEOUT_S", "10"))
GRPC_CLIENT_ID = os.getenv("USER_PROFILE_GRPC_CLIENT_ID", "")
GRPC_CLIENT_KEY = os.getenv("USER_PROFILE_GRPC_CLIENT_KEY", "")

# 6 field bị đổi tên giữa IdentityProfile (response đọc, ở đây) và SetIdentityProfileRequest
# (request ghi, service_grpc_user_life_cycle.py) — cùng ý nghĩa, khác tên field trong 2 proto.
_IDENTITY_FIELD_RENAME = {
    "id_number": "identity_number",
    "id_type": "identity_type",
    "country_code": "nationality",
    "avatar_image_uri": "selfie_url",
    "front_image_uri": "id_front_img_url",
    "back_image_uri": "id_back_img_url",
}


class UserProfileError(Exception):
    pass


def _require_addr():
    if not GRPC_ADDR:
        raise UserProfileError(
            "Chưa cấu hình USER_PROFILE_GRPC_ADDR trong .env — cần host:port thật của service "
            "UserProfile trên môi trường QC trước khi gọi được (verify thật 2026-08-27: "
            "qcgrpc-user-profile.zalopay.vn:443)."
        )
    if not GRPC_CLIENT_ID or not GRPC_CLIENT_KEY:
        raise UserProfileError(
            "Chưa cấu hình USER_PROFILE_GRPC_CLIENT_ID / USER_PROFILE_GRPC_CLIENT_KEY trong .env "
            "— dùng chung được cặp client-id/client-key đã verify thật của "
            "service_grpc_user_life_cycle.py (cùng 1 gRPC gateway nội bộ, xác nhận thật "
            "2026-08-27)."
        )


def _channel():
    _require_addr()
    if GRPC_USE_TLS:
        return grpc.secure_channel(GRPC_ADDR, grpc.ssl_channel_credentials())
    return grpc.insecure_channel(GRPC_ADDR)


def _metadata():
    return [("client-id", GRPC_CLIENT_ID), ("client-key", GRPC_CLIENT_KEY)]


def _ymd_to_dict(ymd):
    return {"day": ymd.day, "month": ymd.month, "year": ymd.year}


def get_identity_profile(user_id):
    """Lấy data eKYC THẬT của 1 user đã KYC rồi qua RPC `QueryByUserId` (chỉ bật cờ
    `identity_profile=True`, không lấy các sub-profile khác không cần cho mục đích này). Trả về
    dict các field của `IdentityProfile`, đã đổi tên đúng 6 field khác tên với
    `SetIdentityProfileRequest` (xem `_IDENTITY_FIELD_RENAME` ở trên) — dict trả về dùng thẳng
    được làm input tham khảo cho `set_identity_profile()` (service_grpc_user_life_cycle.py). Field
    kiểu Ymd (`birthday_ymd`/`issue_ymd`/`expiration_ymd`) trả về dict `{day, month, year}`.

    Raise UserProfileError nếu kết nối/RPC thất bại, hoặc user chưa có identity_profile (chưa
    KYC) — phân biệt qua `HasField()` (proto3 hỗ trợ presence cho field kiểu message), không phải
    đoán qua field rỗng (field rỗng vẫn hợp lệ nếu server trả present nhưng để trống)."""
    request = pb2.QueryByUserIdRequest(user_id=user_id, identity_profile=True)
    with _channel() as channel:
        stub = pb2_grpc.UserProfileStub(channel)
        try:
            response = stub.QueryByUserId(request, timeout=GRPC_TIMEOUT_S, metadata=_metadata())
        except grpc.RpcError as e:
            raise UserProfileError(f"QueryByUserId thất bại: {e.code()} — {e.details()}") from e
    if not response.HasField("identity_profile"):
        raise UserProfileError(f"User {user_id} chưa có identity_profile (chưa KYC).")

    identity = response.identity_profile
    result = {
        "full_name": identity.full_name,
        "birthday": identity.birthday,
        "gender": identity.gender,
        "source": identity.source,
        "issue_date": identity.issue_date,
        "issue_place": identity.issue_place,
        "issue_place_text": identity.issue_place_text,
        "native_place": identity.native_place,
        "expiration_date": identity.expiration_date,
        "birthplace": identity.birthplace,
        "permanent_address": identity.permanent_address,
        "birthday_ymd": _ymd_to_dict(identity.birthday_ymd),
        "issue_ymd": _ymd_to_dict(identity.issue_ymd),
        "expiration_ymd": _ymd_to_dict(identity.expiration_ymd),
    }
    for old_name, new_name in _IDENTITY_FIELD_RENAME.items():
        result[new_name] = getattr(identity, old_name)
    return result
