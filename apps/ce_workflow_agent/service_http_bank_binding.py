"""HTTP client cho luồng "Link Bank (CARD)" của Data Test — GHI THẬT, sinh 1 thẻ ngân hàng ảo
qua bank simulator QC rồi liên kết (bind) vào ví 1 user test qua đúng web-flow app ZaloPay dùng
(`bank-mapping-pci`), xác thực bằng OTP giả lập cố định của sandbox QC. Port từ luồng
`services/BankServices.py` của project `flexauto` (repo automation nội bộ khác) — xem
`docs/superpowers/specs/2026-08-27-link-bank-data-test-design.md` cho chi tiết đối chiếu.

CHỈ hỗ trợ bank type CARD (xác thực OTP, `linking_type=1`, `actiontype=1`) — banks
NAPAS/CyberSource cần xử lý redirect HTML nhiều bước, ngoài phạm vi module này (raise
BankBindingError nếu simulator trả actiontype khác 1).

2 host thật, verify THẬT 2026-08-28 (full flow pass thật qua route /data-test/link-bank, cả với
1 user mới tạo + Set KYC mặc định lẫn với user cũ đã có KYC tên khác):
  - Bank simulator: `https://qcsm-adm.zalopay.vn` — login lấy `bank_token` (Basic Auth cố định
    của sandbox QC, KHÔNG hardcode ở đây, điền `BANK_SIMULATOR_BASIC_AUTH` trong .env), rồi dùng
    token đó sinh thẻ ảo.
  - Bank binding web-flow: `https://socialdev.zalopay.vn` — POST link → poll link-status → GET
    verify-otp (giá trị OTP cố định "111111" của sandbox QC — xem `settings/CommonConstants.py`
    `QCSB_BANK_OTP` bên flexauto) → poll link-status tới khi thành công. Header `Cookie:
    zlp_token=<token>` là session của user (lấy qua `service_grpc_session.create_session()`,
    module này KHÔNG tự gọi — caller truyền `zlp_token` vào).

2 lỗi thật phát hiện lúc verify (đã sửa, xem code + test):
  - `POST .../api/rest/account/generate` trả về 1 LIST các account (độ dài = "quantity" gửi lên),
    KHÔNG phải 1 object phẳng có sẵn `accountNo` như giả định ban đầu từ template flexauto —
    `_gen_virtual_card()` phải lấy `resp[0]["accountNo"]`.
  - `GET .../link-status`'s `data.extra_info` LÀ THẲNG 1 chuỗi JSON khi có (vd
    `'{"actiontype":1,...}'`), không phải 1 object lồng thêm field `"match"` bên trong như giả
    định ban đầu (đối chiếu nhầm cách flexauto's `transform_pattern` — kiểu JSONPath extract —
    hoạt động, không phải shape response thật) — `_poll_actiontype()` parse thẳng `extra_info`.

KYC data trong payload bind dùng giá trị mock cố định (`dob="0"`, `gender=10`, thẻ hạn
`card_valid_from/to`/`cvv`) — copy nguyên văn từ template flexauto. LƯU Ý (verify thật, KHÁC giả
định ban đầu): bank simulator QC CÓ xác minh chéo `holder_name` (tham số `full_name`) với hồ sơ
KYC THẬT của `user_id` — link thất bại với `status.code=-312, suggest_action=HOLDER_NAME` nếu 2
tên không khớp. `DEFAULT_FULL_NAME` ("VO VAN A") khớp đúng identity mẫu mà
`service_grpc_user_life_cycle.set_identity_profile()` gán cho user mới — luồng tự nhiên "Tạo user
→ Set KYC → Link Bank" (đều dùng mặc định) hoạt động đúng; chỉ cần truyền `full_name` khác khi
link cho 1 user CŨ đã có KYC tên khác. `identity_type` (`id_type` trong payload) dùng giá trị giả
định `DEFAULT_IDENTITY_TYPE=1` — flexauto không hardcode giá trị này trong template (lấy từ
context KYC lúc chạy), chưa gặp lỗi liên quan `id_type` khi verify nhưng chưa thử với giá trị
khác 1, nếu bind thất bại vì lý do `id_type` thì đây là chỗ cần chỉnh."""

import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request

BANK_SIMULATOR_URL = os.getenv("BANK_SIMULATOR_HTTP_URL", "https://qcsm-adm.zalopay.vn")
# Basic-Auth header thật của sandbox QC (vd "Basic xxxxx==") — credential, KHÔNG có default,
# người vận hành tự điền (lấy từ team quản lý bank simulator QC).
BANK_SIMULATOR_BASIC_AUTH = os.getenv("BANK_SIMULATOR_BASIC_AUTH", "")
BANK_BINDING_URL = os.getenv("BANK_BINDING_HTTP_URL", "https://socialdev.zalopay.vn")
BANK_BINDING_TIMEOUT_S = float(os.getenv("BANK_BINDING_HTTP_TIMEOUT_S", "20"))

