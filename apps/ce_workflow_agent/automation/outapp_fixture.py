"""User test MỚI cho Quản lý chứng từ (Out-App Ticket) — thay account dùng chung
OUTAPP_TICKET_TEST_USER_ID, để mỗi lần chạy ① Tạo ticket có 1 user sạch với đúng điều kiện đầu
của TỪNG case (OUTAPP_TC_CONFIG[tc]["user_profile"], thiếu khoá nào lấy mặc định ở resolve_profile()):

- `ekyc` (mặc định True): Đăng ký qua gRPC RegisterByPhone (SĐT ngẫu nhiên) rồi Set KYC (số giấy tờ
  12 số ngẫu nhiên) + Set NFC → KYC 3 có eKYC. False: chỉ đăng ký, chưa eKYC.
- `bank_count` (mặc định 4): số thẻ ngân hàng ảo link vào, lấy theo thứ tự `OUTAPP_FRESH_USER_BANKS`
  (mặc định VIETIN, MB, TCB, SCB). Bank nào link lỗi (verify sống 2026-10-12: VCB_CARD không lấy được
  extra_info sau 10 lần thử) bị bỏ qua và thử bank kế tiếp trong các CARD_BANKS còn lại. 4 > 3 khớp user dùng chung cũ có 6 bank (form hiện đủ khung ảnh
  bank, xem browser_outapp.py); 0 = không link bank. Link bank cần user đã eKYC.
- `amount` (mặc định `OUTAPP_FRESH_USER_AMOUNT` hoặc 300.000): số dư nạp vào Ví. Trên 200.000 thì
  không thuộc diện số dư thấp; 0 = không nạp.

Không đụng account dùng chung. Mọi bước dở dang báo rõ user_id đã tạo để dọn/tiếp tục tay."""

import json
import os
import threading
from pathlib import Path
from app_paths import APP_DIR

from services import service_grpc_session as sessvc
from services import service_http_bank_binding as bankbindsvc
from automation import test_fixture as tfx

DEFAULT_BANKS = ("VIETIN_CARD", "MB_CARD", "TCB_CARD", "SCB_CARD")
DEFAULT_AMOUNT = 300_000
POOL_FILE = APP_DIR / ".data" / "outapp_user_pool.json"
_POOL_LOCK = threading.Lock()


def enabled():
    """Bật mặc định; OUTAPP_FRESH_USER=0 quay về dùng OUTAPP_TICKET_TEST_USER_ID dùng chung."""
    return os.getenv("OUTAPP_FRESH_USER", "1").strip().lower() not in ("0", "false", "no", "off")


def _banks():
    raw = os.getenv("OUTAPP_FRESH_USER_BANKS", "").strip()
    return tuple(b.strip() for b in raw.split(",") if b.strip()) or DEFAULT_BANKS


def _candidate_banks():
    """Bank ưu tiên (OUTAPP_FRESH_USER_BANKS) rồi tới các CARD_BANKS còn lại làm dự phòng."""
    preferred = _banks()
    return preferred + tuple(b for b in bankbindsvc.CARD_BANKS if b not in preferred)


def _amount():
    raw = os.getenv("OUTAPP_FRESH_USER_AMOUNT", "").strip()
    return int(raw) if raw.isdigit() else DEFAULT_AMOUNT


def resolve_profile(profile=None):
    """Gộp profile của case với mặc định, kiểm tra tổ hợp hợp lệ."""
    merged = {"ekyc": True, "bank_count": len(_banks()), "amount": _amount(), **(profile or {})}
    # "birth_year": năm sinh eKYC (mặc định 2003 của Data Test; Thanh lý số dư cần user dưới 16 tuổi).
    # "full_name": họ tên eKYC của user (mặc định "VO VAN A" của Data Test) — đặt khi case cần tên
    # khớp tên chủ tài khoản ngân hàng nhận tiền (vd Thanh lý về ngân hàng).
    if merged["bank_count"] and not merged["ekyc"]:
        raise tfx.FixtureError("Profile user không hợp lệ: link bank cần user đã eKYC (ekyc=True).")
    if merged["bank_count"] > len(_candidate_banks()):
        raise tfx.FixtureError(
            f"Profile cần {merged['bank_count']} bank nhưng chỉ có {len(_candidate_banks())} bank CARD hỗ trợ.")
    return merged


