"""Tổng quan chất lượng (/overview)."""
from fastapi import APIRouter
from fastapi import Request, Depends
from services import service_regression_runs as runsvc
from services import service_overview as ovsvc
from config.features import MAIN_FEATURES
from web_core import require_login, render
from web_shared import (
    _grouped_regression_cases,
    _safe,
    _test_design_file,
)
router = APIRouter()


# ── Tổng quan (/overview) — trang chủ cho người xem ─────────────────────
# Mọi số tính lại mỗi lần mở từ file test design + lịch sử chạy (không gõ cứng, không gọi mạng);
# 1 số lỗi thì hiện "—" chứ không làm hỏng trang. Xem
# docs/superpowers/specs/2026-10-05-overview-dashboard-design.md.
OVERVIEW_CS_FEATURES = ["user-query", "tpe-transaction", "outapp-ticket", "freeze-balance", "money-recovery"]

OVERVIEW_INAPP_FEATURES = ["submit-ticket", "chatbot", "livechat"]

def _automated_case_count(slug):
    """Số case có nút Run trên tab Automation Test — cùng logic hiển thị của trang tính năng."""
    return sum(1 for c in _grouped_regression_cases(slug)
               if c.get("automated") and c["automated"] != "pending")

@router.get("/overview")
def overview(request: Request, user: str = Depends(require_login)):
    rows = []
    for slug in OVERVIEW_CS_FEATURES:
        design = _test_design_file(slug)
        rows.append({
            "slug": slug,
            "title": MAIN_FEATURES[slug]["title"],
            "designed": _safe(lambda: ovsvc.testcase_count(design) if design else None, f"testcase {slug}"),
            "automated": _safe(lambda: _automated_case_count(slug), f"automated {slug}"),
            "last": _safe(lambda: ovsvc.latest_summary(runsvc.latest(slug)), f"runs {slug}"),
        })
    # In-app (Submit ticket, Chatbot, Livechat) chưa có file test design: "Thiết kế" = số case trong
    # tab Regression của tính năng, "Tự động" = số case có nút Run thật (vd Chatbot TC-01/TC-04 chạy
    # trên Zalopay web QC), lần chạy gần nhất đọc từ cùng lịch sử chạy như CS Tool.
    for slug in OVERVIEW_INAPP_FEATURES:
        if slug not in MAIN_FEATURES:
            continue
        rows.append({
            "slug": slug,
            "title": "In-app · " + MAIN_FEATURES[slug]["title"],
            "designed": _safe(lambda: len(_grouped_regression_cases(slug)) or None, f"case {slug}"),
            "automated": _safe(lambda: _automated_case_count(slug), f"automated {slug}"),
            "last": _safe(lambda: ovsvc.latest_summary(runsvc.latest(slug)), f"runs {slug}"),
        })
    designs = [p for p in (_test_design_file(s) for s in OVERVIEW_CS_FEATURES) if p]
    totals = _safe(runsvc.totals, "run totals") or {}
    stats = {
        "designed": sum(r["designed"] or 0 for r in rows),
        "automated": sum(r["automated"] or 0 for r in rows),
        "bugs": _safe(lambda: len(ovsvc.bug_ids(designs)), "bugs"),
        "runs": totals.get("runs"),
        "avg_s": totals.get("avg_s"),
    }
    # Thứ tự "Chạy tất cả robot": đúng thứ tự các dòng trong bảng (trên xuống), chỉ tính năng có case automation thật
    run_chain = [r["slug"] for r in rows if (r["automated"] or 0) > 0]
    return render(request, "overview.html", section="overview", rows=rows, stats=stats, inapp=[], run_chain=run_chain)
