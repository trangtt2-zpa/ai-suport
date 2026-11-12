"""Lịch sử các lần chạy locator canary (smoke) — file JSONL trong .data/, mỗi dòng 1 lần chạy.

Canary chỉ báo trạng thái hiện tại; module này lưu lại để thấy xu hướng ("tuần này TPE drift từ
hôm nào") và để job chạy lịch biết cần cảnh báo gì. Không chứa dữ liệu nhạy cảm: chỉ tên module,
trạng thái, thời gian chạy.
"""
import json
import os
from datetime import datetime
from pathlib import Path

from app_paths import APP_DIR

HISTORY_FILE = Path(os.getenv("SMOKE_HISTORY_FILE", str(APP_DIR / ".data" / "smoke_history.jsonl")))
MAX_KEEP = 500


def record(response: dict, source: str = "manual") -> dict:
    """Ghi 1 dòng lịch sử từ kết quả canary.run_all_checks(). Trả về entry đã ghi."""
    results = response.get("results") or []
    entry = {
        "at": datetime.now().isoformat(timespec="seconds"),
        "source": source,
        "collapsed": bool(response.get("collapsed")),
        "overall": overall_status(response),
        "modules": {r["name"]: {"status": r["status"], "ms": r.get("elapsed_ms"), "detail": r.get("detail", "")}
                    for r in results},
    }
    HISTORY_FILE.parent.mkdir(parents=True, exist_ok=True)
    with HISTORY_FILE.open("a", encoding="utf-8") as f:
        f.write(json.dumps(entry, ensure_ascii=False) + "\n")
    _trim()
    return entry


def overall_status(response: dict) -> str:
    """ok | not_logged_in | problem. 'problem' = có module drift/error (khác not_logged_in)."""
    if response.get("collapsed"):
        return "not_logged_in"
    statuses = {r["status"] for r in response.get("results") or []}
    if not statuses:
        return "problem"
    if statuses == {"ok"}:
        return "ok"
    if statuses <= {"ok", "not_logged_in"} and "not_logged_in" in statuses:
        return "not_logged_in"
    return "problem"


def recent(limit: int = 30) -> list:
    if not HISTORY_FILE.exists():
        return []
    rows = []
    for line in HISTORY_FILE.read_text(encoding="utf-8").splitlines():
        try:
            rows.append(json.loads(line))
        except ValueError:
            continue  # dòng hỏng (ghi dở) không làm hỏng cả lịch sử
    return rows[-limit:][::-1]  # mới nhất trước


def _trim() -> None:
    lines = HISTORY_FILE.read_text(encoding="utf-8").splitlines()
    if len(lines) > MAX_KEEP:
        HISTORY_FILE.write_text("\n".join(lines[-MAX_KEEP:]) + "\n", encoding="utf-8")