def create_user(profile=None, fixture=None, session=sessvc, binder=bankbindsvc):
    """Tạo user theo `profile` (xem docstring module), trả {"user_id", "phone", "banks", "amount",
    "ekyc", "description"}. Blocking (gRPC/HTTP đồng bộ, link mỗi bank vài giây) — gọi qua
    asyncio.to_thread. Raise tfx.FixtureError kèm bước lỗi và user_id đã tạo (nếu có)."""
    prof = resolve_profile(profile)
    fx = fixture or tfx.UserFixture()
    want, amount = prof["bank_count"], prof["amount"]
    user_id = phone = None
    step = "tạo user (RegisterByPhone)"
    try:
        phone, user_id = fx._register()
        identity = "0" + tfx._digits(11)
        if prof["ekyc"]:
            step = "set KYC"
            extra = {k: prof[k] for k in ("full_name", "birth_year") if prof.get(k)}
            fx._ulc.set_identity_profile(user_id, identity, **extra)
            step = "set NFC"
            fx._nfc.set_user_nfc(user_id)
        linked = []
        failed = []
        if want:
            step = "tạo session"
            zlp_token = session.create_session(user_id)
            for bank in _candidate_banks():
                if len(linked) == want:
                    break
                step = f"link bank {bank}"
                try:
                    if prof.get("full_name"):
                        card = binder.link_card_bank(zlp_token, phone, identity, bank, full_name=prof["full_name"])
                    else:
                        card = binder.link_card_bank(zlp_token, phone, identity, bank)
                    linked.append(card["bank_name"])
                except Exception as e:
                    failed.append(f"{bank}: {e}")
            if len(linked) < want:
                raise tfx.FixtureError(
                    f"chỉ link được {len(linked)}/{want} bank; lỗi: " + " | ".join(failed))
        if amount:
            step = f"nạp {amount}đ"
            resp = fx._add_cash(user_id, amount)
            code = resp.get("returncode") if isinstance(resp, dict) else None
            if code != 1:
                msg = resp.get("returnmessage") if isinstance(resp, dict) else resp
                raise tfx.FixtureError(f"bookkeeping trả returncode={code}, returnmessage={msg}")
    except Exception as e:
        where = f" (user_id={user_id})" if user_id else ""
        raise tfx.FixtureError(f"Tạo user mới cho Quản lý chứng từ thất bại ở bước {step}{where}: {e}") from e
    return {
        "user_id": user_id, "phone": phone, "banks": linked, "amount": amount, "ekyc": prof["ekyc"],
        "description": f"user mới {user_id} (SĐT {phone}): {'KYC 3 + NFC' if prof['ekyc'] else 'chưa eKYC'}, "
                       f"{len(linked)} bank" + (f" ({', '.join(linked)})" if linked else "")
                       + f", số dư {amount:,}đ" + (f" (bỏ qua bank lỗi: {', '.join(f.split(':')[0] for f in failed)})" if failed else ""),
    }


def _pool_key(prof):
    key = {"ekyc": prof["ekyc"], "bank_count": prof["bank_count"], "amount": prof["amount"]}
    for extra in ("full_name", "birth_year"):  # chỉ thêm khi có, để khoá của các hồ sơ cũ không đổi
        if prof.get(extra):
            key[extra] = prof[extra]
    return json.dumps(key, sort_keys=True)


def _read_pool(path):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def get_or_create_user(profile=None, pool_file=None, topup=0, **kwargs):
    """Như create_user() nhưng TẠO 1 LẦN rồi TÁI DÙNG theo hồ sơ điều kiện (ekyc, số bank, số dư):
    lần đầu tạo và ghi vào `.data/outapp_user_pool.json`, các lần sau (kể cả sau khi restart server)
    trả lại đúng user đó với "reused": True. Dùng cho luồng Xác minh chính chủ — ticket duyệt xong
    không làm user bẩn đi, nên không cần user mới mỗi lần. Không áp dụng cho case đổi trạng thái
    user (vd Mở khoá). Muốn tạo lại (user hỏng/bị đóng) thì xoá khoá tương ứng trong file.

    `topup` (đồng): chỉ khi TÁI DÙNG user có sẵn thì nạp thêm số tiền này vào Ví (case làm hao số dư
    mỗi lần chạy, vd Thanh lý số dư); lần tạo đầu đã nạp `amount` của hồ sơ nên không nạp thêm."""
    path = Path(pool_file or POOL_FILE)
    prof = resolve_profile(profile)
    key = _pool_key(prof)
    with _POOL_LOCK:
        entry = _read_pool(path).get(key)
        if entry:
            note = ""
            if topup:
                fx = kwargs.get("fixture") or tfx.UserFixture()
                try:
                    resp = fx._add_cash(entry["user_id"], topup)
                except Exception as e:
                    raise tfx.FixtureError(f"Nạp thêm {topup}đ cho user {entry['user_id']} thất bại: {e}") from e
                code = resp.get("returncode") if isinstance(resp, dict) else None
                if code != 1:
                    msg = resp.get("returnmessage") if isinstance(resp, dict) else resp
                    raise tfx.FixtureError(
                        f"Nạp thêm {topup}đ cho user {entry['user_id']}: bookkeeping trả returncode={code}, "
                        f"returnmessage={msg}")
                note = f" (đã nạp thêm {topup:,}đ vào Ví)"
            return {**entry, "reused": True, "topup": topup,
                    "description": "tái dùng " + entry["description"] + note}
        info = create_user(profile, **kwargs)
        pool = _read_pool(path)
        pool[key] = {k: info[k] for k in ("user_id", "phone", "banks", "amount", "ekyc", "description")}
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(pool, ensure_ascii=False, indent=1), encoding="utf-8")
        os.replace(tmp, path)
        return {**info, "reused": False}


def peek_user(profile=None, pool_file=None):
    """User đã có sẵn trong pool cho hồ sơ này (None nếu chưa tạo) — chỉ đọc, không tạo."""
    try:
        return _read_pool(Path(pool_file or POOL_FILE)).get(_pool_key(resolve_profile(profile)))
    except Exception:
        return None
