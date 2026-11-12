"""Shared backlog of proposed new automated regression testcases for CE Agent.

This module only stores and validates requests — it never generates or runs any automation
code. A request describes what an operator wants automated; a human later opens a real Claude
Code session to build/verify it (see CLAUDE.md's "When adding a 6th module" section) and records
the outcome back onto the same request via `update_status()`."""

from __future__ import annotations

import os
import sqlite3
from datetime import datetime
from pathlib import Path
from app_paths import APP_DIR
from typing import Any


DB_PATH = Path(os.getenv(
    "CE_TC_REQUESTS_DB_PATH",
    str(APP_DIR / ".data" / "tc_requests.sqlite3"),
))
MAX_TITLE_CHARS = 200
MAX_DESCRIPTION_CHARS = 20_000
MAX_RESULT_NOTE_CHARS = 5_000

FEATURES = {
    "outapp-ticket", "freeze-balance", "money-recovery", "user-query", "tpe-transaction", "khac",
}
STATUSES = {"new", "in_progress", "done", "rejected"}


class TCRequestError(Exception):
    pass


def _connection() -> sqlite3.Connection:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(str(DB_PATH), timeout=10)
    connection.row_factory = sqlite3.Row
    connection.execute("""
        CREATE TABLE IF NOT EXISTS tc_requests (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            feature TEXT NOT NULL,
            title TEXT NOT NULL,
            description TEXT NOT NULL,
            status TEXT NOT NULL,
            result_note TEXT,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        )
    """)
    connection.execute("""
        CREATE INDEX IF NOT EXISTS idx_tc_requests_status_updated
        ON tc_requests(status, updated_at DESC)
    """)
    return connection


def _clean_feature(feature: str) -> str:
    value = str(feature or "").strip()
    if value not in FEATURES:
        raise TCRequestError(f"Feature không hợp lệ: {feature!r}.")
    return value


def _clean_status(status: str) -> str:
    value = str(status or "").strip()
    if value not in STATUSES:
        raise TCRequestError(f"Trạng thái không hợp lệ: {status!r}.")
    return value


def _clean_title_and_description(title: str, description: str) -> tuple[str, str]:
    clean_title = str(title or "").strip()
    clean_description = str(description or "").strip()
    if not clean_title:
        raise TCRequestError("Tiêu đề request không được để trống.")
    if len(clean_title) > MAX_TITLE_CHARS:
        raise TCRequestError(f"Tiêu đề request không được vượt quá {MAX_TITLE_CHARS} ký tự.")
    if not clean_description:
        raise TCRequestError("Mô tả request không được để trống.")
    if len(clean_description) > MAX_DESCRIPTION_CHARS:
        raise TCRequestError(
            f"Mô tả request không được vượt quá {MAX_DESCRIPTION_CHARS} ký tự."
        )
    return clean_title, clean_description


def _clean_result_note(result_note: str) -> str | None:
    value = str(result_note or "").strip()
    if len(value) > MAX_RESULT_NOTE_CHARS:
        raise TCRequestError(
            f"Ghi chú kết quả không được vượt quá {MAX_RESULT_NOTE_CHARS} ký tự."
        )
    return value or None


def _display(row: sqlite3.Row | dict[str, Any]) -> dict[str, Any]:
    request = dict(row)
    request["created_display"] = str(request.get("created_at") or "").replace("T", " ")[:16]
    request["updated_display"] = str(request.get("updated_at") or "").replace("T", " ")[:16]
    return request


def create_request(feature: str, title: str, description: str) -> dict[str, Any]:
    feature = _clean_feature(feature)
    title, description = _clean_title_and_description(title, description)
    # milliseconds (not "seconds" like other services here) — sub-second precision keeps
    # updated_at strictly increasing across back-to-back writes in the same test/request cycle,
    # so ORDER BY updated_at DESC never has to fall back to the id DESC tiebreak.
    now = datetime.now().astimezone().isoformat(timespec="milliseconds")
    try:
        with _connection() as connection:
            cursor = connection.execute(
                """
                INSERT INTO tc_requests
                    (feature, title, description, status, result_note, created_at, updated_at)
                VALUES (?, ?, ?, 'new', NULL, ?, ?)
                """,
                (feature, title, description, now, now),
            )
            new_id = cursor.lastrowid
    except (OSError, sqlite3.Error) as exc:
        raise TCRequestError(f"Không thể tạo request: {exc}") from None
    request = get_request(new_id)
    if not request:
        raise TCRequestError("Đã tạo nhưng không thể đọc lại request.")
    return request


def get_request(request_id: int | str) -> dict[str, Any] | None:
    try:
        normalized_id = int(request_id)
    except (TypeError, ValueError):
        return None
    try:
        with _connection() as connection:
            row = connection.execute(
                "SELECT * FROM tc_requests WHERE id = ?", (normalized_id,)
            ).fetchone()
    except (OSError, sqlite3.Error):
        return None
    return _display(row) if row else None


def list_requests(
    feature: str | None = None, status: str | None = None
) -> list[dict[str, Any]]:
    clauses = []
    params: list[str] = []
    if feature not in (None, ""):
        clauses.append("feature = ?")
        params.append(_clean_feature(feature))
    if status not in (None, ""):
        clauses.append("status = ?")
        params.append(_clean_status(status))
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    try:
        with _connection() as connection:
            rows = connection.execute(
                f"SELECT * FROM tc_requests {where} ORDER BY updated_at DESC, id DESC",
                params,
            ).fetchall()
    except (OSError, sqlite3.Error) as exc:
        raise TCRequestError(f"Không thể tải danh sách request: {exc}") from None
    return [_display(row) for row in rows]


def update_status(
    request_id: int | str, status: str, result_note: str = ""
) -> dict[str, Any]:
    status = _clean_status(status)
    result_note = _clean_result_note(result_note)
    try:
        normalized_id = int(request_id)
    except (TypeError, ValueError):
        raise TCRequestError("Mã request không hợp lệ.") from None
    # milliseconds (not "seconds" like other services here) — same reasoning as create_request()
    # above: keeps updated_at strictly increasing across rapid create-then-update sequences so the
    # list sort never has to fall back to the id DESC tiebreak.
    now = datetime.now().astimezone().isoformat(timespec="milliseconds")
    try:
        with _connection() as connection:
            cursor = connection.execute(
                """
                UPDATE tc_requests
                SET status = ?, result_note = ?, updated_at = ?
                WHERE id = ?
                """,
                (status, result_note, now, normalized_id),
            )
            if cursor.rowcount != 1:
                raise TCRequestError("Không tìm thấy request cần cập nhật.")
    except TCRequestError:
        raise
    except (OSError, sqlite3.Error) as exc:
        raise TCRequestError(f"Không thể cập nhật request: {exc}") from None
    request = get_request(normalized_id)
    if not request:
        raise TCRequestError("Đã cập nhật nhưng không thể đọc lại request.")
    return request
