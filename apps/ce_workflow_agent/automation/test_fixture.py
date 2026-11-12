"""Dữ liệu test tự chuẩn bị cho regression sinh từ test design (Phong toả TC-FB, Thu hồi TC-MR) —
không dùng account dùng chung OUTAPP_TICKET_TEST_USER_ID.

User: mỗi user tạo mới qua gRPC RegisterByPhone (SĐT ngẫu nhiên), Set KYC, Set NFC (cùng các
bước đầu của "Quick full setup" ở /data-test, bỏ Link Bank vì phong toả không cần), rồi nạp tiền
qua bookkeeping. Case cần số dư chính xác hoặc sẽ tạo ticket dùng fresh_user(); case chỉ validate
form (không tạo ticket) dùng chung shared_user() — nếu case đó lỡ tạo được ticket (bug sản
phẩm), mark_dirty() để case sau nhận user mới, giữ đúng tiền điều kiện "không có ticket phong
toả đang hiệu lực".

File: sinh tự động vào FILES_DIR (pdf đúng kích thước, đủ 8 định dạng, file sai định dạng, png).
Riêng jpeg chép từ ảnh test có sẵn (OUTAPP_TICKET_TEST_IMAGE_PATH) vì không có thư viện ảnh."""

import io
import os
import random
import re
import struct
import time
import zipfile
import zlib
from pathlib import Path
from app_paths import APP_DIR

import openpyxl

from services import service_grpc_user_ekyc_nfc as nfcsvc
from services import service_grpc_user_life_cycle as ulcsvc
from services import service_http_bookkeeping as bkksvc

PIN = os.getenv("USER_QUERY_GRPC_AUTO_CREATE_PIN", "111111")
FILES_DIR = Path(os.getenv(
    "CE_REGRESSION_FILES_DIR",
    os.getenv("CE_REGRESSION_FREEZE_FILES_DIR",
              str(APP_DIR / ".data" / "regression_freeze_files")),
))
# expanduser(): .env ghi dạng "~/Downloads/..." (như browser_outapp.BANK_TEST_IMAGE_PATH) —
# thiếu bước này Path coi "~" là thư mục thật và báo thiếu ảnh (gặp khi chạy sống Task 9).
JPEG_SOURCE = Path(os.getenv(
    "OUTAPP_TICKET_TEST_IMAGE_PATH", str(Path.home() / "Downloads" / "bank_test.jpg"),
)).expanduser()
DOC_FORMATS = ["pdf", "doc", "docx", "jpeg", "xlsx", "png", "msg", "eml"]
# 2,9MB nhỏ hơn cả 3.000.000 và 3*1024*1024; 3,1MB (3,1 * 1024 * 1024, làm tròn lên) lớn hơn
# cả hai — đúng biên dù FE tính MB theo 1000 hay 1024.
PDF_SIZES = {"2.9MB": 2_900_000, "3.1MB": 3_250_586}


REGISTER_ATTEMPTS = 3
# Verify sống 2026-10-05 (Thu hồi tiền, Task 8 lần 2): nạp tiền ngay sau khi tạo user đôi khi trả
# returncode 0 "MapDirectoryException ... ZasId not found" — user mới chưa kịp có ZasId ở
# bookkeeping. Chỉ lỗi này được nạp lại sau CASH_RETRY_DELAY_S giây (lần lỗi không cộng tiền).
CASH_ATTEMPTS = 3
CASH_RETRY_DELAY_S = 3


class FixtureError(Exception):
    pass


def _digits(n):
    return "".join(random.choice("0123456789") for _ in range(n))


