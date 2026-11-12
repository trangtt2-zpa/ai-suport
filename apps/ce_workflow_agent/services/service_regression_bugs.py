"""Bug Jira đã tạo từ nút "🐞 Xác nhận lỗi" trên tab Automation Test — để hiện link bug cạnh
case và chống tạo trùng. SQLite 1 bảng, cùng kiểu service_regression_runs.py. Xem
docs/superpowers/specs/2026-10-06-regression-fail-to-jira-bug-design.md."""

import os
import sqlite3
from datetime import datetime
from pathlib import Path
from app_paths import APP_DIR

DB_PATH = Path(os.getenv(
    "CE_REGRESSION_BUGS_DB",
    str(APP_DIR / ".data" / "regression_bugs.sqlite3"),
))


def _connect():
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.execute(
        "CREATE TABLE IF NOT EXISTS bugs (id INTEGER PRIMARY KEY AUTOINCREMENT, slug TEXT NOT NULL,"
        " tc_id TEXT NOT NULL, bug_key TEXT NOT NULL, created_at TEXT NOT NULL, user TEXT)"
    )
    return conn


def record(slug, tc_id, bug_key, user):
    with _connect() as conn:
        conn.execute(
            "INSERT INTO bugs (slug, tc_id, bug_key, created_at, user) VALUES (?, ?, ?, ?, ?)",
            (slug, tc_id, bug_key, datetime.now().isoformat(timespec="seconds"), user),
        )


def bugs_for(slug):
    """{tc_id: bug_key mới nhất} của 1 tính năng."""
    if not DB_PATH.exists():
        return {}
    with _connect() as conn:
        rows = conn.execute(
            "SELECT b.tc_id, b.bug_key FROM bugs b JOIN (SELECT tc_id, MAX(id) AS id FROM bugs"
            " WHERE slug = ? GROUP BY tc_id) m ON b.id = m.id",
            (slug,),
        ).fetchall()
    return dict(rows)


def latest(slug, tc_id):
    return bugs_for(slug).get(tc_id)