# bank display name -> {bank_code, bank_connector_code, length, prefix} — bank type CARD, port
# từ configs/bank_gen_config.csv (project flexauto), 19 dòng LINK_TYPE=CARD.
CARD_BANKS = {
    "VIETIN_CARD": {"bank_code": "VTB", "bank_connector_code": "ZPCTG", "length": "16", "prefix": "970415"},
    "EXIM_CARD": {"bank_code": "EIB", "bank_connector_code": "ZPEIB", "length": "16", "prefix": "970431"},
    "BANVIET_CARD": {"bank_code": "VCCB", "bank_connector_code": "ZPVCCB", "length": "16", "prefix": "970454"},
    "OCEAN_CARD": {"bank_code": "OJB", "bank_connector_code": "ZPOJB", "length": "19", "prefix": "970414"},
    "SCB_CARD": {"bank_code": "SCB", "bank_connector_code": "ZPSTB2", "length": "16", "prefix": "970403"},
    "MB_CARD": {"bank_code": "MB", "bank_connector_code": "ZPMB2", "length": "16", "prefix": "970422"},
    "AGB_CARD": {"bank_code": "VARB", "bank_connector_code": "ZPAGB", "length": "16", "prefix": "970405"},
    "VIB_CARD": {"bank_code": "VIB", "bank_connector_code": "ZPVIB", "length": "19", "prefix": "970441"},
    "TCB_CARD": {"bank_code": "TCB", "bank_connector_code": "ZPTCB", "length": "16", "prefix": "970407"},
    "PVCB_CARD": {"bank_code": "PVCB", "bank_connector_code": "ZPPVCB", "length": "16", "prefix": "970412"},
    "HDB_CARD": {"bank_code": "HDB", "bank_connector_code": "ZPHDB", "length": "16", "prefix": "970437"},
    "VCB_CARD": {"bank_code": "VCB", "bank_connector_code": "ZPPVCB", "length": "19", "prefix": "970436"},
    "VCB_CARD_10": {"bank_code": "VCB", "bank_connector_code": "ZPPVCB", "length": "10", "prefix": "9704"},
    "TPB_CARD": {"bank_code": "TPB", "bank_connector_code": "ZPPTPB", "length": "16", "prefix": "970423"},
    "SEA_CARD": {"bank_code": "SEAB", "bank_connector_code": "ZPSEAB", "length": "19", "prefix": "970440"},
    "SGB_CARD": {"bank_code": "SGB", "bank_connector_code": "ZPSGB", "length": "16", "prefix": "970400"},
    "SGCB_CARD": {"bank_code": "SGCB", "bank_connector_code": "ZPSGCB", "length": "16", "prefix": "970429"},
    "VIB_MASTER_INTERNATIONAL_CARD_1": {"bank_code": "VIB", "bank_connector_code": "ZPVIB", "length": "16", "prefix": "531828"},
    "TCB_VISA_INTERNATIONAL_CARD": {"bank_code": "CC", "bank_connector_code": "ZPTCBC", "length": "16", "prefix": "422149"},
}

DEFAULT_FULL_NAME = "VO VAN A"
DEFAULT_IDENTITY_TYPE = 1  # giả định — xem docstring module
CARD_LINKING_TYPE = 1
MOCK_OTP = "111111"
MAX_POLL_TRIES = 10
POLL_INTERVAL_S = 1


class BankBindingError(Exception):
    pass


def _require_config():
    if not BANK_SIMULATOR_BASIC_AUTH:
        raise BankBindingError(
            "Chưa cấu hình BANK_SIMULATOR_BASIC_AUTH trong .env — cần Basic-Auth header thật của "
            "bank simulator QC (xin từ team quản lý bank simulator)."
        )


def _request(method: str, url: str, headers: dict, payload: dict | None = None) -> dict:
    # GET requests must send params in the query string, không phải request body — server (bank
    # simulator / bank-mapping web-flow) đọc GET params từ query string. Chỉ POST mới JSON-encode
    # payload vào body.
    if method == "GET":
        if payload:
            sep = "&" if "?" in url else "?"
            url = f"{url}{sep}{urllib.parse.urlencode(payload)}"
        body = None
    else:
        body = json.dumps(payload).encode("utf-8") if payload is not None else None
    req = urllib.request.Request(url, data=body, method=method, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=BANK_BINDING_TIMEOUT_S) as resp:
            raw = resp.read()
    except urllib.error.HTTPError as e:
        detail = e.read().decode("utf-8", errors="replace")
        raise BankBindingError(f"HTTP {e.code} {method} {url}: {detail[:500]}") from None
    except urllib.error.URLError as e:
        raise BankBindingError(f"Không kết nối được {url}: {e.reason}") from None
    if not raw:
        return {}
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        detail = raw.decode("utf-8", errors="replace")
        raise BankBindingError(f"Response không phải JSON hợp lệ từ {url}: {detail[:500]}") from None


