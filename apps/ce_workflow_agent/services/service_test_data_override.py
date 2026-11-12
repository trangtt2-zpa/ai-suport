"""Per-testcase test-data overrides for CE Agent regression TCs.

A row's absence means "use the code-level default" — the default itself is never stored here,
only what an operator explicitly chose to override. Same structural pattern as
service_tc_requests.py: SQLite-backed, own .sqlite3 file, own DB_PATH env override."""

from __future__ import annotations

import os
import sqlite3
from datetime import datetime
from pathlib import Path
from app_paths import APP_DIR


DB_PATH = Path(os.getenv(
    "CE_TEST_DATA_OVERRIDE_DB_PATH",
    str(APP_DIR / ".data" / "test_data_overrides.sqlite3"),
))
MAX_VALUE_CHARS = 500


class TestDataOverrideError(Exception):
    pass


def _connection() -> sqlite3.Connection:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(str(DB_PATH), timeout=10)
    connection.row_factory = sqlite3.Row
    connection.execute("""
        CREATE TABLE IF NOT EXISTS test_data_overrides (
            feature_slug TEXT NOT NULL,
            tc_id TEXT NOT NULL,
            field_key TEXT NOT NULL,
            value TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            updated_by TEXT NOT NULL,
            PRIMARY KEY (feature_slug, tc_id, field_key)
        )
    """)
    # Mỗi giá trị KHÁC NHAU từng lưu cho 1 field chỉ giữ đúng 1 dòng (PK gồm cả value) — lưu lại
    # cùng giá trị cũ chỉ cập nhật used_at (bubble lên đầu danh sách gần đây nhất), không tạo
    # dòng trùng. Đây là lịch sử để chọn lại nhanh, không phải audit log đầy đủ.
    connection.execute("""
        CREATE TABLE IF NOT EXISTS test_data_override_history (
            feature_slug TEXT NOT NULL,
            tc_id TEXT NOT NULL,
            field_key TEXT NOT NULL,
            value TEXT NOT NULL,
            used_at TEXT NOT NULL,
            PRIMARY KEY (feature_slug, tc_id, field_key, value)
        )
    """)
    return connection


def _record_history(connection: sqlite3.Connection, feature_slug: str, tc_id: str,
                     field_key: str, value: str, used_at: str) -> None:
    connection.execute(
        """
        INSERT INTO test_data_override_history
            (feature_slug, tc_id, field_key, value, used_at)
        VALUES (?, ?, ?, ?, ?)
        ON CONFLICT (feature_slug, tc_id, field_key, value) DO UPDATE SET used_at = excluded.used_at
        """,
        (feature_slug, tc_id, field_key, value, used_at),
    )


def get_current_value(feature_slug: str, tc_id: str, field_key: str, default: str) -> str:
    try:
        with _connection() as connection:
            row = connection.execute(
                """
                SELECT value FROM test_data_overrides
                WHERE feature_slug = ? AND tc_id = ? AND field_key = ?
                """,
                (feature_slug, tc_id, field_key),
            ).fetchone()
    except (OSError, sqlite3.Error):
        return default
    return row["value"] if row else default


def set_override(feature_slug: str, tc_id: str, field_key: str, value: str, updated_by: str) -> None:
    clean_value = str(value or "").strip()
    if not clean_value:
        raise TestDataOverrideError("Giá trị mới không được để trống — dùng 'Dùng lại mặc định' nếu muốn bỏ override.")
    if len(clean_value) > MAX_VALUE_CHARS:
        raise TestDataOverrideError(f"Giá trị không được vượt quá {MAX_VALUE_CHARS} ký tự.")
    now = datetime.now().astimezone().isoformat(timespec="milliseconds")
    try:
        with _connection() as connection:
            connection.execute(
                """
                INSERT INTO test_data_overrides
                    (feature_slug, tc_id, field_key, value, updated_at, updated_by)
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT (feature_slug, tc_id, field_key)
                DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at,
                              updated_by = excluded.updated_by
                """,
                (feature_slug, tc_id, field_key, clean_value, now, str(updated_by or "").strip()[:200]),
            )
            # Ghi vào lịch sử ngay trong cùng 1 hàm — không có đường nào lưu override mà bỏ qua
            # bước này, nên list_history() luôn phản ánh đúng mọi giá trị đã từng dùng.
            _record_history(connection, feature_slug, tc_id, field_key, clean_value, now)
    except (OSError, sqlite3.Error) as exc:
        raise TestDataOverrideError(f"Không thể lưu override: {exc}") from None


def reset_to_default(feature_slug: str, tc_id: str, field_key: str) -> None:
    try:
        with _connection() as connection:
            connection.execute(
                """
                DELETE FROM test_data_overrides
                WHERE feature_slug = ? AND tc_id = ? AND field_key = ?
                """,
                (feature_slug, tc_id, field_key),
            )
    except (OSError, sqlite3.Error) as exc:
        raise TestDataOverrideError(f"Không thể reset override: {exc}") from None


def list_overrides(feature_slug: str) -> dict[tuple[str, str], str]:
    try:
        with _connection() as connection:
            rows = connection.execute(
                "SELECT tc_id, field_key, value FROM test_data_overrides WHERE feature_slug = ?",
                (feature_slug,),
            ).fetchall()
    except (OSError, sqlite3.Error):
        return {}
    return {(row["tc_id"], row["field_key"]): row["value"] for row in rows}


def list_history(feature_slug: str, tc_id: str, field_key: str, limit: int = 10) -> list[str]:
    """Distinct values ever saved for this field, most-recently-used first (bounded by `limit`,
    so a field edited very often doesn't grow this list forever)."""
    try:
        with _connection() as connection:
            rows = connection.execute(
                """
                SELECT value FROM test_data_override_history
                WHERE feature_slug = ? AND tc_id = ? AND field_key = ?
                ORDER BY used_at DESC LIMIT ?
                """,
                (feature_slug, tc_id, field_key, max(1, min(50, int(limit)))),
            ).fetchall()
    except (OSError, sqlite3.Error):
        return []
    return [row["value"] for row in rows]
