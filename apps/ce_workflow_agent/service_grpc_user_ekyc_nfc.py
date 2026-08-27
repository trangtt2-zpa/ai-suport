"""gRPC client cho service `UserEkycNfc` (`proto/UM/user_ekyc_nfc_20260112.proto`) — GHI/ĐỌC THẬT
data NFC (chip CCCD) cho 1 user qua gRPC (`SetUserNFC`/`GetUserNFC`) — cùng nhóm "Data Test gRPC"
với `service_grpc_user_life_cycle.py` (tạo user/set KYC ảnh chụp) và `service_grpc_user_profile.py`
(đọc lại eKYC ảnh chụp), nhưng đây là service RIÊNG (`userekycnfc.v1`, khác `user_life_cycle.v1` và
`user_profile.v1`) — ghi/đọc data chip NFC thật của CCCD, khác `SetIdentityProfile`/`QueryByUserId`
(chỉ set/đọc ảnh chụp mặt trước/sau + thông tin cơ bản, không có phần chip NFC).

Stub Python (`_pb2.py`/`_pb2_grpc.py`) compile SẴN từ file proto, commit thẳng vào `grpc_stubs/`
(cùng pattern service_grpc_user_life_cycle.py). Regenerate lại bằng lệnh sau nếu file .proto đổi:

    .venv/bin/python -m grpc_tools.protoc -I apps/ce_workflow_agent/proto/UM \\
        --python_out=apps/ce_workflow_agent/grpc_stubs \\
        --grpc_python_out=apps/ce_workflow_agent/grpc_stubs \\
        apps/ce_workflow_agent/proto/UM/user_ekyc_nfc_20260112.proto

Verify THẬT 2026-08-27: host thật `internal-socialdev.zalopay.vn:443` (LƯU Ý — KHÁC hẳn
`qcgrpc-user-life-cycle.zalopay.vn:443`/`qcgrpc-user-profile.zalopay.vn:443` của 2 service UM kia,
không theo cùng quy ước đặt tên `qcgrpc-*`), cặp `client-id`/`client-key` dùng chung được với
`service_grpc_user_life_cycle.py` (`dev`/...). Server chấp nhận CẢ 2 kiểu tên metadata (gạch
ngang `client-id`/`client-key` VÀ gạch dưới `client_id`/`client_key`, đã test cả 2 đều pass) —
không như lo ngại ban đầu rằng 2 nhóm gRPC gateway có thể khác quy ước.

`get_user_nfc()` (ĐỌC) đã verify pass thật, trả đúng data NFC của user quen thuộc trong session
test (TRẦN THỊ TRANG, CCCD 040300018544). `set_user_nfc()` (GHI) — CHƯA pass thật lần nào, đã thử
2 kịch bản khác nhau, cả 2 đều bị từ chối GIỐNG HỆT `PERMISSION_DENIED:
PermissionDenied:REASON_CODE_BAD_REQUEST`:
  1. User MỚI hoàn toàn (khác identity trong data mẫu) + `dg13.eid_number` đã đổi = chính
     zalopay_id đó (theo yêu cầu người vận hành 2026-08-27, tránh trùng CCCD 040300018544 cố
     định) — vẫn bị từ chối.
  2. Gọi ĐÚNG zalopay_id (250505000000976) khớp thật với identity trong data mẫu (`eid_number`
     giữ nguyên 040300018544) — cũng bị từ chối y hệt.
Kịch bản 2 loại bỏ hẳn giả thuyết ban đầu "do CCCD trùng tài khoản khác" (nếu đúng vậy thì gọi
đúng chủ tài khoản phải pass). Nguyên nhân thật vẫn CHƯA XÁC ĐỊNH — 2 khả năng còn lại: (a) user
250505000000976 đã có `exist_nfc_raw=true` từ trước (verify qua get_user_nfc()), server có thể
chặn set đè giống pattern "chỉ set được 1 lần" đã thấy ở `SetIdentityProfile`
(service_grpc_user_life_cycle.py) — nhưng test kịch bản 1 (user chưa từng có NFC) cũng lỗi y hệt
nên khó khớp giả thuyết này thuần tuý; (b) credential `dev` có quyền ĐỌC nhưng KHÔNG có quyền GHI
trên RPC này — nhiều khả năng nhất hiện tại, nhưng chưa xác nhận được với team quản lý gateway.
`set_user_nfc()` vẫn giữ nguyên eid_number=zalopay_id (đúng yêu cầu, vô hại, và là lựa chọn đúng
nếu sau này đổi sang data mẫu/credential khác thật sự ghi được) — nhưng tính năng "Set NFC" hiện
CHƯA xác nhận chạy thành công thật lần nào.

Data mẫu (`_DEFAULT_DG13`/`_DEFAULT_NFC_RAW`) người vận hành cung cấp 2026-08-27 — 1 bộ dữ liệu
NFC hợp lệ (đã ký thật, `nfc_raw.sod` chứa chữ ký CA thật của CCCD mẫu) dùng chung cho mọi lần
gọi, CHỈ `zalopay_id` đổi theo từng user test. Không có field nào cần đổi tên giữa data mẫu và
`SetUserNFCRequest` (khác `SetIdentityProfile` ở service_grpc_user_life_cycle.py, vốn có 6 field
đổi tên) — tên field trong `NFCDG13`/`NFCRaw` khớp thẳng data mẫu."""