class UserFixture:
    def __init__(self, ulc=ulcsvc, nfc=nfcsvc, bkk=bkksvc):
        self._ulc, self._nfc, self._bkk = ulc, nfc, bkk
        self._shared = None
        self.created = []
        self.cash_responses = {}

    def _register(self):
        # SĐT ngẫu nhiên có thể trùng 1 user QC có sẵn → ALREADY_EXISTS (gặp khi chạy sống Task
        # 10 lần 2). Chỉ lỗi này được thử lại với SĐT mới; lỗi khác (mất mạng...) báo ngay.
        for attempt in range(1, REGISTER_ATTEMPTS + 1):
            phone = "84" + _digits(9)
            try:
                user_id = self._ulc.register_by_phone(phone, PIN)
            except Exception as e:
                if "ALREADY_EXISTS" not in str(e) or attempt == REGISTER_ATTEMPTS:
                    raise
                continue
            # RPC không lỗi nhưng không trả user_id (giá trị mặc định proto "" / 0) — báo ngay,
            # không để các bước sau chạy trên user rỗng.
            if not user_id or str(user_id) == "0":
                raise FixtureError(f"RegisterByPhone không trả user_id (SĐT {phone})")
            return phone, str(user_id)

    def _add_cash(self, user_id, amount):
        for attempt in range(1, CASH_ATTEMPTS + 1):
            resp = self._bkk.add_cash(user_id, amount)
            msg = str(resp.get("returnmessage")) if isinstance(resp, dict) else ""
            if "ZasId not found" not in msg or attempt == CASH_ATTEMPTS:
                return resp
            time.sleep(CASH_RETRY_DELAY_S)

    def fresh_user(self, amount=100_000):
        phone = None
        user_id = None
        step = "tạo user (RegisterByPhone)"
        try:
            phone, user_id = self._register()
            step = "set KYC"
            self._ulc.set_identity_profile(user_id, "0" + _digits(11))
            step = "set NFC"
            self._nfc.set_user_nfc(user_id)
            if amount:
                step = f"nạp {amount}đ"
                resp = self._add_cash(user_id, amount)
                # add_cash() chỉ raise khi lỗi HTTP/kết nối — HTTP 200 kèm returncode lỗi (vd -17
                # INVALID_CLIENT_SIGNATURE, gặp thật 2026-09-11) trả về im lặng, case sẽ chạy trên
                # user 0đ và FAIL ở kiểm tra trông như lỗi sản phẩm. Thành công = returncode 1.
                code = resp.get("returncode") if isinstance(resp, dict) else None
                if code != 1:
                    msg = resp.get("returnmessage") if isinstance(resp, dict) else resp
                    raise FixtureError(f"bookkeeping trả returncode={code}, returnmessage={msg}")
                self.cash_responses[user_id] = resp
        except Exception as e:
            # user_id có thể đã tạo thành công (lỗi ở bước KYC/NFC/nạp tiền sau đó) — kèm vào
            # message để truy vết user rác trên QC (review Final findings 2026-10-05).
            where = f" (user_id={user_id})" if user_id else ""
            raise FixtureError(f"Chuẩn bị dữ liệu thất bại ở bước {step}{where}: {e}") from e
        self.created.append({"user_id": user_id, "phone": phone, "amount": amount})
        return user_id

    def shared_user(self):
        if self._shared is None:
            self._shared = self.fresh_user()
        return self._shared

    def mark_dirty(self, user_id):
        if user_id == self._shared:
            self._shared = None

    def reset(self):
        self._shared = None


def _write(name, data):
    FILES_DIR.mkdir(parents=True, exist_ok=True)
    path = FILES_DIR / name
    path.write_bytes(data)
    return path


def _pdf(size=None):
    body = (b"%PDF-1.4\n1 0 obj<</Type/Catalog/Pages 2 0 R>>endobj\n"
            b"2 0 obj<</Type/Pages/Kids[]/Count 0>>endobj\ntrailer<</Root 1 0 R>>\n")
    end = b"%%EOF\n"
    if size:
        pad = size - len(body) - len(end)
        body += b"%" + b"0" * (pad - 2) + b"\n"
    return body + end


def _png(seed):
    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)
    raw = b"\x00" + bytes([seed % 256, (seed * 7) % 256, (seed * 13 + 1) % 256])
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))


def _zip(entries):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for name, text in entries.items():
            z.writestr(name, text)
    return buf.getvalue()


def _docx():
    return _zip({
        "[Content_Types].xml": (
            '<?xml version="1.0"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
            '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
            '<Default Extension="xml" ContentType="application/xml"/>'
            '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/></Types>'),
        "_rels/.rels": (
            '<?xml version="1.0"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/></Relationships>'),
        "word/document.xml": (
            '<?xml version="1.0"?><w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
            '<w:body><w:p><w:r><w:t>CE Agent regression</w:t></w:r></w:p></w:body></w:document>'),
    })


