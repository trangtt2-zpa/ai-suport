"""gRPC client cho service `UserLifeCycle` (`proto/UM/user_life_cycle_20250922.proto`) — GHI
THẬT data user (tạo account mới, khoá/mở khoá, set KYC...) trực tiếp qua gRPC, KHÔNG qua CS Tool
UI/browser automation. Đây là phần "gọi API tạo data thật" của tính năng Data Test (khác hẳn
provider SPEC_ONLY hiện tại của service_test_data_factory.py, vốn chỉ lưu đặc tả, chưa gọi API
nào tạo account/giao dịch/ticket thật).

CHỈ implement 2 method ưu tiên trước theo yêu cầu người vận hành: `RegisterByZaloAndPhone`,
`RegisterByPhone` (tạo user test MỚI, giải quyết đúng vấn đề gặp ở TC-17/18 — UserID dùng chung
260813000001024 bị thiếu SĐT hợp lệ giữa chừng). Các method khác trong proto (LockUser/
UnlockUser/ResetKycLevel/SetIdentityProfile/CloseAccount/...) thêm sau khi cần, theo đúng
pattern dưới đây.

Stub Python (`_pb2.py`/`_pb2_grpc.py`) compile SẴN từ file proto, commit thẳng vào `grpc_stubs/`
(không có build step ở runtime — đúng triết lý "stdlib-only, không workspace tooling" của repo,
xem CLAUDE.md). Regenerate lại bằng lệnh sau nếu file .proto đổi:

    .venv/bin/python -m grpc_tools.protoc -I apps/ce_workflow_agent/proto/UM \\
        --python_out=apps/ce_workflow_agent/grpc_stubs \\
        --grpc_python_out=apps/ce_workflow_agent/grpc_stubs \\
        apps/ce_workflow_agent/proto/UM/user_life_cycle_20250922.proto

Đã verify THẬT trên môi trường QC (2026-08-13): endpoint là TLS trên port 443 (không phải
plaintext) và server yêu cầu 2 gRPC metadata header cho mỗi call — `client-id` và `client-key`
(một cặp credential S2S, tương tự cặp id/secret của các service nội bộ khác — KHÔNG phải cùng
loại `client_id` HMAC của `owl-user-profile` ở user_query.md, đây là service khác). Xác nhận qua
cách server trả lỗi khác nhau theo từng bước thiếu field:
  - Không có `client-id` → `UNAUTHENTICATED: Client id is empty`
  - Có `client-id`, thiếu `client-key` → `UNAUTHENTICATED: Client key is empty`
  - Có cả 2 nhưng giá trị `client-key` sai → `UNAUTHENTICATED: Client key is not matched`
→ cần giá trị THẬT của cặp này từ team quản lý gRPC gateway UserLifeCycle, người vận hành tự
thêm vào .env (`USER_LIFE_CYCLE_GRPC_CLIENT_ID`, `USER_LIFE_CYCLE_GRPC_CLIENT_KEY`).

Đã verify THẬT (2026-08-14, user_id 260814000000022): field `pin` không nhận PIN thô — server
yêu cầu **SHA-256 hex digest** của PIN gốc (server trả `INVALID_ARGUMENT: Pin is empty or has
invalid length` với PIN thô bất kể độ dài/giá trị). Xác nhận qua việc người vận hành cung cấp PIN
hash mẫu khớp chính xác `hashlib.sha256(b"111111").hexdigest()`, sau đó gọi RegisterByPhone với
hash đó qua đúng port/TLS/metadata ở trên → thành công thật. Các hàm dưới đây nhận PIN GỐC từ
caller và tự hash trước khi gửi — caller không cần tự hash."""

import hashlib
import os
import sys
from pathlib import Path
from app_paths import APP_DIR

import grpc

sys.path.insert(0, str(APP_DIR / "grpc_stubs"))
import user_life_cycle_20250922_pb2 as pb2  # noqa: E402
import user_life_cycle_20250922_pb2_grpc as pb2_grpc  # noqa: E402

# host:port thật của service UserLifeCycle trên môi trường QC, ví dụ
# qcgrpc-user-life-cycle.zalopay.vn:443 — PHẢI kèm port, người vận hành tự thêm vào .env.
GRPC_ADDR = os.getenv("USER_LIFE_CYCLE_GRPC_ADDR", "")
# Endpoint thật dùng TLS trên port 443 (verify 2026-08-13) — mặc định true, KHÔNG còn là
# plaintext/insecure như giả định ban đầu lúc chưa có kết nối thật để test.
GRPC_USE_TLS = os.getenv("USER_LIFE_CYCLE_GRPC_USE_TLS", "true").strip().lower() == "true"
GRPC_TIMEOUT_S = float(os.getenv("USER_LIFE_CYCLE_GRPC_TIMEOUT_S", "10"))
# Cặp credential S2S bắt buộc — gửi qua gRPC metadata (`client-id` / `client-key`), không phải
# field trong request message. Server verify 2026-08-13: thiếu/sai sẽ trả UNAUTHENTICATED rõ ràng.
GRPC_CLIENT_ID = os.getenv("USER_LIFE_CYCLE_GRPC_CLIENT_ID", "")
GRPC_CLIENT_KEY = os.getenv("USER_LIFE_CYCLE_GRPC_CLIENT_KEY", "")