import os
import sys
from pathlib import Path

import grpc

sys.path.insert(0, str(Path(__file__).resolve().parent / "grpc_stubs"))
import user_ekyc_nfc_20260112_pb2 as pb2  # noqa: E402
import user_ekyc_nfc_20260112_pb2_grpc as pb2_grpc  # noqa: E402

GRPC_ADDR = os.getenv("USER_EKYC_NFC_GRPC_ADDR", "")
GRPC_USE_TLS = os.getenv("USER_EKYC_NFC_GRPC_USE_TLS", "true").strip().lower() == "true"
GRPC_TIMEOUT_S = float(os.getenv("USER_EKYC_NFC_GRPC_TIMEOUT_S", "10"))
GRPC_CLIENT_ID = os.getenv("USER_EKYC_NFC_GRPC_CLIENT_ID", "")
GRPC_CLIENT_KEY = os.getenv("USER_EKYC_NFC_GRPC_CLIENT_KEY", "")


class UserEkycNfcError(Exception):
    pass


def _require_addr():
    if not GRPC_ADDR:
        raise UserEkycNfcError(
            "Chưa cấu hình USER_EKYC_NFC_GRPC_ADDR trong .env — cần host:port thật của service "
            "UserEkycNfc trên môi trường QC trước khi gọi được (verify thật 2026-08-27: "
            "internal-socialdev.zalopay.vn:443 — LƯU Ý khác quy ước qcgrpc-* của 2 service UM "
            "còn lại)."
        )
    if not GRPC_CLIENT_ID or not GRPC_CLIENT_KEY:
        raise UserEkycNfcError(
            "Chưa cấu hình USER_EKYC_NFC_GRPC_CLIENT_ID / USER_EKYC_NFC_GRPC_CLIENT_KEY trong "
            ".env — dùng chung được cặp client-id/client-key đã verify thật của "
            "service_grpc_user_life_cycle.py (xác nhận thật 2026-08-27)."
        )


def _channel():
    _require_addr()
    if GRPC_USE_TLS:
        return grpc.secure_channel(GRPC_ADDR, grpc.ssl_channel_credentials())
    return grpc.insecure_channel(GRPC_ADDR)


def _metadata():
    return [("client-id", GRPC_CLIENT_ID), ("client-key", GRPC_CLIENT_KEY)]


# Data NFC mẫu dùng chung cho SetUserNFC — người vận hành cung cấp 2026-08-27 (1 bộ NFCDG13 +
# NFCRaw hợp lệ đã ký thật). Chỉ zalopay_id đổi theo từng lần gọi. Sinh trực tiếp từ JSON gốc
# (không gõ tay lại) để tránh lỗi copy trên các chuỗi base64 rất dài — 1 lần gõ tay trước đó
# từng làm rớt 16 ký tự giữa chuỗi nfc_raw.dg2, phát hiện qua so khớp lại với bản gốc.

_DEFAULT_DG13 = {
    'name_list': ['Võ Văn A'],
    'eid_number': '2603100000112',
    'name': 'Võ Văn A',
    'dob': '25/11/2003',
    'gender': 'Nữ',
    'nationality': 'Việt Nam',
    'ethnicity': 'Kinh',
    'religion': 'Không',
    'place_origin': 'TP.Hồ Chí Minh',
    'place_residence': '123 cmt8',
    'issue_date': '20/08/2021',
    'personal_identify': 'Nốt ruồi C:3cm trên sau mép trái',
    'father_name': 'Võ Văn B',
    'mother_name': 'Huỳnh Thị C',
    'spouse_name': '',
    'cmnd': '012345678',
    'expired_date': '20/01/2030',
    'expired_date_no_limit': False,
}

