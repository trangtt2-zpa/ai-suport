"""Lớp service bọc outapp_ticket_api.py cho web app — trả về dữ liệu đã chuẩn hoá, không print/exit.

Đây là chế độ "gọi API trực tiếp" của TC-01 — không có cửa sổ, nhanh nhưng không nhìn thấy
gì. Chế độ còn lại (browser_outapp.py) mở cửa sổ Chromium thật. Cả 2 cùng tồn tại, người
vận hành chọn chế độ nào muốn chạy ở UI.

Chỉ wrap các thao tác đã tự động hoá được (tạo ticket, đọc detail, duyệt, check hash-link).
Bước submit chứng từ (upload ảnh) KHÔNG tự động hoá được ở mode này — không có browser tab
để thao tác upload; browser_outapp.py's submit_documents() làm việc này cho mode browser.
Không có bước OTP nào trong luồng Xác minh chính chủ (khác với giả định ban đầu) — xem
CLAUDE.md.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent / "packages" / "ce_clients"))
import outapp_ticket_api as oat  # noqa: E402  (load_env() chạy khi import)


class OutAppTicketError(Exception):
    pass


def create_ticket(user_id, request_type, notes=""):
    try:
        return oat.create_ticket(user_id, request_type, notes=notes)
    except oat.OutAppTicketError as e:
        raise OutAppTicketError(str(e)) from None


def get_detail(ticket_id):
    try:
        return oat.get_detail(ticket_id)
    except oat.OutAppTicketError as e:
        raise OutAppTicketError(str(e)) from None


def approve_ticket(ticket_id):
    try:
        return oat.approve_ticket(ticket_id)
    except oat.OutAppTicketError as e:
        raise OutAppTicketError(str(e)) from None


def check_link(hash_link):
    try:
        return oat.check_link(hash_link)
    except oat.OutAppTicketError as e:
        raise OutAppTicketError(str(e)) from None