def _gen_bank_token() -> str:
    resp = _request(
        "POST", f"{BANK_SIMULATOR_URL}/api/login",
        {"Content-Type": "application/json", "Authorization": BANK_SIMULATOR_BASIC_AUTH},
        {},
    )
    token = (resp.get("data") or {}).get("token")
    if not token:
        raise BankBindingError(f"bank_token: không lấy được token, response={resp}")
    return token


def _gen_virtual_card(bank_token: str, bank_name: str) -> str:
    bank = CARD_BANKS[bank_name]
    payload = {
        "type": "CARD", "length": bank["length"], "bcc": bank["bank_connector_code"],
        "prefix": bank["prefix"], "quantity": 1,
        "createdBy": "ai-suport", "modifiedBy": "ai-suport",
    }
    resp = _request(
        "POST", f"{BANK_SIMULATOR_URL}/api/rest/account/generate",
        {"Content-Type": "application/json", "Authorization": f"Bearer {bank_token}"},
        payload,
    )
    # Verify thật 2026-08-28: response là 1 LIST các account vừa sinh (độ dài == "quantity" gửi
    # lên, ở đây luôn là 1), KHÔNG phải 1 object phẳng có sẵn "accountNo" như giả định ban đầu.
    account_no = (resp[0].get("accountNo") if isinstance(resp, list) and resp else None)
    if not account_no:
        raise BankBindingError(f"gen_banks: không lấy được accountNo, response={resp}")
    return account_no


def _bind_card(zlp_token, bank_name, account_no, full_name, phone_number, identity_number) -> str:
    bank = CARD_BANKS[bank_name]
    payload = {
        "bank_code": bank["bank_code"],
        "link_info": {
            "binding_number": account_no, "card_valid_from": "0124", "card_valid_to": "0127",
            "cvv": "123", "holder_name": full_name, "phone": phone_number,
        },
        "kyc": {
            "dob": "0", "full_name": full_name, "zalo_phone": phone_number,
            "id_type": DEFAULT_IDENTITY_TYPE, "id_value": identity_number, "gender": 10,
        },
        "os": "ios", "platform": "zpi", "app_version": "9.9.9", "linking_type": CARD_LINKING_TYPE,
    }
    resp = _request(
        "POST", f"{BANK_BINDING_URL}/v2/bank-mapping-pci/web/link",
        {"Content-Type": "application/json", "Cookie": f"zlp_token={zlp_token}"},
        payload,
    )
    zp_trans_id = (resp.get("data") or {}).get("zp_trans_id")
    if not zp_trans_id:
        raise BankBindingError(f"binding_bank: không lấy được zp_trans_id, response={resp}")
    return zp_trans_id


def _link_status_payload(bank_name, zp_trans_id):
    bank = CARD_BANKS[bank_name]
    return {
        "bank_code": bank["bank_code"], "zp_trans_id": zp_trans_id, "os": "ios",
        "link_step": 1, "platform": "zpi", "app_version": "9.9.9",
        "linking_type": CARD_LINKING_TYPE,
    }


def _raise_if_bank_error(resp):
    """Raise ngay nếu `status.code` ÂM — verify thật 2026-08-28: đây là dấu hiệu lỗi TERMINAL
    phía bank (vd `-275 "Lỗi xử lý giao dịch tại Ngân hàng. Vui lòng thực hiện lại sau."`), không
    tự hết dù poll tiếp bao nhiêu lần — khác `status.code` DƯƠNG (`5`/`27` = đang xử lý, `1` =
    thành công) là trạng thái tạm thời/bình thường, không raise ở đây. Không có check này thì
    `_poll_actiontype()`/`_poll_success()` sẽ poll đủ MAX_POLL_TRIES vô ích rồi báo lỗi timeout
    chung chung, che mất lý do thật (và tốn ~10s không cần thiết)."""
    status = (resp.get("data") or {}).get("status") or {}
    code = status.get("code")
    if isinstance(code, int) and code < 0:
        raise BankBindingError(
            f"link-status: bank trả lỗi (status.code={code}): "
            f"{status.get('message') or status.get('title') or '(không có message)'}"
        )