_DEFAULT_NFC_RAW = {
    'sod': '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',
    'com': '',
    'dg1': 'YV1fH1pJRFZOTTE4MzAzOTM4MjkwNzkxODMwMzkzODI8PDk4MzA2MTY2RjQzMDYxNjhWTk08PDw8PDw8PDw8PDRWTzw8VEhJPEhVWU5IPE5IVTw8PDw8PDw8PDw8PDw=',
    'dg2': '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',
    'dg13': 'bYIB1DCCAdACAQEGBijTFgEACDGCAcEwEQIBARMMMDc5MTgzMDM5MzgyMBoCAQIMFVbDtSBUaOG7iyBIdeG7s25oIE5odTAPAgEDEwoxNi8wNi8xOTgzMAkCAQQMBE7hu68wDwIBBQwKVmnhu4d0IE5hbTAJAgEGDARLaW5oMAsCAQcMBktow7RuZzAWAgEIDBFUUC5I4buTIENow60gTWluaDBuAgEJDGlT4buRIE5ow6AgNzUgxJDGsOG7nW5nIEQxMCwgVOG7lSBEw6JuIFBo4buRIDQ4LCBLaHUgUGjhu5EgMywgUC5Uw6J5IFRo4bqhbmgsIFTDom4gUGjDuiwgVFAuSOG7kyBDaMOtIE1pbmgwLAIBCgwnTuG7kXQgcnXhu5NpIEM6M2NtIHRyw6puIHNhdSBtw6lwIHRyw6FpMA8CAQsTCjEwLzA4LzIwMjEwDwIBDAwKMTYvMDYvMjA0MzAwAgENMBIMEFbDtSBDw7RuZyBMdcO0bmcwFwwVSHXhu7NuaCBUaOG7iyBNxrDhu51pMBoCAQ4wFQwTVHLhuqduIFRoYW5oIE5n4buNYzAOAgEPEwkwMjM2MzU1MTgwFQIBEBMQMDI5NDNFOTdDQzk3MDAwMA==',
    'dg14': 'boIBfjGCAXowDQYIBAB/AAcCAgICAQEwDwYKBAB/AAcCAgMCAgIBATASBgoEAH8ABwICBAICAgECAgENMIIBQgYJBAB/AAcCAgECMIIBMzCB7AYHKoZIzj0CATCB4AIBATAsBgcqhkjOPQEBAiEAqftX26Huqbw+ZgqQnYONcm479iPVJiAoIBNIHR9uU3cwRAQgfVoJdfwsMFfu9nUwQXr/5/uAVcEm3Fxs6UpLRPMwtdkEICbcXGzpSktE8zC12bvXfL+VhBYpXPfhzmvM3Bj/jAe2BEEEi9Kuuct+V8ssS0gv/IG3r7neJ+HjvSPCOkRTvZrOMmJUfvg1w9rE/Zf4RhoUYR3JwndFEy3tjlRcHVTHLwRplwIhAKn7V9uh7qm8PmYKkJ2DjXGMOXqjtWGm95AeDoKXSFanAgEBA0IABCldwn71GRacqhkuHAu8IR5WIDjXi0hwr/VRR/lj437GFi10Ii4f6xU3u2fPQZwwXzy6tp/LfDLFx6Wc7M2+X5o=',
    'dg15': 'b4IBJjCCASIwDQYJKoZIhvcNAQEBBQADggEPADCCAQoCggEBANNUl9M+FRxCE8T+BIt2XpLx3LSOVfDUPCqtAhCzX5TKNv9xQlY9f9rfHQl7Ma1XYb5Ij4Sf3AfcF39JXC4GShET34xfIOoeiPcKShVE5YXinn0PNy9cYLapDP9QUTpSvKbO6uqSPmhOagknhPXgvx16XoM4Qy50aCYg3LIyF83eyMUNG1YlzfAQ40OCnFhTjhLElZSLm16LQ5EAj0x7YuhVtrjoypm/9ywPAuIX4/LC6iW0Fc7T464SIwKKsTbEqcaJycEm4S8R9+LmiNe35n/u9xnMJyLEBZkK2bEbLYOHX9DMVaSw4/0MZbcYUV1f2Zz31elhd3mkmPgolnpBgvMCAwEAAQ==',
}



