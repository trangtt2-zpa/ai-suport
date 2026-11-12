"""Test Data Factory for feature-scoped, reviewable test-data specifications.

The first provider is intentionally spec-only: it prepares and versions a data
pack but does not claim that a QC account, transaction, or ticket was created.
Real write adapters can be added per feature once an approved API is available.
"""

from __future__ import annotations

import json
import os
import re
import secrets
import sqlite3
from datetime import datetime, timedelta
from pathlib import Path
from app_paths import APP_DIR
from typing import Any


DB_PATH = Path(os.getenv(
    "TEST_DATA_FACTORY_DB_PATH",
    str(APP_DIR / ".data" / "test_data_factory.sqlite3"),
))
ALLOWED_ENVIRONMENTS = {"qc", "staging", "local"}
MAX_VALUE_CHARS = 500


class TestDataFactoryError(Exception):
    pass


FEATURE_FIELDS: dict[str, list[dict[str, Any]]] = {
    "outapp-ticket": [
        {"key": "user_id", "label": "Zalopay User ID", "type": "text", "recommended": True,
         "placeholder": "User test cần xử lý"},
        {"key": "phone_number", "label": "Số điện thoại test", "type": "text",
         "placeholder": "Chỉ dùng số test được cấp"},
        {"key": "wallet_balance", "label": "Số dư mong muốn", "type": "number",
         "placeholder": "Ví dụ: 250000"},
        {"key": "account_state", "label": "Trạng thái tài khoản", "type": "text",
         "placeholder": "ACTIVE, LOCKED, UNDER_16..."},
    ],
    "freeze-balance": [
        {"key": "user_id", "label": "Zalopay User ID", "type": "text", "recommended": True,
         "placeholder": "User test cần phong tỏa"},
        {"key": "amount", "label": "Số tiền phong tỏa", "type": "number", "recommended": True,
         "placeholder": "Ví dụ: 10000"},
        {"key": "current_balance", "label": "Số dư hiện tại", "type": "number",
         "placeholder": "Dùng để chọn phong tỏa dương/âm"},
        {"key": "existing_ticket_id", "label": "Ticket phong tỏa hiện có", "type": "text",
         "placeholder": "Nếu scenario cần data có sẵn"},
    ],
    "money-recovery": [
        {"key": "user_id", "label": "Zalopay User ID", "type": "text", "recommended": True,
         "placeholder": "User nhận tiền cần thu hồi"},
        {"key": "transaction_id", "label": "Transaction ID", "type": "text",
         "placeholder": "Giao dịch nguồn"},
        {"key": "recall_amount", "label": "Số tiền cần thu hồi", "type": "number", "recommended": True,
         "placeholder": "Ví dụ: 50000"},
        {"key": "freeze_ticket_id", "label": "Freeze ticket liên quan", "type": "text",
         "placeholder": "Cho luồng thiếu tiền/mở phong tỏa"},
    ],
    # Viết lại 2026-08-13 cùng lúc với TEST_DATA_GUIDE["user-query"] trong app.py — schema cũ
    # (3 field lookup_type/lookup_value/expected_profile_state) chỉ phù hợp TC-01..06 (đọc
    # thuần), không có field nào cho các TC ghi (TC-07..09, 12..19) đã chiếm phần lớn regression
    # suite hiện tại.
    # Cắt bớt 2026-08-23: "action_type" từng có thêm "Reset Mật khẩu thanh toán"/"Reset Profile
    # Level"/"Reset KYC" (TC-17/18/19) — nhưng từ 2026-08-23, 3 TC đó tự tạo UserID + SĐT MỚI
    # HOÀN TOÀN qua gRPC ở MỌI lần Run (không đọc field nào ở đây, không còn dùng chung UserID
    # qua session nữa), nên mô tả tay ở form này bị automation lờ đi hoàn toàn — giữ lại sẽ đánh
    # lừa người vận hành tưởng cần điền. Xem TEST_DATA_GUIDE["user-query"] TC-17/18/19 cho hành
    # vi thật hiện tại.
    "user-query": [
        {"key": "user_id", "label": "Zalopay User ID", "type": "text", "recommended": True,
         "placeholder": "UserID 15 chữ số của user test"},
        {"key": "lookup_type", "label": "Loại tra cứu (TC-01..06)", "type": "select",
         "options": ["ZALOPAY_ID", "Số điện thoại", "Số điện thoại Zalo", "ZALO_ID", "Số giấy tờ"]},
        {"key": "action_type", "label": "Loại hành động ghi (TC-07..09)", "type": "select",
         "options": ["Khóa tài khoản", "Mở khóa tài khoản", "Đánh dấu gian lận",
                     "Bỏ đánh dấu gian lận", "Khóa MMF", "Mở khóa MMF"]},
        {"key": "reason_description", "label": "Lý do / Mô tả", "type": "text",
         "placeholder": "Lý do khoá cụ thể (Khóa tài khoản), hoặc Mô tả tự do cho loại khác"},
        {"key": "bulk_file_path", "label": "File Excel hàng loạt (TC-12/13)", "type": "text",
         "placeholder": "Đường dẫn file .xlsx trên máy vận hành"},
        {"key": "expected_profile_state", "label": "Trạng thái profile kỳ vọng", "type": "text",
         "placeholder": "KYC level, lock/PIN/fraud/MMF state kỳ vọng sau khi test"},
    ],
    "tpe-transaction": [
        {"key": "lookup_type", "label": "Loại tra cứu", "type": "select", "recommended": True,
         "options": ["TransID", "UserID"]},
        {"key": "transaction_id", "label": "Transaction ID", "type": "text", "recommended": True,
         "placeholder": "TransID hợp lệ trên môi trường test"},
        {"key": "user_id", "label": "Zalopay User ID", "type": "text",
         "placeholder": "Dùng khi tra theo UserID"},
        {"key": "expected_channel", "label": "Kênh giao dịch kỳ vọng", "type": "text",
         "placeholder": "Multi-Bill, Bank Connector..."},
    ],
    "submit-ticket": [
        {"key": "user_id", "label": "Zalopay User ID", "type": "text", "recommended": True,
         "placeholder": "User tạo ticket"},
        {"key": "ticket_category", "label": "Danh mục ticket", "type": "text", "recommended": True,
         "placeholder": "Category/subcategory cần test"},
        {"key": "initial_status", "label": "Trạng thái khởi tạo", "type": "select",
         "options": ["NEW", "START_PROCESSING", "PENDING", "RESOLVED", "DONE", "REOPEN"]},
        {"key": "freshdesk_contact_id", "label": "Freshdesk contact ID", "type": "text",
         "placeholder": "Nếu scenario cần kiểm tra đồng bộ"},
    ],
    "chatbot": [
        {"key": "user_id", "label": "Zalopay User ID", "type": "text",
         "placeholder": "User/segment dùng để test"},
        {"key": "conversation_key", "label": "Conversation key", "type": "text", "recommended": True,
         "placeholder": "Key trigger của chatbot"},
        {"key": "response_type", "label": "Response type", "type": "select", "recommended": True,
         "options": ["MESSAGE", "SUGGESTION", "ANSWER_LINK", "AI_TORO"]},
        {"key": "user_segment", "label": "User segment", "type": "text",
         "placeholder": "CRM label/cohort nếu có"},
    ],
    "livechat": [
        {"key": "user_id", "label": "Zalopay User ID", "type": "text",
         "placeholder": "User bắt đầu live chat"},
        {"key": "queue_name", "label": "Queue", "type": "text", "recommended": True,
         "placeholder": "Queue/skill cần định tuyến"},
        {"key": "agent_state", "label": "Trạng thái agent", "type": "select", "recommended": True,
         "options": ["AVAILABLE", "BUSY", "OFFLINE"]},
        {"key": "conversation_state", "label": "Trạng thái hội thoại", "type": "select",
         "options": ["BOT", "WAITING_AGENT", "ASSIGNED", "RESOLVED"]},
    ],
}


