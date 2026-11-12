"""Lịch sử chạy regression (mỗi lần bấm Run 1 case) — nền cho "Lần chạy gần nhất" trên tab
Regression và cho việc đo impact sau này. SQLite 1 bảng, không ORM, cùng kiểu service_notes.py."""

import os
import sqlite3
from pathlib import Path
from app_paths import APP_DIR

DB_PATH = Path(os.getenv(
    "CE_REGRESSION_RUNS_DB",
    str(APP_DIR / ".data" / "regression_runs.sqlite3"),
))


def _connect():
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute(
        "CREATE TABLE IF NOT EXISTS runs (id INTEGER PRIMARY KEY AUTOINCREMENT, slug TEXT NOT NULL,"
        " tc_id TEXT NOT NULL, started_at TEXT NOT NULL, duration_s REAL, status TEXT NOT NULL,"
        " summary TEXT, user TEXT)"
    )
    return conn


def record(slug, tc_id, started_at, duration_s, status, summary, user):
    with _connect() as conn:
        conn.execute(
            "INSERT INTO runs (slug, tc_id, started_at, duration_s, status, summary, user)"
            " VALUES (?, ?, ?, ?, ?, ?, ?)",
            (slug, tc_id, started_at, duration_s, status, summary, user),
        )


def latest(slug):
    if not DB_PATH.exists():
        return {}
    with _connect() as conn:
        rows = conn.execute(
            "SELECT r.* FROM runs r JOIN (SELECT tc_id, MAX(id) AS id FROM runs WHERE slug = ?"
            " GROUP BY tc_id) m ON r.id = m.id",
            (slug,),
        ).fetchall()
    return {
        r["tc_id"]: {k: r[k] for k in ("started_at", "duration_s", "status", "summary", "user")}
        for r in rows
    }


def totals():
    """Tổng số lần chạy và thời gian trung bình (giây, làm tròn) — cho trang Tổng quan."""
    if not DB_PATH.exists():
        return {"runs": 0, "avg_s": None}
    with _connect() as conn:
        n, avg = conn.execute("SELECT COUNT(*), AVG(duration_s) FROM runs").fetchone()
    return {"runs": n, "avg_s": round(avg) if avg is not None else None}
