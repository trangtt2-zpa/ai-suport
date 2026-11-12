"""Số liệu cho trang "🏠 Tổng quan" (/overview) — hàm thuần, đọc file test design và lịch sử chạy
có sẵn, không gọi mạng. Số luôn tính lại mỗi lần mở trang (không gõ cứng) để không lệch nguồn.
Xem docs/superpowers/specs/2026-10-05-overview-dashboard-design.md."""

import re
from pathlib import Path

from services import service_test_design as tdsvc

_BUG_RE = re.compile(r"\bBUG-[A-Z]+-\d+\b")


def testcase_count(path):
    """Số dòng bảng Testcase (header bắt đầu "Mã | Scenario | Tiêu đề"); None nếu thiếu file/bảng."""
    if not Path(path).exists():
        return None
    table = next((t for t in tdsvc._tables(path) if t["header"][:3] == ["Mã", "Scenario", "Tiêu đề"]), None)
    return len(table["rows"]) if table else None


def bug_ids(paths):
    """Các mã BUG-<X>-<n> khác nhau xuất hiện trong các file test design."""
    found = set()
    for p in paths:
        if Path(p).exists():
            found |= set(_BUG_RE.findall(Path(p).read_text(encoding="utf-8")))
    return found


def latest_summary(latest):
    """Gộp kết quả lần chạy gần nhất mỗi case (service_regression_runs.latest) thành số PASS/FAIL."""
    if not latest:
        return None
    statuses = [r["status"] for r in latest.values()]
    return {"pass": statuses.count("pass"), "fail": statuses.count("fail"), "total": len(statuses)}