class UserLifeCycleError(Exception):
    pass


def _require_addr():
    if not GRPC_ADDR:
        raise UserLifeCycleError(
            "Chưa cấu hình USER_LIFE_CYCLE_GRPC_ADDR trong .env — cần host:port thật của service "
            "UserLifeCycle trên môi trường QC trước khi gọi được (ví dụ "
            "qcgrpc-user-life-cycle.zalopay.vn:443)."
        )
    if not GRPC_CLIENT_ID or not GRPC_CLIENT_KEY:
        raise UserLifeCycleError(
            "Chưa cấu hình USER_LIFE_CYCLE_GRPC_CLIENT_ID / USER_LIFE_CYCLE_GRPC_CLIENT_KEY trong "
            ".env — service UserLifeCycle yêu cầu cặp credential S2S này cho mọi call, cần xin từ "
            "team quản lý gRPC gateway."
        )


def _channel():
    _require_addr()
    if GRPC_USE_TLS:
        return grpc.secure_channel(GRPC_ADDR, grpc.ssl_channel_credentials())
    return grpc.insecure_channel(GRPC_ADDR)


def _metadata():
    return [("client-id", GRPC_CLIENT_ID), ("client-key", GRPC_CLIENT_KEY)]


def _hash_pin(pin: str) -> str:
    return hashlib.sha256(pin.encode()).hexdigest()


def register_by_zalo_and_phone(zalo_id, phone_number, pin, display_name="", avatar=""):
    """Tạo user test MỚI qua RPC `RegisterByZaloAndPhone` — trả về `user_id` thật vừa tạo.
    `pin` là PIN GỐC (vd "111111"), hàm tự hash SHA-256 trước khi gửi.
    Raise UserLifeCycleError nếu kết nối/RPC thất bại (không giả kết quả)."""
    request = pb2.RegisterByZaloAndPhoneRequest(
        zalo_id=zalo_id, phone_number=phone_number, pin=_hash_pin(pin),
        display_name=display_name, avatar=avatar,
    )
    with _channel() as channel:
        stub = pb2_grpc.UserLifeCycleStub(channel)
        try:
            response = stub.RegisterByZaloAndPhone(request, timeout=GRPC_TIMEOUT_S, metadata=_metadata())
        except grpc.RpcError as e:
            raise UserLifeCycleError(
                f"RegisterByZaloAndPhone thất bại: {e.code()} — {e.details()}"
            ) from e
    return response.user_id


def register_by_phone(phone_number, pin):
    """Tạo user test MỚI qua RPC `RegisterByPhone` — trả về `user_id` thật vừa tạo.
    `pin` là PIN GỐC (vd "111111"), hàm tự hash SHA-256 trước khi gửi.
    Raise UserLifeCycleError nếu kết nối/RPC thất bại (không giả kết quả)."""
    request = pb2.RegisterByPhoneRequest(phone_number=phone_number, pin=_hash_pin(pin))
    with _channel() as channel:
        stub = pb2_grpc.UserLifeCycleStub(channel)
        try:
            response = stub.RegisterByPhone(request, timeout=GRPC_TIMEOUT_S, metadata=_metadata())
        except grpc.RpcError as e:
            raise UserLifeCycleError(f"RegisterByPhone thất bại: {e.code()} — {e.details()}") from e
    return response.user_id


