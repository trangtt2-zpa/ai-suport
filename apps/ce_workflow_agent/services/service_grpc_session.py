"""gRPC client cho service `SessionService` (`proto/UM/session_service_20231031.proto`) — tạo
session THẬT cho 1 user đã tồn tại để lấy `zlp_token` (dùng làm Cookie `zlp_token=...` khi gọi
các API web-flow khác, vd bank-binding — xem service_http_bank_binding.py). Đây là 1 phần của
tính năng "Link Bank" trên Data Test — không cần Phone+PIN/đăng nhập: `CreateSessionReq` chỉ cần
`zalopay_id` đã tồn tại (từ user đã tạo qua service_grpc_user_life_cycle.py) + 1 khối `meta`
(thông tin thiết bị) là mint được session mới, `Session.id` trong response chính là `zlp_token`.

Stub Python compile sẵn từ `proto/UM/session_service_20231031.proto` (đã strip
`validate/validate.proto` — xem comment trong file .proto, không ảnh hưởng wire format), commit
thẳng vào `grpc_stubs/`, đúng convention `service_grpc_user_life_cycle.py`. Regenerate:

    .venv/bin/python -m grpc_tools.protoc -I apps/ce_workflow_agent/proto/UM \\
        --python_out=apps/ce_workflow_agent/grpc_stubs \\
        --grpc_python_out=apps/ce_workflow_agent/grpc_stubs \\
        apps/ce_workflow_agent/proto/UM/session_service_20231031.proto

Verify THẬT 2026-08-28: host `internal-socialdev.zalopay.vn:443` (TLS) — trùng host với
`USER_EKYC_NFC_GRPC_ADDR`/`USER_PROFILE_GRPC_ADDR` (cùng 1 gRPC gateway nội bộ), nhưng LƯU Ý cặp
`client-id`/`client-key` KHÔNG dùng chung được với 2 service đó — đã thử cả `dev` (dùng cho
UserLifeCycle/UserProfile) lẫn `qc` (dùng cho UserEkycNfc), cả 2 đều bị `UNAUTHENTICATED:
REASON_CODE_CLIENT_NOT_AUTHENTICATE`. Credential đúng cho riêng SessionService là 1 cặp
`client-id`/`client-key` KHÁC (`zalopay-automation`/...) — mỗi service trên gateway này có thể có
quyền credential riêng, đừng giả định dùng chung được giữa các service."""

import os
import sys
from pathlib import Path
from app_paths import APP_DIR

import grpc

sys.path.insert(0, str(APP_DIR / "grpc_stubs"))
import session_service_20231031_pb2 as pb2  # noqa: E402
import session_service_20231031_pb2_grpc as pb2_grpc  # noqa: E402

GRPC_ADDR = os.getenv("SESSION_GRPC_ADDR", "")
GRPC_USE_TLS = os.getenv("SESSION_GRPC_USE_TLS", "true").strip().lower() == "true"
GRPC_TIMEOUT_S = float(os.getenv("SESSION_GRPC_TIMEOUT_S", "10"))
GRPC_CLIENT_ID = os.getenv("SESSION_GRPC_CLIENT_ID", "")
GRPC_CLIENT_KEY = os.getenv("SESSION_GRPC_CLIENT_KEY", "")

# Data thiết bị mock cố định — SessionService chỉ cần 1 khối meta hợp lệ (không rỗng), không
# cross-check với thiết bị thật nào, nên dùng giá trị cố định cho mọi lần gọi.
DEFAULT_DEVICE_ID = "ai-suport-databank"
DEFAULT_DEVICE_OS = "ANDROID"
DEFAULT_DEVICE_MODEL = "mock"
DEFAULT_PLATFORM = "ZPI"
DEFAULT_APP_VERSION = "9.9.9"
DEFAULT_USER_AGENT = "ai-suport-databank/1.0"
DEFAULT_USER_IP = "127.0.0.1"


class SessionServiceError(Exception):
    pass


def _require_config():
    if not GRPC_ADDR:
        raise SessionServiceError(
            "Chưa cấu hình SESSION_GRPC_ADDR trong .env — cần host:port thật của SessionService "
            "(ví dụ internal-socialdev.zalopay.vn:443)."
        )
    if not GRPC_CLIENT_ID or not GRPC_CLIENT_KEY:
        raise SessionServiceError(
            "Chưa cấu hình SESSION_GRPC_CLIENT_ID / SESSION_GRPC_CLIENT_KEY trong .env — "
            "SessionService yêu cầu cặp credential S2S này cho mọi call."
        )


def _channel():
    _require_config()
    if GRPC_USE_TLS:
        return grpc.secure_channel(GRPC_ADDR, grpc.ssl_channel_credentials())
    return grpc.insecure_channel(GRPC_ADDR)


def _metadata():
    return [("client-id", GRPC_CLIENT_ID), ("client-key", GRPC_CLIENT_KEY)]


def create_session(zalopay_id: str, dur_expire_second: int = 3600) -> str:
    """Tạo session THẬT cho `zalopay_id` đã tồn tại, trả về `zlp_token` (chính là `Session.id`
    của response). Raise SessionServiceError nếu thiếu config hoặc RPC thất bại."""
    request = pb2.CreateSessionReq(
        zalopay_id=zalopay_id,
        meta=pb2.Session.Meta(
            device_id=DEFAULT_DEVICE_ID,
            device_os=DEFAULT_DEVICE_OS,
            device_model=DEFAULT_DEVICE_MODEL,
            platform=DEFAULT_PLATFORM,
            app_version=DEFAULT_APP_VERSION,
            user_agent=DEFAULT_USER_AGENT,
            user_ip=DEFAULT_USER_IP,
        ),
        dur_expire_second=dur_expire_second,
    )
    with _channel() as channel:
        stub = pb2_grpc.SessionServiceStub(channel)
        try:
            response = stub.CreateSession(request, timeout=GRPC_TIMEOUT_S, metadata=_metadata())
        except grpc.RpcError as e:
            raise SessionServiceError(f"CreateSession thất bại: {e.code()} — {e.details()}") from e
    return response.id
