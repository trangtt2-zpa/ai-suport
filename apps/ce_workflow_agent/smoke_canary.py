#!/usr/bin/env python3
"""Smoke theo lịch: chạy locator canary (headless, chỉ đọc), lưu lịch sử, cảnh báo khi có vấn đề.

Chạy tay:   .venv/bin/python apps/ce_workflow_agent/smoke_canary.py [--notify]
Exit code:  0 = mọi trang ok · 1 = có trang drift/lỗi (UI CS Tool có thể đổi) · 2 = phiên đăng nhập hết hạn
Phiên hết hạn (2) KHÔNG phải lỗi code: chạy 1 regression case thật (hoặc đăng nhập SSO) để làm mới.
"""
import asyncio
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from automation import browser_locator_canary as canary  # noqa: E402
from services import service_smoke_history as history  # noqa: E402

LABEL = {"ok": "✅", "not_logged_in": "🔒", "drift": "⚠️", "error": "❌"}


def _notify(title: str, message: str) -> None:
    subprocess.run(["osascript", "-e", f'display notification "{message}" with title "{title}"'],
                   capture_output=True, check=False)


def main(argv: list) -> int:
    response = asyncio.run(canary.run_all_checks())
    entry = history.record(response, source="schedule" if "--notify" in argv else "cli")
    for name, m in entry["modules"].items():
        print(f"{LABEL.get(m['status'], '?')} {name:<10} {m['status']:<14} {m['ms']} ms {m['detail']}")
    overall = entry["overall"]
    print(f"→ {overall} ({entry['at']})")
    if overall == "ok":
        return 0
    if overall == "not_logged_in":
        if "--notify" in argv:
            _notify("CE Agent smoke", "Phiên CS Tool hết hạn — đăng nhập lại (chạy 1 case) để smoke chạy tiếp")
        return 2
    bad = [n for n, m in entry["modules"].items() if m["status"] in ("drift", "error")]
    if "--notify" in argv:
        _notify("CE Agent smoke", f"UI CS Tool có thể đã đổi: {', '.join(bad)}")
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