def _connection() -> sqlite3.Connection:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(str(DB_PATH), timeout=10)
    connection.row_factory = sqlite3.Row
    connection.execute("""
        CREATE TABLE IF NOT EXISTS test_data_packs (
            pack_id TEXT PRIMARY KEY,
            feature_slug TEXT NOT NULL,
            scenario_id TEXT NOT NULL,
            status TEXT NOT NULL,
            environment TEXT NOT NULL,
            expires_at TEXT NOT NULL,
            created_at TEXT NOT NULL,
            created_by TEXT NOT NULL,
            payload_json TEXT NOT NULL
        )
    """)
    connection.execute("""
        CREATE INDEX IF NOT EXISTS idx_test_data_feature_created
        ON test_data_packs(feature_slug, created_at DESC)
    """)
    return connection


def schema_for(feature_slug: str, guide: list[dict[str, Any]]) -> dict[str, Any]:
    fields = FEATURE_FIELDS.get(feature_slug)
    if not fields:
        raise TestDataFactoryError("Feature chưa có Test Data Factory schema.")
    scenarios = [{
        "id": str(item.get("tc_id") or "").strip(),
        "name": str(item.get("request_type") or "").strip(),
        "documented": bool(item.get("documented")),
        "condition": str(item.get("condition") or "").strip(),
        "preparation": str(item.get("prep") or "").strip(),
        "qe_contact": item.get("qe_contact"),
    } for item in guide if item.get("tc_id") and item.get("request_type")]
    return {
        "feature_slug": feature_slug,
        "provider": "SPEC_ONLY",
        "provider_label": "Tạo đặc tả — chưa gọi API tạo data thật",
        "fields": fields,
        "scenarios": scenarios,
        "environments": ["qc", "staging", "local"],
    }