# Data KYC mẫu dùng chung cho SetIdentityProfile — người vận hành cung cấp 2026-08-27, đủ để 1
# user test đi qua bước KYC (identity_type=5 CCCD, source=6, ảnh mẫu dùng chung thư mục ekycv3
# test). Chỉ user_id/identity_number đổi theo từng lần gọi (identity_number phải khác nhau giữa
# các user test để tránh trùng CCCD ở hệ thống KYC) — các field còn lại (họ tên/ảnh/ngày cấp...)
# không quan trọng cho mục đích test nên dùng cố định, không cần form nhập tay từng field.
_DEFAULT_IDENTITY_PROFILE = {
    "full_name": "VO VAN A",
    "birthday": 1069772548,
    "gender": 2,
    "identity_type": 5,
    "nationality": "704",
    "source": 6,
    "selfie_url": "ekycv3/2026/2/2/260202000002445-3-default-avatar.png",
    "id_front_img_url": "ekycv3/2026/2/2/260202000002445-1-default-avatar.png",
    "id_back_img_url": "ekycv3/2026/2/2/260202000002445-2-default-avatar.png",
    "issue_date": 1629454175,
    "issue_place": "00",
    "issue_place_text": "CỤC TRƯỞNG CỤC CẢNH SÁT QUẢN LÝ HÀNH CHÍNH VỀ TRẬT TỰ XÃ HỘI",
    "native_place": "",
    "expiration_date": 1895117843,
    "birthplace": "",
    "permanent_address": "",
    "birthday_ymd": {"day": 25, "month": 11, "year": 2003},
    "issue_ymd": {"day": 20, "month": 8, "year": 2021},
    "expiration_ymd": {"day": 20, "month": 1, "year": 2030},
}


def set_identity_profile(user_id, identity_number, full_name=None, birth_year=None):
    """Set KYC identity profile THẬT qua RPC `SetIdentityProfile` (cùng service UserLifeCycle,
    dùng chung `proto/UM/user_life_cycle_20250922.proto`) — dùng ngay sau khi tạo 1 user test mới
    (register_by_zalo_and_phone/register_by_phone) để user đó có hồ sơ định danh, phục vụ các
    flow cần KYC. Data cố định lấy từ `_DEFAULT_IDENTITY_PROFILE`, chỉ `user_id`/`identity_number`
    đổi theo từng lần gọi.

    LƯU Ý: field `kyc_update_date` xuất hiện trong data mẫu ban đầu người vận hành cung cấp
    nhưng KHÔNG tồn tại trong `SetIdentityProfileRequest` (chỉ có ở message đọc `IdentityProfile`
    của `proto/UM/user_profile_20251104.proto`, proto riêng — đối chiếu 2 proto xác nhận field
    tương ứng còn lại đều khớp tên/kiểu, riêng field này thì không) — cố tình bỏ qua, không phải
    thiếu sót.

    Verify THẬT 2026-08-27 (tạo user mới qua register_by_phone rồi set_identity_profile ngay sau
    đó — pass): server validate `identity_number` phải ĐÚNG 12 KÝ TỰ (định dạng CCCD thật), báo
    `INVALID_ARGUMENT: Identity number is empty or has invalid length` với độ dài khác — vd 15 ký
    tự (trùng độ dài UserID) bị từ chối. Cũng xác nhận `user_id` đã set KYC rồi thì gọi lại lần 2
    bị chặn: `FAILED_PRECONDITION: User already has kyc info` — không set đè được, mỗi user chỉ
    set KYC 1 lần qua RPC này.

    Raise UserLifeCycleError nếu kết nối/RPC thất bại (không giả kết quả)."""
    data = dict(_DEFAULT_IDENTITY_PROFILE)
    if birth_year:
        # Đổi năm sinh (vd user dưới 16 tuổi cho Thanh lý số dư): giữ ngày/tháng 25/11 của data mẫu,
        # birthday là epoch giây (UTC) tương ứng.
        import calendar
        import datetime
        data["birthday_ymd"] = {"day": 25, "month": 11, "year": int(birth_year)}
        data["birthday"] = calendar.timegm(datetime.datetime(int(birth_year), 11, 25).timetuple())
    request = pb2.SetIdentityProfileRequest(
        user_id=user_id,
        identity_number=identity_number,
        full_name=full_name or data["full_name"],
        birthday=data["birthday"],
        gender=data["gender"],
        identity_type=data["identity_type"],
        nationality=data["nationality"],
        source=data["source"],
        selfie_url=data["selfie_url"],
        id_front_img_url=data["id_front_img_url"],
        id_back_img_url=data["id_back_img_url"],
        issue_date=data["issue_date"],
        issue_place=data["issue_place"],
        issue_place_text=data["issue_place_text"],
        native_place=data["native_place"],
        expiration_date=data["expiration_date"],
        birthplace=data["birthplace"],
        permanent_address=data["permanent_address"],
        birthday_ymd=pb2.Ymd(**data["birthday_ymd"]),
        issue_ymd=pb2.Ymd(**data["issue_ymd"]),
        expiration_ymd=pb2.Ymd(**data["expiration_ymd"]),
    )
    with _channel() as channel:
        stub = pb2_grpc.UserLifeCycleStub(channel)
        try:
            stub.SetIdentityProfile(request, timeout=GRPC_TIMEOUT_S, metadata=_metadata())
        except grpc.RpcError as e:
            raise UserLifeCycleError(
                f"SetIdentityProfile thất bại: {e.code()} — {e.details()}"
            ) from e