def set_user_nfc(zalopay_id):
    """Set data NFC THẬT của 1 user qua RPC `SetUserNFC` — dùng data mẫu cố định
    (`_DEFAULT_DG13`/`_DEFAULT_NFC_RAW`, người vận hành cung cấp 2026-08-27), chỉ `zalopay_id` VÀ
    `dg13.eid_number` đổi theo từng lần gọi (`eid_number` = chính `zalopay_id`, người vận hành yêu
    cầu 2026-08-27). Các field còn lại của dg13/nfc_raw giữ nguyên mẫu.

    LƯU Ý: đổi `eid_number` KHÔNG giải quyết được lỗi PERMISSION_DENIED/REASON_CODE_BAD_REQUEST
    đã gặp khi verify thật (đã test cả 2 kịch bản — user mới lẫn đúng user khớp identity trong
    data mẫu — đều lỗi y hệt) — nguyên nhân thật vẫn CHƯA XÁC ĐỊNH, xem module docstring. Function
    này CHƯA từng chạy thành công thật lần nào.

    Raise UserEkycNfcError nếu kết nối/RPC thất bại (không giả kết quả)."""
    dg13_data = dict(_DEFAULT_DG13)
    dg13_data["eid_number"] = str(zalopay_id)
    request = pb2.SetUserNFCRequest(
        zalopay_id=zalopay_id,
        dg13=pb2.NFCDG13(**dg13_data),
        nfc_raw=pb2.NFCRaw(**_DEFAULT_NFC_RAW),
    )
    with _channel() as channel:
        stub = pb2_grpc.UserEkycNfcStub(channel)
        try:
            stub.SetUserNFC(request, timeout=GRPC_TIMEOUT_S, metadata=_metadata())
        except grpc.RpcError as e:
            raise UserEkycNfcError(f"SetUserNFC thất bại: {e.code()} — {e.details()}") from e


def get_user_nfc(zalopay_id):
    """Lấy data NFC (chip CCCD) THẬT của 1 user ĐÃ set NFC rồi qua RPC `GetUserNFC`
    (`need_nfc_raw=True` — tải đủ raw, không chỉ kiểm tra tồn tại). Trả về dict
    `{"dg13": {...}, "nfc_raw": {...}}` — 2 message `NFCDG13`/`NFCRaw` dùng CHUNG tên field với
    `SetUserNFCRequest` (không cần đổi tên như `IdentityProfile` ở service_grpc_user_profile.py),
    dùng thẳng được làm input tham khảo cho `set_user_nfc()`.

    Raise UserEkycNfcError nếu kết nối/RPC thất bại, hoặc user chưa có data NFC — kiểm tra qua
    field `exist_nfc_raw` (đúng field mà chính proto ghi chú dùng để kiểm tra tồn tại, xem
    docstring `GetUserNFCRequest.need_nfc_raw`), không đoán qua field rỗng."""
    request = pb2.GetUserNFCRequest(zalopay_id=zalopay_id, need_nfc_raw=True)
    with _channel() as channel:
        stub = pb2_grpc.UserEkycNfcStub(channel)
        try:
            response = stub.GetUserNFC(request, timeout=GRPC_TIMEOUT_S, metadata=_metadata())
        except grpc.RpcError as e:
            raise UserEkycNfcError(f"GetUserNFC thất bại: {e.code()} — {e.details()}") from e
    if not response.exist_nfc_raw:
        raise UserEkycNfcError(f"User {zalopay_id} chưa có data NFC (exist_nfc_raw=False).")

    dg13 = response.dg13
    nfc_raw = response.nfc_raw
    return {
        "dg13": {
            "name_list": list(dg13.name_list),
            "eid_number": dg13.eid_number,
            "name": dg13.name,
            "dob": dg13.dob,
            "gender": dg13.gender,
            "nationality": dg13.nationality,
            "ethnicity": dg13.ethnicity,
            "religion": dg13.religion,
            "place_origin": dg13.place_origin,
            "place_residence": dg13.place_residence,
            "issue_date": dg13.issue_date,
            "personal_identify": dg13.personal_identify,
            "father_name": dg13.father_name,
            "mother_name": dg13.mother_name,
            "spouse_name": dg13.spouse_name,
            "cmnd": dg13.cmnd,
            "expired_date": dg13.expired_date,
            "expired_date_no_limit": dg13.expired_date_no_limit,
        },
        "nfc_raw": {
            "sod": nfc_raw.sod,
            "com": nfc_raw.com,
            "dg1": nfc_raw.dg1,
            "dg2": nfc_raw.dg2,
            "dg13": nfc_raw.dg13,
            "dg14": nfc_raw.dg14,
            "dg15": nfc_raw.dg15,
        },
    }