def _xlsx():
    wb = openpyxl.Workbook()
    wb.active["A1"] = "CE Agent regression"
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


_OLE = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\x00" * 504


def doc_files():
    if not JPEG_SOURCE.exists():
        raise FixtureError(f"Thiếu ảnh jpeg nguồn {JPEG_SOURCE} (OUTAPP_TICKET_TEST_IMAGE_PATH)")
    data = {
        "pdf": _pdf(), "doc": _OLE, "docx": _docx(), "jpeg": JPEG_SOURCE.read_bytes(),
        "xlsx": _xlsx(), "png": _png(0), "msg": _OLE + b"msg",
        "eml": (b"From: qc@example.com\r\nTo: cs@example.com\r\nSubject: CE Agent regression\r\n"
                b"\r\nChung tu test\r\n"),
    }
    return {ext: _write(f"chung_tu_test.{ext}", data[ext]) for ext in DOC_FORMATS}


def invalid_files():
    gif = (b"GIF89a\x01\x00\x01\x00\x80\x00\x00\x00\x00\x00\xff\xff\xff!\xf9\x04\x01\x00\x00\x00\x00"
           b",\x00\x00\x00\x00\x01\x00\x01\x00\x00\x02\x02D\x01\x00;")
    return [
        _write("sai_dinh_dang.exe", b"MZ" + b"\x00" * 126),
        _write("sai_dinh_dang.zip", _zip({"a.txt": "CE Agent regression"})),
        _write("sai_dinh_dang.gif", gif),
    ]


def sized_pdf(label):
    return _write(f"chung_tu_{label.replace('.', '_')}.pdf", _pdf(PDF_SIZES[label]))


def png_files(n):
    return [_write(f"anh_{i + 1}.png", _png(i + 1)) for i in range(n)]


# Tên khoá hợp lệ (đã chuẩn hoá bỏ "_", so khớp không phân biệt hoa/thường) — review Final
# findings 2026-10-05: bản cũ khớp BẤT KỲ khoá nào chứa "trans" (vd "transtype": 1 cũng bị đọc
# nhầm thành TransID).
_TRANS_ID_KEYS = {"transid", "zptransid"}
# TransID thật luôn dài (ví dụ 261005000000777, 15 chữ số) — chặn dưới 12 chữ số để không khớp
# nhầm 1 giá trị số nhỏ tình cờ nằm ở 1 khoá đúng tên.
_TRANS_ID_MIN_DIGITS = 12


def trans_id_of(resp):
    """TransID của giao dịch nạp tiền trong response bookkeeping (nếu có) — tìm đúng khoá transid
    / trans_id / zptransid / zp_trans_id (không phân biệt hoa/thường) ở mọi cấp, giá trị toàn chữ
    số và đủ dài (≥ 12 chữ số). Dùng cho case cần 1 TransID thật của chính user test (Thu hồi
    TC-MR-053). Không có → None (case báo lỗi chuẩn bị dữ liệu, không đoán)."""
    if isinstance(resp, dict):
        for key, value in resp.items():
            norm_key = re.sub(r"[^a-z0-9]", "", str(key).lower())
            if (norm_key in _TRANS_ID_KEYS and str(value).isdigit()
                    and len(str(value)) >= _TRANS_ID_MIN_DIGITS):
                return str(value)
        for value in resp.values():
            found = trans_id_of(value)
            if found:
                return found
    return None


def jpeg_attachment():
    """Ảnh chứng từ hợp lệ (< 1MB) cho các case tạo yêu cầu — chép ảnh test có sẵn
    (OUTAPP_TICKET_TEST_IMAGE_PATH) vào FILES_DIR với tên cố định bank_test.jpg."""
    if not JPEG_SOURCE.exists():
        raise FixtureError(f"Thiếu ảnh jpeg nguồn {JPEG_SOURCE} (OUTAPP_TICKET_TEST_IMAGE_PATH)")
    data = JPEG_SOURCE.read_bytes()
    if len(data) >= 1_000_000:
        raise FixtureError(f"Ảnh {JPEG_SOURCE} nặng {len(data)} bytes — cần dưới 1MB (QC chặn ~1MB)")
    return _write("bank_test.jpg", data)
