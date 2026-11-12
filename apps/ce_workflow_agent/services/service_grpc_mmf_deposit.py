"""gRPC client cho service `DepositService` (`proto/FMC/deposit.proto`, package
`fin.mmf.deposit.v1`) — GHI THẬT nạp tiền vào MMF (Micro Money Fund — quỹ đầu tư nhỏ lẻ) cho 1
user qua gRPC, RPC `ConfirmOrderDeposit`. Cùng nhóm "Data Test gRPC" với các service_grpc_*.py
khác trong repo, nhưng service HOÀN TOÀN KHÁC nhóm `proto/UM/` (`user_life_cycle.v1`/
`user_profile.v1`/`userekycnfc.v1`, do team UM quản lý) — package `fin.mmf.deposit.v1`, do team
MMF/PE quản lý, endpoint gRPC riêng.

Stub Python (`_pb2.py`/`_pb2_grpc.py`) compile SẴN từ file proto, commit thẳng vào `grpc_stubs/`
(cùng pattern các service_grpc_*.py khác). Regenerate lại bằng lệnh sau nếu file .proto đổi:

    .venv/bin/python -m grpc_tools.protoc -I apps/ce_workflow_agent/proto/FMC \\
        --python_out=apps/ce_workflow_agent/grpc_stubs \\
        --grpc_python_out=apps/ce_workflow_agent/grpc_stubs \\
        apps/ce_workflow_agent/proto/FMC/deposit.proto

`deposit.proto` không có statement `import` nào (tự chứa hoàn toàn) — không cần thêm `-I` nào
khác dù lệnh grpcurl mẫu người vận hành cung cấp có liệt kê thêm nhiều `-import-path` (một số
đường dẫn trong đó thậm chí thuộc máy khác, không tồn tại ở máy này).

Auth VERIFY THẬT (2026-08-27, từ lệnh grpcurl người vận hành cung cấp, đã gọi thành công thật):
metadata `client_id`/`client_key` — LƯU Ý viết GẠCH DƯỚI, KHÁC `client-id`/`client-key` gạch
ngang mà `service_grpc_user_life_cycle.py`/`service_grpc_user_profile.py`/
`service_grpc_user_ekyc_nfc.py` (nhóm `proto/UM/`, service khác đội) dùng — 2 quy ước auth khác
nhau giữa 2 nhóm gRPC gateway, đừng nhầm lẫn khi thêm service mới thuộc 1 trong 2 nhóm này.
Endpoint xác nhận thật: `qcgrpc-mmf-deposit.zalopay.vn:443` (TLS)."""

import os
import sys
from pathlib import Path
from app_paths import APP_DIR

import grpc

sys.path.insert(0, str(APP_DIR / "grpc_stubs"))
import deposit_pb2 as pb2  # noqa: E402
import deposit_pb2_grpc as pb2_grpc  # noqa: E402

GRPC_ADDR = os.getenv("MMF_DEPOSIT_GRPC_ADDR", "")
GRPC_USE_TLS = os.getenv("MMF_DEPOSIT_GRPC_USE_TLS", "true").strip().lower() == "true"
GRPC_TIMEOUT_S = float(os.getenv("MMF_DEPOSIT_GRPC_TIMEOUT_S", "10"))
GRPC_CLIENT_ID = os.getenv("MMF_DEPOSIT_GRPC_CLIENT_ID", "")
GRPC_CLIENT_KEY = os.getenv("MMF_DEPOSIT_GRPC_CLIENT_KEY", "")

# 2 giá trị deposit_flow hợp lệ DUY NHẤT theo đúng chú thích proto (ConfirmOrderDepositRequest.
# deposit_flow) — không phải free-form string.
VALID_DEPOSIT_FLOWS = ("auto_p2p", "auto_personal_QR")


class MmfDepositError(Exception):
    pass


def _require_addr():
    if not GRPC_ADDR:
        raise MmfDepositError(
            "Chưa cấu hình MMF_DEPOSIT_GRPC_ADDR trong .env — cần host:port thật của service "
            "DepositService trên môi trường QC trước khi gọi được (ví dụ "
            "qcgrpc-mmf-deposit.zalopay.vn:443)."
        )
    if not GRPC_CLIENT_ID or not GRPC_CLIENT_KEY:
        raise MmfDepositError(
            "Chưa cấu hình MMF_DEPOSIT_GRPC_CLIENT_ID / MMF_DEPOSIT_GRPC_CLIENT_KEY trong .env "
            "— cần xin từ team quản lý gRPC gateway DepositService (MMF/PE)."
        )


def _channel():
    _require_addr()
    if GRPC_USE_TLS:
        return grpc.secure_channel(GRPC_ADDR, grpc.ssl_channel_credentials())
    return grpc.insecure_channel(GRPC_ADDR)


def _metadata():
    return [("client_id", GRPC_CLIENT_ID), ("client_key", GRPC_CLIENT_KEY)]


def confirm_order_deposit(zalopay_id, amount, deposit_flow="auto_p2p", payment_method=1):
    """Nạp tiền THẬT vào MMF cho 1 user qua RPC `ConfirmOrderDeposit` (Personal QR/P2P flow —
    không cần gọi `CreateOrderDeposit` trước, verify thật qua ví dụ grpcurl người vận hành cung
    cấp gọi thẳng RPC này). `payment_method` mặc định 1 (WBL — Wallet balance), theo đúng enum
    `PaymentMethod` trong proto. Trả về dict `{"code", "message", "sub_code", "data": {...}}` —
    `code == 0` là thành công; các mã lỗi khác đã được liệt kê sẵn trong docstring/comment của
    `ConfirmOrderDepositResponse` (proto/FMC/deposit.proto), KHÔNG raise khi `code != 0` vì đó là
    business response hợp lệ (khác lỗi kết nối/RPC) — caller tự đọc `code`/`sub_code` để quyết
    định coi là thành công hay không.

    Raise MmfDepositError nếu `deposit_flow` không thuộc `VALID_DEPOSIT_FLOWS`, hoặc kết nối/RPC
    thất bại (không giả kết quả)."""
    if deposit_flow not in VALID_DEPOSIT_FLOWS:
        raise MmfDepositError(
            f"deposit_flow '{deposit_flow}' không hợp lệ — chỉ nhận {VALID_DEPOSIT_FLOWS} "
            "(theo đúng chú thích ConfirmOrderDepositRequest.deposit_flow trong proto)."
        )
    request = pb2.ConfirmOrderDepositRequest(
        zalopay_id=int(zalopay_id),
        amount=int(amount),
        deposit_flow=deposit_flow,
        payment_method=int(payment_method),
    )
    with _channel() as channel:
        stub = pb2_grpc.DepositServiceStub(channel)
        try:
            response = stub.ConfirmOrderDeposit(request, timeout=GRPC_TIMEOUT_S, metadata=_metadata())
        except grpc.RpcError as e:
            raise MmfDepositError(f"ConfirmOrderDeposit thất bại: {e.code()} — {e.details()}") from e

    data = response.data
    return {
        "code": response.code,
        "message": response.message,
        "sub_code": response.sub_code,
        "data": {
            "app_trans_id": data.app_trans_id,
            "app_id": data.app_id,
            "amount": data.amount,
            "app_time": data.app_time,
            "app_user": data.app_user,
            "description": data.description,
            "zp_trans_id": data.zp_trans_id,
            "zalopay_id": data.zalopay_id,
            "product_code": data.product_code,
        },
    }