def _poll_actiontype(zlp_token, bank_name, zp_trans_id) -> int:
    headers = {"Content-Type": "application/json", "Cookie": f"zlp_token={zlp_token}"}
    payload = _link_status_payload(bank_name, zp_trans_id)
    for _ in range(MAX_POLL_TRIES):
        resp = _request("GET", f"{BANK_BINDING_URL}/v2/bank-mapping-pci/web/link-status", headers, payload)
        _raise_if_bank_error(resp)
        # Verify thật 2026-08-28: "data.extra_info" LÀ thẳng 1 chuỗi JSON khi có (vd
        # '{"actiontype":1,...}'), hoặc "" khi chưa sẵn sàng — KHÔNG phải 1 object lồng thêm 1
        # field "match" bên trong như giả định ban đầu (đối chiếu nhầm từ transform_pattern kiểu
        # JSONPath của flexauto).
        extra_info_str = (resp.get("data") or {}).get("extra_info")
        if extra_info_str:
            try:
                extra_info = json.loads(extra_info_str)
            except json.JSONDecodeError as e:
                raise BankBindingError(
                    f"link-status: 'extra_info' không phải JSON hợp lệ: {extra_info_str}"
                ) from e
            return extra_info.get("actiontype")
        time.sleep(POLL_INTERVAL_S)
    raise BankBindingError(f"link-status: không lấy được extra_info sau {MAX_POLL_TRIES} lần thử.")


def _verify_otp(zlp_token, bank_name, zp_trans_id):
    bank = CARD_BANKS[bank_name]
    payload = {
        "bank_code": bank["bank_code"], "zp_trans_id": zp_trans_id, "os": "ios", "link_step": 1,
        "platform": "zpi", "app_version": "9.9.9", "authen_type": "otp",
        "authen_value": MOCK_OTP, "linking_type": CARD_LINKING_TYPE,
    }
    headers = {"Content-Type": "application/json", "Cookie": f"zlp_token={zlp_token}"}
    _request("GET", f"{BANK_BINDING_URL}/v2.1/bank-mapping/banks/verify-otp", headers, payload)


def _poll_success(zlp_token, bank_name, zp_trans_id):
    headers = {"Content-Type": "application/json", "Cookie": f"zlp_token={zlp_token}"}
    payload = _link_status_payload(bank_name, zp_trans_id)
    status_code = None
    for _ in range(MAX_POLL_TRIES):
        resp = _request("GET", f"{BANK_BINDING_URL}/v2/bank-mapping-pci/web/link-status", headers, payload)
        _raise_if_bank_error(resp)
        status_code = ((resp.get("data") or {}).get("status") or {}).get("code")
        if status_code == 1:
            return
        time.sleep(POLL_INTERVAL_S)
    raise BankBindingError(
        f"link-status: link chưa success sau {MAX_POLL_TRIES} lần thử (status_code cuối={status_code})."
    )


def link_card_bank(
    zlp_token: str, phone_number: str, identity_number: str, bank_name: str,
    full_name: str = DEFAULT_FULL_NAME,
) -> dict:
    """Link 1 thẻ CARD ảo vào user test (đã có `zlp_token` từ service_grpc_session.create_session).
    Chỉ hỗ trợ bank trong CARD_BANKS, xác thực OTP giả lập cố định. Raise BankBindingError ở bất
    kỳ bước nào thất bại (thiếu config, bank không hỗ trợ, HTTP lỗi, actiontype không phải OTP,
    poll timeout) — không giả kết quả."""
    if bank_name not in CARD_BANKS:
        raise BankBindingError(
            f"Bank '{bank_name}' không nằm trong danh sách CARD hỗ trợ ({', '.join(CARD_BANKS)})."
        )
    _require_config()
    bank_token = _gen_bank_token()
    account_no = _gen_virtual_card(bank_token, bank_name)
    zp_trans_id = _bind_card(zlp_token, bank_name, account_no, full_name, phone_number, identity_number)
    actiontype = _poll_actiontype(zlp_token, bank_name, zp_trans_id)
    if actiontype != 1:
        raise BankBindingError(
            f"Bank '{bank_name}' yêu cầu actiontype={actiontype} (không phải OTP=1) — ngoài phạm "
            f"vi hỗ trợ hiện tại (chỉ CARD + OTP)."
        )
    _verify_otp(zlp_token, bank_name, zp_trans_id)
    _poll_success(zlp_token, bank_name, zp_trans_id)
    return {
        "account_no": account_no,
        "bank_code": CARD_BANKS[bank_name]["bank_code"],
        "bank_name": bank_name,
    }