def _clean_params(schema: dict[str, Any], raw_params: dict[str, Any]) -> dict[str, str]:
    allowed = {item["key"]: item for item in schema["fields"]}
    result: dict[str, str] = {}
    for key, field in allowed.items():
        value = str(raw_params.get(key) or "").strip()
        if len(value) > MAX_VALUE_CHARS:
            raise TestDataFactoryError(f"{field['label']} vượt quá {MAX_VALUE_CHARS} ký tự.")
        if field["type"] == "number" and value and not re.fullmatch(r"\d+", value):
            raise TestDataFactoryError(f"{field['label']} phải là số nguyên không âm.")
        if field["type"] == "select" and value and value not in field.get("options", []):
            raise TestDataFactoryError(f"{field['label']} không thuộc lựa chọn cho phép.")
        if value:
            result[key] = value
    return result


def create_pack(
    feature_slug: str,
    guide: list[dict[str, Any]],
    scenario_id: str,
    environment: str,
    ttl_hours: int,
    raw_params: dict[str, Any],
    created_by: str,
) -> dict[str, Any]:
    schema = schema_for(feature_slug, guide)
    environment = environment.strip().lower()
    if environment not in ALLOWED_ENVIRONMENTS:
        raise TestDataFactoryError("Chỉ cho phép môi trường QC, staging hoặc local; không dùng production.")
    try:
        ttl_hours = int(ttl_hours)
    except (TypeError, ValueError):
        raise TestDataFactoryError("TTL không hợp lệ.") from None
    if not 1 <= ttl_hours <= 168:
        raise TestDataFactoryError("TTL phải từ 1 đến 168 giờ.")
    scenario = next(
        (item for item in schema["scenarios"] if item["id"] == scenario_id),
        None,
    )
    if not scenario:
        raise TestDataFactoryError("Scenario Data Test không hợp lệ cho feature này.")
    params = _clean_params(schema, raw_params)
    recommended = [
        field for field in schema["fields"]
        if field.get("recommended") and not params.get(field["key"])
    ]
    gaps = [f"Chưa nhập {field['label']}." for field in recommended]
    if not scenario["documented"]:
        gaps.append("Scenario chưa có điều kiện test data được tài liệu hóa đầy đủ.")
    status = "SPEC_READY" if not gaps else "DRAFT"
    now = datetime.now().astimezone()
    pack_id = f"TDF-{now:%Y%m%d}-{secrets.token_hex(4).upper()}"
    pack = {
        "pack_id": pack_id,
        "feature_slug": feature_slug,
        "scenario": scenario,
        "status": status,
        "environment": environment,
        "provider": schema["provider"],
        "data_created": False,
        "parameters": params,
        "gaps": gaps,
        "preparation_steps": [
            scenario["preparation"] or "QE bổ sung cách chuẩn bị đã được owner xác nhận.",
            "Thực hiện chuẩn bị bằng admin tool/API đã được phê duyệt trên đúng môi trường test.",
            "Không dùng dữ liệu khách hàng thật hoặc thông tin bí mật trong pack.",
        ],
        "verification_checklist": [
            "Xác nhận identifier tồn tại trên đúng môi trường và không thuộc production.",
            f"Đối chiếu điều kiện scenario: {scenario['condition']}",
            "Kiểm tra trạng thái/side effect bằng nguồn độc lập trước khi chạy testcase.",
            "Ghi lại dữ liệu cần cleanup và không tái sử dụng sau thời điểm hết hạn.",
        ],
        "created_at": now.isoformat(timespec="seconds"),
        "expires_at": (now + timedelta(hours=ttl_hours)).isoformat(timespec="seconds"),
        "created_by": created_by.strip()[:200],
        "disclaimer": (
            "Pack là đặc tả chuẩn bị test data. Hệ thống chưa gọi API tạo account, giao dịch "
            "hoặc ticket thật; QE phải xác minh data trước khi sử dụng."
        ),
    }
    try:
        with _connection() as connection:
            connection.execute(
                """
                INSERT INTO test_data_packs
                    (pack_id, feature_slug, scenario_id, status, environment,
                     expires_at, created_at, created_by, payload_json)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    pack_id,
                    feature_slug,
                    scenario_id,
                    status,
                    environment,
                    pack["expires_at"],
                    pack["created_at"],
                    pack["created_by"],
                    json.dumps(pack, ensure_ascii=False),
                ),
            )
    except (OSError, sqlite3.Error) as exc:
        raise TestDataFactoryError(f"Không thể lưu test data pack: {exc}") from None
    return _display_pack(pack)


def _display_pack(pack: dict[str, Any]) -> dict[str, Any]:
    result = dict(pack)
    now = datetime.now().astimezone()
    try:
        expired = datetime.fromisoformat(result["expires_at"]) <= now
    except (KeyError, TypeError, ValueError):
        expired = False
    if expired:
        result["status"] = "EXPIRED"
    result["created_display"] = str(result.get("created_at") or "").replace("T", " ")[:16]
    result["expires_display"] = str(result.get("expires_at") or "").replace("T", " ")[:16]
    result["copy_json"] = json.dumps(result, ensure_ascii=False, indent=2)
    return result


def list_packs(feature_slug: str, limit: int = 10) -> list[dict[str, Any]]:
    try:
        with _connection() as connection:
            rows = connection.execute(
                """
                SELECT payload_json FROM test_data_packs
                WHERE feature_slug = ? ORDER BY created_at DESC LIMIT ?
                """,
                (feature_slug, max(1, min(50, int(limit)))),
            ).fetchall()
    except (OSError, sqlite3.Error):
        return []
    packs = []
    for row in rows:
        try:
            packs.append(_display_pack(json.loads(row["payload_json"])))
        except (TypeError, json.JSONDecodeError):
            continue
    return packs


def get_pack(feature_slug: str, pack_id: str) -> dict[str, Any] | None:
    if not pack_id:
        return None
    try:
        with _connection() as connection:
            row = connection.execute(
                """
                SELECT payload_json FROM test_data_packs
                WHERE feature_slug = ? AND pack_id = ?
                """,
                (feature_slug, pack_id.strip()),
            ).fetchone()
    except (OSError, sqlite3.Error):
        return None
    if not row:
        return None
    try:
        return _display_pack(json.loads(row["payload_json"]))
    except (TypeError, json.JSONDecodeError):
        return None


def mark_verified(feature_slug: str, pack_id: str, verified_by: str) -> dict[str, Any]:
    pack = get_pack(feature_slug, pack_id)
    if not pack:
        raise TestDataFactoryError("Không tìm thấy test data pack.")
    if pack["status"] == "EXPIRED":
        raise TestDataFactoryError("Pack đã hết hạn; hãy tạo pack mới và xác minh lại data.")
    if pack.get("gaps"):
        raise TestDataFactoryError("Pack còn data gap nên chưa thể đánh dấu đã xác minh.")
    now = datetime.now().astimezone().isoformat(timespec="seconds")
    pack.pop("copy_json", None)
    pack.pop("created_display", None)
    pack.pop("expires_display", None)
    pack["status"] = "QE_VERIFIED"
    pack["data_verified"] = True
    pack["verified_at"] = now
    pack["verified_by"] = verified_by.strip()[:200]
    try:
        with _connection() as connection:
            connection.execute(
                """
                UPDATE test_data_packs
                SET status = ?, payload_json = ?
                WHERE feature_slug = ? AND pack_id = ?
                """,
                (
                    pack["status"],
                    json.dumps(pack, ensure_ascii=False),
                    feature_slug,
                    pack_id,
                ),
            )
    except (OSError, sqlite3.Error) as exc:
        raise TestDataFactoryError(f"Không thể cập nhật test data pack: {exc}") from None
    return _display_pack(pack)
