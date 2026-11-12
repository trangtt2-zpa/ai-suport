"""Persistent personal notes for CE Agent users."""

from __future__ import annotations

import os
import sqlite3
from datetime import datetime
from pathlib import Path
from app_paths import APP_DIR
from typing import Any


DB_PATH = Path(os.getenv(
    "CE_NOTES_DB_PATH",
    str(APP_DIR / ".data" / "notes.sqlite3"),
))
MAX_TITLE_CHARS = 200
MAX_BODY_CHARS = 50_000
MAX_SEARCH_CHARS = 200


class NotesError(Exception):
    pass


def _connection() -> sqlite3.Connection:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(str(DB_PATH), timeout=10)
    connection.row_factory = sqlite3.Row
    connection.execute("""
        CREATE TABLE IF NOT EXISTS personal_notes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            owner TEXT NOT NULL,
            title TEXT NOT NULL,
            body TEXT NOT NULL,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        )
    """)
    connection.execute("""
        CREATE INDEX IF NOT EXISTS idx_personal_notes_owner_updated
        ON personal_notes(owner, updated_at DESC)
    """)
    return connection


def _clean_owner(owner: str) -> str:
    value = str(owner or "").strip()
    if not value:
        raise NotesError("Không xác định được người sở hữu note.")
    return value[:200]


def _clean_content(title: str, body: str) -> tuple[str, str]:
    clean_title = str(title or "").strip()
    clean_body = str(body or "").strip()
    if not clean_title:
        raise NotesError("Tiêu đề note không được để trống.")
    if len(clean_title) > MAX_TITLE_CHARS:
        raise NotesError(f"Tiêu đề note không được vượt quá {MAX_TITLE_CHARS} ký tự.")
    if len(clean_body) > MAX_BODY_CHARS:
        raise NotesError(f"Nội dung note không được vượt quá {MAX_BODY_CHARS} ký tự.")
    return clean_title, clean_body


def _display(row: sqlite3.Row | dict[str, Any]) -> dict[str, Any]:
    note = dict(row)
    compact_body = " ".join(str(note.get("body") or "").split())
    note["excerpt"] = compact_body[:120] + ("…" if len(compact_body) > 120 else "")
    note["updated_display"] = str(note.get("updated_at") or "").replace("T", " ")[:16]
    return note


def save_note(owner: str, title: str, body: str, note_id: int | str | None = None) -> dict[str, Any]:
    owner = _clean_owner(owner)
    title, body = _clean_content(title, body)
    now = datetime.now().astimezone().isoformat(timespec="seconds")
    try:
        with _connection() as connection:
            if note_id not in (None, ""):
                try:
                    normalized_id = int(note_id)
                except (TypeError, ValueError):
                    raise NotesError("Mã note không hợp lệ.") from None
                cursor = connection.execute(
                    """
                    UPDATE personal_notes
                    SET title = ?, body = ?, updated_at = ?
                    WHERE id = ? AND owner = ?
                    """,
                    (title, body, now, normalized_id, owner),
                )
                if cursor.rowcount != 1:
                    raise NotesError("Không tìm thấy note cần cập nhật.")
                saved_id = normalized_id
            else:
                cursor = connection.execute(
                    """
                    INSERT INTO personal_notes (owner, title, body, created_at, updated_at)
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    (owner, title, body, now, now),
                )
                saved_id = cursor.lastrowid
    except NotesError:
        raise
    except (OSError, sqlite3.Error) as exc:
        raise NotesError(f"Không thể lưu note: {exc}") from None
    note = get_note(owner, saved_id)
    if not note:
        raise NotesError("Đã lưu nhưng không thể đọc lại note.")
    return note


def get_note(owner: str, note_id: int | str) -> dict[str, Any] | None:
    owner = _clean_owner(owner)
    try:
        normalized_id = int(note_id)
    except (TypeError, ValueError):
        return None
    try:
        with _connection() as connection:
            row = connection.execute(
                "SELECT * FROM personal_notes WHERE id = ? AND owner = ?",
                (normalized_id, owner),
            ).fetchone()
    except (OSError, sqlite3.Error):
        return None
    return _display(row) if row else None


def search_notes(owner: str, query: str = "", limit: int = 50) -> list[dict[str, Any]]:
    owner = _clean_owner(owner)
    query = str(query or "").strip()
    if len(query) > MAX_SEARCH_CHARS:
        raise NotesError(f"Từ khóa tìm kiếm không được vượt quá {MAX_SEARCH_CHARS} ký tự.")
    try:
        safe_limit = max(1, min(200, int(limit)))
    except (TypeError, ValueError):
        safe_limit = 50
    try:
        with _connection() as connection:
            rows = connection.execute(
                """
                SELECT * FROM personal_notes
                WHERE owner = ? ORDER BY updated_at DESC, id DESC
                """,
                (owner,),
            ).fetchall()
    except (OSError, sqlite3.Error) as exc:
        raise NotesError(f"Không thể tìm note: {exc}") from None

    if query:
        needle = query.casefold()
        rows = [
            row for row in rows
            if needle in str(row["title"]).casefold() or needle in str(row["body"]).casefold()
        ]
    return [_display(row) for row in rows[:safe_limit]]
