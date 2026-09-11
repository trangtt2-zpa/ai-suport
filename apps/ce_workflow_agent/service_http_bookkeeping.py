"""HTTP client cho service `bookkeeping-proxy` (`add-cash-bookkeeping`) — GHI THẬT, nạp tiền vào
ví của 1 user test qua HTTP S2S (khác gRPC UserLifeCycle) — phần "HTTP" của tính năng Data Test,
xem service_grpc_user_life_cycle.py cho phần gRPC. Dùng để tạo data test có số dư sẵn cho các
feature cần số dư (Freeze Balance, Thu hồi tiền, TPE Transaction...) mà gRPC UserLifeCycle không
tạo được (RegisterByPhone chỉ tạo user mới, không nạp tiền).

Request mẫu do người vận hành cung cấp (`push_money_wbl`):

    curl --location 'https://qc-pe-bookkeeping-proxy.zalopay.vn/bookkeeping/add-cash-bookkeeping/' \\
      --header 'Content-Type: application/json' \\
      --data '{"data":{"transID":"...","appID":"454","appTransID":"k6_...","transReqDate":"...",
                "amount":"20000","pmcID":"38","transType":"1","appUser":"...",
                "embedData":"{\\"type\\":\\"api\\",\\"automation\\":true}"},
               "reqdate":"...","clientid":"2","sig":"<64-hex SHA-256>"}'

Công thức tính `sig` — xác nhận thật 2026-08-14 từ người vận hành (khớp code JS phía k6 test
script tạo ra file mẫu ở trên):

    const sigInput = `${appTransID}|${amount}|${zaloPayId}|${reqdate}|${BOOKKEEPING_KEY}`;
    const sig = CryptoJS.SHA256(sigInput).toString(CryptoJS.enc.Hex);

`zaloPayId` ở đây chính là field `appUser` trong `data` (không phải 1 field JSON riêng tên
`zaloPayId`) — chỉ là tên biến local phía JS. `reqdate` là field ngoài `data` (không phải
`transReqDate`, dù ví dụ mẫu 2 giá trị này trùng nhau). LƯU Ý: `BOOKKEEPING_HASH_KEY` trong `.env`
từng bị điền NHẦM bằng chính giá trị `sig` mẫu (`c7fcc2db...`) thay vì secret key thật — sig là
output tính SẴN cho 1 request cụ thể trong quá khứ, không thể vừa là input vừa là output của cùng
1 phép hash — cần secret key THẬT (khác giá trị sig) để tính đúng cho request mới.

Verify thật 2026-09-11 (gọi add_cash() qua route /data-test/push-money cho 1 user test mới tạo):
`.env` hiện tại VẪN còn đúng giá trị sig mẫu cũ (`c7fcc2...`) — request trả về
`{"returncode": -17, "returnmessage": "INVALID_CLIENT_SIGNATURE"}`, xác nhận lỗi lịch sử này CHƯA
từng được sửa. Không tự đoán/thử giá trị khác — cần secret key thật từ team quản lý
bookkeeping-proxy, người vận hành tự cập nhật `.env`."""

import os
import json
import time
import hashlib
import urllib.request
import urllib.error

BOOKKEEPING_URL = os.getenv(
    "BOOKKEEPING_HTTP_URL",
    "https://qc-pe-bookkeeping-proxy.zalopay.vn/bookkeeping/add-cash-bookkeeping/",
)
BOOKKEEPING_CLIENT_ID = os.getenv("BOOKKEEPING_CLIENT_ID", "2")
BOOKKEEPING_APP_ID = os.getenv("BOOKKEEPING_APP_ID", "454")
# Secret key ký request — người vận hành tự thêm vào .env, KHÔNG có default (không đoán mò
# secret thật).
BOOKKEEPING_HASH_KEY = os.getenv("BOOKKEEPING_HASH_KEY", "")
BOOKKEEPING_TIMEOUT_S = float(os.getenv("BOOKKEEPING_HTTP_TIMEOUT_S", "20"))


class BookkeepingError(Exception):
    pass


def _require_hash_key():
    if not BOOKKEEPING_HASH_KEY:
        raise BookkeepingError(
            "Chưa cấu hình BOOKKEEPING_HASH_KEY trong .env — cần secret key thật để ký request "
            "add-cash-bookkeeping (xin từ team quản lý bookkeeping-proxy)."
        )


def _compute_sig(app_trans_id: str, amount: str, zalopay_id: str, reqdate: str) -> str:
    sig_input = f"{app_trans_id}|{amount}|{zalopay_id}|{reqdate}|{BOOKKEEPING_HASH_KEY}"
    return hashlib.sha256(sig_input.encode("utf-8")).hexdigest()


def add_cash(user_id, amount, pmc_id="38", trans_type="1"):
    """Nạp tiền THẬT vào ví user test qua `add-cash-bookkeeping`. `amount` là số VND (str/int).
    Trả về JSON response thật từ bookkeeping-proxy nguyên vẹn (không tự diễn giải
    thành/bại — quy ước trường trả về của service này chưa xác nhận). Raise BookkeepingError
    nếu thiếu secret key, lỗi kết nối, hoặc HTTP trả lỗi."""
    _require_hash_key()
    now_ms = str(int(time.time() * 1000))
    data = {
        "transID": now_ms,
        "appID": BOOKKEEPING_APP_ID,
        "appTransID": f"ceagent_{now_ms}",
        "transReqDate": now_ms,
        "amount": str(amount),
        "pmcID": str(pmc_id),
        "transType": str(trans_type),
        "appUser": str(user_id),
        "embedData": json.dumps({"type": "api", "automation": True}),
    }
    reqdate = now_ms
    sig = _compute_sig(data["appTransID"], data["amount"], data["appUser"], reqdate)
    payload = {"data": data, "reqdate": reqdate, "clientid": BOOKKEEPING_CLIENT_ID, "sig": sig}
    body = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        BOOKKEEPING_URL, data=body, method="POST",
        headers={"Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=BOOKKEEPING_TIMEOUT_S) as resp:
            raw = resp.read()
            return json.loads(raw) if raw else {}
    except urllib.error.HTTPError as e:
        detail = e.read().decode("utf-8", errors="replace")
        raise BookkeepingError(f"HTTP {e.code}: {detail[:500]}") from None
    except urllib.error.URLError as e:
        raise BookkeepingError(f"Không kết nối được tới bookkeeping-proxy: {e.reason}") from None
