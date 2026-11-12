"""Trang tính năng CS Tool (/features): tài liệu, test design, regression Run, automation theo từng module."""
from fastapi import APIRouter
import os
import json
import functools
import time
import random
import asyncio
import subprocess
import markdown
from pathlib import Path
from datetime import datetime, timezone
from urllib.parse import urlencode
from fastapi import Request, Depends, Form, HTTPException
from fastapi.responses import JSONResponse, RedirectResponse
from services import service_jira as jsvc
from services import service_confluence as csvc
from services import service_docs as docsvc
from services import service_test_design as tdsvc
from services import service_regression_runs as runsvc
from services import service_regression_bugs as rbsvc
from automation import browser_chatbot as bchatsvc
from automation import browser_ekyc_request as bekycsvc
from services import service_outapp as osvc
from automation import browser_outapp as bosvc
from automation import browser_freeze as bfsvc
from automation import browser_recovery as brsvc
from automation import browser_userquery as buqsvc
from automation import browser_tpe as btpesvc
from services import service_test_data_factory as tdfsvc
from services import service_grpc_user_life_cycle as ulcsvc
from automation import outapp_fixture
from automation import test_fixture as tfx
from services import service_test_data_override as tdovsvc
from config.features import MAIN_FEATURES
from config.tc_configs import OUTAPP_TC_CONFIG, MONEY_RECOVERY_TC_CONFIG
from config.test_data_guide import TEST_DATA_GUIDE
from config.regression_cases import REGRESSION_CASES
from web_core import BASE_DIR, require_login, flash, render
from web_shared import (
    FREEZE_TC_CONFIG,
    MD_EXTENSIONS,
    OUTAPP_LIST_TC_RUNNERS,
    TC_OVERRIDE_FIELDS_BY_SLUG,
    TEST_DESIGN_REGRESSION,
    TPE_EXPORT_DATE_RANGE,
    TPE_TC_CONFIG,
    USER_QUERY_HIDDEN_TCS,
    USER_QUERY_TC_CONFIG,
    _grouped_regression_cases,
    _require_test_user_id,
    _safe,
    _test_design_file,
    logger,
)
router = APIRouter()


# Nút "🐞 Xác nhận lỗi" trên tab Automation Test: QE xác nhận case FAIL là lỗi thật → tạo Bug Jira
# link Relates tới story regression, cùng epic, không assignee. Xem
# docs/superpowers/specs/2026-10-06-regression-fail-to-jira-bug-design.md.
REGRESSION_BUG_STORY = os.getenv("REGRESSION_BUG_STORY", "PCPOP-163623")

REGRESSION_BUG_EPIC = os.getenv("REGRESSION_BUG_EPIC", "PCPOP-163332")

@router.post("/features/{slug}/regression/{tc_id}/report-bug")
async def regression_report_bug(request: Request, slug: str, tc_id: str,
                                summary: str = Form(...), description: str = Form(...),
                                user: str = Depends(require_login)):
    if slug not in MAIN_FEATURES:
        return JSONResponse({"detail": "Không có tính năng này."}, status_code=404)
    if not summary.strip():
        return JSONResponse({"detail": "Summary không được để trống."}, status_code=400)
    existing = rbsvc.latest(slug, tc_id)
    if existing:
        # Chỉ tạo bug mới khi bug cũ của case đã Resolved/Closed trên Jira; không kiểm tra được
        # (Jira lỗi, bug không còn) thì từ chối — thà QE thử lại còn hơn tạo trùng.
        try:
            info = jsvc.issue_statuses([existing]).get(existing)
        except jsvc.JiraError:
            info = None
        url = f"{jsvc.JIRA_URL}/browse/{existing}"
        if info is None:
            return JSONResponse({"detail": f"Không kiểm tra được trạng thái bug {existing} trên Jira, thử lại sau.",
                                 "bug_key": existing, "url": url}, status_code=503)
        if not info["done"]:
            return JSONResponse({"detail": f"Bug {existing} của case này vẫn đang mở ({info['status']}).",
                                 "bug_key": existing, "url": url, **info}, status_code=409)
    try:
        bug_key, warning = jsvc.report_bug(
            REGRESSION_BUG_STORY, summary.strip(), description,
            priority="P3 (Medium)", assignee=None, severity="Medium",
            environments="Sandbox_QC", epic_link=REGRESSION_BUG_EPIC,
        )
    except jsvc.JiraError as e:
        return JSONResponse({"detail": f"Lỗi tạo bug: {e}"}, status_code=502)
    rbsvc.record(slug, tc_id, bug_key, user)
    return JSONResponse({"bug_key": bug_key, "url": f"{jsvc.JIRA_URL}/browse/{bug_key}",
                         "warning": warning, "story": REGRESSION_BUG_STORY})

@router.get("/features/{slug}/regression/bug-status")
async def regression_bug_status(request: Request, slug: str, user: str = Depends(require_login)):
    """Trạng thái Jira của bug mới nhất mỗi case — trang gọi khi mở để biết case Fail nào được
    "Tạo bug mới" (bug cũ đã Resolved/Closed) và case nào chỉ hiện link bug đang mở."""
    bugs = rbsvc.bugs_for(slug)
    if not bugs:
        return JSONResponse({})
    try:
        statuses = jsvc.issue_statuses(list(set(bugs.values())))
    except jsvc.JiraError as e:
        return JSONResponse({"detail": str(e)}, status_code=502)
    return JSONResponse({
        tc_id: {"key": key, "url": f"{jsvc.JIRA_URL}/browse/{key}", **statuses.get(key, {"status": "", "done": False})}
        for tc_id, key in bugs.items()
    })

# TC-03 tái sử dụng create_ticket() (TC-01's amount nhỏ) để có 1 ticket phong tỏa DƯƠNG thật, rồi
# gọi unfreeze_and_approve() ngay trên ticket đó — verify sống 2026-09-04: cùng 1 tài khoản CS
# làm được cả 2 bước, không cần đổi role.
FREEZE_UNFREEZE_TC_CONFIG = {
    "TC-03": {"amount": bfsvc.DEFAULT_AMOUNT},
}

# TC-04 dùng bfsvc.create_bulk() — không cần config theo từng TC (chỉ 1 TC dùng chung hàm này),
# giữ dict rỗng để đồng nhất pattern kiểm tra "if tc_id in ..._TC_CONFIG" với 2 config phía trên.
FREEZE_BULK_TC_CONFIG = {
    "TC-04": {},
}

# TC-05 dùng bfsvc.search_and_export() — không cần config theo từng TC (chỉ 1 TC dùng chung hàm
# này), giữ dict rỗng để đồng nhất pattern kiểm tra "if tc_id in ..._TC_CONFIG" giống
# FREEZE_BULK_TC_CONFIG.
FREEZE_FILTER_TC_CONFIG = {
    "TC-05": {},
}

# TC-03 dùng brsvc.create_bulk() — không cần config theo từng TC (chỉ 1 TC dùng chung hàm này),
# giữ dict rỗng để đồng nhất pattern kiểm tra "if tc_id in ..._TC_CONFIG" giống
# FREEZE_BULK_TC_CONFIG.
MONEY_RECOVERY_BULK_TC_CONFIG = {
    "TC-03": {},
}

# TC-04 dùng brsvc.search_and_export() — không cần config theo từng TC (chỉ 1 TC dùng chung hàm
# này), giữ dict rỗng để đồng nhất pattern kiểm tra "if tc_id in ..._TC_CONFIG" giống
# FREEZE_FILTER_TC_CONFIG.
MONEY_RECOVERY_FILTER_TC_CONFIG = {
    "TC-04": {},
}

def _resolve_override_values(slug: str, tc_id: str) -> dict:
    """Current value (override if saved, else default) for every overridable field of `tc_id`
    under `slug`. Single source both the Run route and the Data Test tab / Regression tab display
    resolve through, so none of them can drift from what the others show/use. `slug` must be a
    key in TC_OVERRIDE_FIELDS_BY_SLUG (defined below, after TPE_TC_CONFIG) — an unknown slug or
    tc_id simply yields no overridable fields, same as today's unknown-tc_id behavior."""
    return {
        field["key"]: tdovsvc.get_current_value(
            slug, tc_id, field["key"], field["default"](),
        )
        for field in TC_OVERRIDE_FIELDS_BY_SLUG.get(slug, {}).get(tc_id, [])
    }

# TC-10 (Xuất PDF) / TC-11 (Xuất Excel) — 2 TC test tính năng xuất file, verify data khớp giữa
# UI và file (khác freeze-balance/money-recovery's export TC, vốn chỉ verify "file > 0 byte" —
# xem docs/superpowers/specs/2026-09-11-tpe-export-verification-design.md). Dùng dict RIÊNG
# (không gộp vào TPE_TC_CONFIG) vì route dispatch cho 2 TC này hoàn toàn khác nhánh info_type/
# search_value — cùng lý do freeze-balance/money-recovery tách FREEZE_BULK_TC_CONFIG/
# MONEY_RECOVERY_BULK_TC_CONFIG riêng khỏi *_TC_CONFIG.
TPE_EXPORT_TC_CONFIG = {"TC-10": "pdf", "TC-11": "excel"}

# Cảnh báo "doc có thể đã lỗi thời" cho Main Feature docs (giải pháp nhẹ đã chọn: so ngày
# sửa cuối của file .md với ngày sửa cuối của các trang Confluence nó trích dẫn — không tự
# sửa nội dung, chỉ báo để người review). "Ngày sửa cuối của doc" lấy từ chính git log của
# file đó thay vì 1 field khai báo tay riêng — tránh tạo thêm 1 nguồn sự thật nữa dễ lệch
# theo thời gian giống lỗi 2 nguồn KB cũ (xem service_kb.py đã xoá).
_STALENESS_CACHE_TTL = 2 * 3600

_staleness_cache = {}  # slug -> (timestamp, result dict hoặc None)

def _doc_last_modified(path):
    """Ngày sửa cuối = max(ngày commit git, mtime filesystem) — mtime để bắt cả sửa đổi
    chưa commit (rất phổ biến khi đang làm việc), git log để không tụt lùi về ngày clone/
    checkout khi file không đổi giữa các lần deploy."""
    mtime_dt = datetime.fromtimestamp(Path(path).stat().st_mtime, tz=timezone.utc)
    try:
        result = subprocess.run(
            ["git", "log", "-1", "--format=%aI", "--", path],
            cwd=BASE_DIR, capture_output=True, text=True, timeout=3,
        )
        if result.returncode == 0 and result.stdout.strip():
            git_dt = datetime.fromisoformat(result.stdout.strip())
            return max(git_dt, mtime_dt)
    except Exception:
        pass
    return mtime_dt

def _check_staleness(slug, doc_path, sources_md):
    now = time.time()
    cached = _staleness_cache.get(slug)
    if cached and now - cached[0] < _STALENESS_CACHE_TTL:
        return cached[1]

    result = None
    try:
        doc_dt = _doc_last_modified(doc_path)
        newest_source_dt, newest_source_id = None, None
        for page_id in docsvc.extract_confluence_page_ids(sources_md):
            try:
                when = csvc.get_page_last_modified(page_id)
            except csvc.ConfluenceError:
                continue
            if not when:
                continue
            when_dt = datetime.fromisoformat(when)
            if newest_source_dt is None or when_dt > newest_source_dt:
                newest_source_dt, newest_source_id = when_dt, page_id
        if newest_source_dt and newest_source_dt > doc_dt:
            result = {
                "doc_updated": doc_dt.date().isoformat(),
                "source_updated": newest_source_dt.date().isoformat(),
                "source_page_id": newest_source_id,
                "doc_file": Path(doc_path).name,
            }
    except Exception:
        result = None  # cảnh báo nhẹ — lỗi thì bỏ qua, không chặn render trang

    _staleness_cache[slug] = (now, result)
    return result

EKYC_TC_RUNNERS = {
    "TC-21": lambda v: bekycsvc.tc21_open_page(),
    "TC-22": lambda v: bekycsvc.tc22_filter_options(),
    "TC-23": lambda v: bekycsvc.tc23_search_all(v["date_from"], v["date_to"]),
    "TC-24": lambda v: bekycsvc.tc24_filter_status(v["date_from"], v["date_to"], v["status"]),
    "TC-25": lambda v: bekycsvc.tc25_filter_kyc_source(v["date_from"], v["date_to"], v["kyc_source"]),
    "TC-26": lambda v: bekycsvc.tc26_search_by_info(v["date_from"], v["date_to"]),
    "TC-27": lambda v: bekycsvc.tc27_range_over_60_days(v["date_from"], v["date_to"]),
    "TC-28": lambda v: bekycsvc.tc28_empty_result(v["date_from"], v["date_to"], v["status"]),
    "TC-29": lambda v: bekycsvc.tc29_view_detail(v["date_from"], v["date_to"]),
    "TC-30": lambda v: bekycsvc.tc30_export(v["date_from"], v["date_to"]),
}

async def _run_ekyc_case(tc_id):
    values = _resolve_override_values("user-query", tc_id)
    try:
        result = await EKYC_TC_RUNNERS[tc_id](values)
    except bekycsvc.BrowserEkycError as e:
        raise HTTPException(status_code=400, detail=str(e))
    steps = {c["key"]: {"status": c["status"], "actual": c["actual"]} for c in result["checks"]}
    return {"passed": all(s["status"] == "pass" for s in steps.values()), "steps": steps}

def _checks_to_result(result):
    steps = {c["key"]: {"status": c["status"], "actual": c["actual"]} for c in result["checks"]}
    return {"passed": all(v["status"] == "pass" for v in steps.values()), "steps": steps}

@router.post("/features/outapp-ticket/regression/{tc_id}/run")
async def outapp_list_regression_run(tc_id: str, user: str = Depends(require_login)):
    if tc_id not in OUTAPP_LIST_TC_RUNNERS:
        raise HTTPException(status_code=404, detail=f"{tc_id} không có chế độ Run đơn lẻ")

    async def _impl():
        try:
            return _checks_to_result(await OUTAPP_LIST_TC_RUNNERS[tc_id]())
        except bosvc.BrowserOutAppError as e:
            raise HTTPException(status_code=400, detail=str(e))
    return await _recorded_run("outapp-ticket", tc_id, user, _impl)

def _split_regression_checklist(md: str):
    """Tách heading đầu "## Checklist regression — <tên>" của mục "# Regression test" ra làm nhãn
    khối thu gọn trên tab Automation Test (mặc định đóng — người vận hành thấy phần này rườm rà,
    2026-10-05); phần còn lại render bên trong khối. Không có heading thì dùng nhãn mặc định."""
    lines = (md or "").strip().splitlines()
    if lines and lines[0].startswith("#"):
        return lines[0].lstrip("#").strip(), "\n".join(lines[1:]).strip()
    return "Checklist regression", "\n".join(lines).strip()

def _distinct_regression_groups(cases: list) -> list:
    """Danh sách (group, group_key) PHÂN BIỆT theo đúng thứ tự xuất hiện trong `cases` — dùng để
    render nút "Run nhóm" gộp chung lên khu vực "Run tất cả" ở đầu trang, thay vì rải rác ở từng
    header nhóm bên dưới (theo yêu cầu người vận hành)."""
    seen = []
    seen_keys = set()
    for tc in cases:
        if tc.get("group") and tc["group_key"] not in seen_keys:
            seen.append({"group": tc["group"], "group_key": tc["group_key"]})
            seen_keys.add(tc["group_key"])
    return seen

def _build_test_data_override_rows(slug: str) -> list:
    """Row data for the Update Data tab's override panel (Data Test tab) for `slug` — one row
    per overridable field of every TC in TC_OVERRIDE_FIELDS_BY_SLUG[slug]. Returns [] for a slug
    with no override schema (e.g. outapp-ticket), same as today's behavior for every non-
    user-query slug before this feature existed."""
    fields_by_tc = TC_OVERRIDE_FIELDS_BY_SLUG.get(slug)
    if not fields_by_tc:
        return []
    current_overrides = tdovsvc.list_overrides(slug)
    # Nhãn cho dropdown "Testcase" ở tab Data Test — tái dùng summary đã có trong
    # REGRESSION_CASES thay vì viết lại, để không lệch với tên hiển thị ở tab Regression.
    tc_labels = {tc["id"]: tc["summary"] for tc in REGRESSION_CASES.get(slug, [])}
    rows = []
    for tc_id, fields in fields_by_tc.items():
        for field in fields:
            override_key = (tc_id, field["key"])
            is_overridden = override_key in current_overrides
            try:
                # Wrapped in try/except (not skipped when overridden) so "default_value" always
                # holds the REAL code-level default, never the override itself — needed since
                # the history dropdown shows an explicit "(mặc định)" option sourced from this
                # field.
                default_value = field["default"]()
            except HTTPException:
                default_value = "(chưa cấu hình OUTAPP_TICKET_TEST_USER_ID)"
            current_value = current_overrides.get(override_key, default_value)
            history = [
                value for value in tdovsvc.list_history(slug, tc_id, field["key"])
                if value != default_value
            ]
            rows.append({
                "tc_id": tc_id, "tc_label": tc_labels.get(tc_id, tc_id),
                "field_key": field["key"], "label": field["label"],
                "current_value": current_value, "default_value": default_value,
                "is_overridden": is_overridden, "history": history,
            })
    return rows

@router.get("/features/{slug}")
async def feature_detail(request: Request, slug: str, user: str = Depends(require_login)):
    feature = MAIN_FEATURES.get(slug)
    if not feature:
        flash(request, f"Không tìm thấy tính năng: {slug}", "error")
        return RedirectResponse(url="/kb", status_code=302)

    test_data_guide = TEST_DATA_GUIDE.get(slug, [])
    if slug == "user-query":
        # Cùng ẩn TC-18/19 khỏi bảng "Điều kiện tham chiếu cho QE" ở tab Data Test — xem
        # USER_QUERY_HIDDEN_TCS.
        test_data_guide = [row for row in test_data_guide if row["tc_id"] not in USER_QUERY_HIDDEN_TCS]
    try:
        test_data_factory = tdfsvc.schema_for(slug, test_data_guide)
    except tdfsvc.TestDataFactoryError:
        test_data_factory = None
    test_data_packs = tdfsvc.list_packs(slug) if test_data_factory else []
    selected_pack_id = request.query_params.get("pack", "").strip()
    selected_test_data_pack = (
        tdfsvc.get_pack(slug, selected_pack_id)
        if selected_pack_id and test_data_factory else None
    )
    initial_tab = request.query_params.get("tab", "regression")
    if initial_tab not in {"knowledge", "test", "datatest", "testdesign", "regression"}:
        initial_tab = "regression"
    # "Update Data" đã gộp vào tab Automation Test (khối "⚙️ Dữ liệu test" thu gọn, 2026-10-05) —
    # link cũ ?tab=datatest (vd redirect sau khi tạo data pack) mở tab Automation Test với khối đó
    # mở sẵn.
    open_test_data = initial_tab == "datatest" or bool(selected_pack_id)
    if initial_tab == "datatest":
        initial_tab = "regression"

    doc_path = feature.get("doc_path")
    if doc_path:
        doc_sections = docsvc.load_curated_doc(doc_path)
        knowledge_html = markdown.markdown(doc_sections.get("Knowledge", ""), extensions=MD_EXTENSIONS)
        test_html = markdown.markdown(doc_sections.get("Test", ""), extensions=MD_EXTENSIONS)
        regression_checklist_title, regression_md = _split_regression_checklist(
            doc_sections.get("Regression test", ""))
        regression_html = markdown.markdown(regression_md, extensions=MD_EXTENSIONS)
        sources_md = doc_sections.get("Nguồn tài liệu", "")
        sources_html = markdown.markdown(sources_md, extensions=MD_EXTENSIONS)
        test_design_md = docsvc.load_test_design(doc_path)
        test_design_html = (
            markdown.markdown(test_design_md, extensions=MD_EXTENSIONS) if test_design_md else None
        )
        test_design_stats = _test_design_stats(slug)
        staleness = _check_staleness(slug, doc_path, sources_md)
        # "Tôi hiểu rồi" chỉ ẩn banner cho session hiện tại (request.session, cookie ký riêng
        # từng trình duyệt) — KHÔNG sửa kết quả _check_staleness()/cache dùng chung, nên session
        # MỚI (đăng nhập lại/trình duyệt khác) vẫn thấy lại cảnh báo nếu file doc vẫn chưa được
        # cập nhật, đúng yêu cầu người vận hành.
        if staleness and request.session.get("dismissed_staleness", {}).get(slug):
            staleness = None
        grouped_regression_cases = _grouped_regression_cases(slug)
        test_data_override_rows = _build_test_data_override_rows(slug)
        if initial_tab == "testdesign" and not test_design_html:
            initial_tab = "regression"  # tab Test Design bị ẩn khi feature chưa có test design
        return render(request, "feature_detail.html", section="kb", slug=slug, feature=feature,
                      curated=True, knowledge_html=knowledge_html, test_html=test_html,
                      regression_html=regression_html,
                      regression_checklist_title=regression_checklist_title,
                      sources_html=sources_html,
                      test_design_html=test_design_html,
                      regression_cases=grouped_regression_cases,
                      regression_groups=_distinct_regression_groups(grouped_regression_cases),
                      test_data_guide=test_data_guide,
                      test_data_factory=test_data_factory,
                      test_data_packs=test_data_packs,
                      test_data_override_rows=test_data_override_rows,
                      tc_override_slugs=set(TC_OVERRIDE_FIELDS_BY_SLUG),
                      grpc_created_user_id=(
                          request.session.get("user_query_grpc_user_id") if slug == "user-query" else None
                      ),
                      selected_test_data_pack=selected_test_data_pack,
                      initial_tab=initial_tab, open_test_data=open_test_data,
                      staleness=staleness,
                      test_design_stats=test_design_stats,
                      regression_bugs=_safe(lambda: rbsvc.bugs_for(slug), f"regression bugs {slug}") or {},
                      jira_url=jsvc.JIRA_URL, regression_bug_story=REGRESSION_BUG_STORY)

    keywords = " ".join(csvc.extract_keywords(feature["query"])) or feature["query"]
    try:
        hits = csvc.search_pages(keywords, limit=3)
    except csvc.ConfluenceError:
        hits = []
    sections_html = []
    for h in hits:
        try:
            page = csvc.get_page_text(h["id"])
        except csvc.ConfluenceError:
            continue
        sections_html.append({
            "title": page["title"],
            "url": page["url"],
            "body_html": markdown.markdown(page["text"], extensions=MD_EXTENSIONS),
        })
    return render(request, "feature_detail.html", section="kb", slug=slug,
                  feature=feature, curated=False, sections=sections_html,
                  test_data_factory=test_data_factory,
                  test_data_packs=test_data_packs,
                  selected_test_data_pack=selected_test_data_pack,
                  tc_override_slugs=set(TC_OVERRIDE_FIELDS_BY_SLUG),
                  initial_tab=initial_tab, open_test_data=open_test_data)

def _test_design_stats(slug):
    """Số liệu đầu tab Test Design (service_test_design.design_stats) + số case "Đã duyệt" đã có
    handler chạy thật cho feature dựng regression từ test design. None nếu chưa có file / lỗi đọc."""
    path = _test_design_file(slug)
    if path is None:
        return None
    stats = _safe(lambda: tdsvc.design_stats(path), f"test design stats {slug}")
    if stats is None:
        return None
    stats["automated"] = None
    if slug in TEST_DESIGN_REGRESSION:
        approved = {c["id"] for c in tdsvc.approved_testcases(path)}
        stats["automated"] = len(approved & set(TEST_DESIGN_REGRESSION[slug]["module"].HANDLERS))
    return stats

@router.get("/features/{slug}/test-design.json")
async def test_design_json(request: Request, slug: str, user: str = Depends(require_login)):
    """Nội dung tab Test Design dạng block (heading/prose/table) + hash phiên bản, cho chế độ
    chỉnh sửa trực tiếp trên bảng — xem service_test_design.py."""
    path = _test_design_file(slug)
    if not path:
        return JSONResponse({"error": "Tính năng này chưa có file test design."}, status_code=404)
    return JSONResponse(tdsvc.load(path))

@router.post("/features/{slug}/test-design/save")
async def test_design_save(request: Request, slug: str, user: str = Depends(require_login)):
    """Lưu nội dung đã sửa ở tab Test Design về file trong repo (file là nguồn chính, Claude Doc
    chỉ dùng để duyệt). 409 nếu file đã bị sửa ở nơi khác, 400 nếu dữ liệu đổi cấu trúc file."""
    path = _test_design_file(slug)
    if not path:
        return JSONResponse({"error": "Tính năng này chưa có file test design."}, status_code=404)
    try:
        body = await request.json()
    except Exception:
        return JSONResponse({"error": "Dữ liệu gửi lên không phải JSON hợp lệ."}, status_code=400)
    if not isinstance(body, dict):
        return JSONResponse({"error": "Dữ liệu gửi lên không hợp lệ."}, status_code=400)
    try:
        new_hash = tdsvc.save(path, body.get("blocks"), body.get("hash"), user)
    except tdsvc.ConflictError as e:
        return JSONResponse({"error": str(e)}, status_code=409)
    except tdsvc.InvalidEdit as e:
        return JSONResponse({"error": str(e)}, status_code=400)
    return JSONResponse({"ok": True, "hash": new_hash})

@router.post("/features/{slug}/dismiss-staleness")
async def feature_dismiss_staleness(request: Request, slug: str, user: str = Depends(require_login)):
    """Ẩn banner "Nội dung có thể đã lỗi thời" cho ĐÚNG session hiện tại (cookie), không sửa gì
    ở _check_staleness()/_staleness_cache — session mới (đăng nhập lại, trình duyệt khác) vẫn
    thấy lại cảnh báo nếu file doc thật sự chưa được cập nhật so với Confluence."""
    dismissed = request.session.get("dismissed_staleness", {})
    dismissed[slug] = True
    request.session["dismissed_staleness"] = dismissed
    return {"ok": True}

@router.post("/features/{slug}/test-data")
async def feature_create_test_data_pack(
    request: Request,
    slug: str,
    user: str = Depends(require_login),
):
    feature = MAIN_FEATURES.get(slug)
    if not feature:
        raise HTTPException(status_code=404, detail="Feature không tồn tại.")
    form = await request.form()
    guide = TEST_DATA_GUIDE.get(slug, [])
    try:
        schema = tdfsvc.schema_for(slug, guide)
        raw_params = {
            field["key"]: form.get(f"param_{field['key']}", "")
            for field in schema["fields"]
        }
        pack = await asyncio.to_thread(
            tdfsvc.create_pack,
            slug,
            guide,
            str(form.get("scenario_id") or ""),
            str(form.get("environment") or "qc"),
            int(str(form.get("ttl_hours") or "24")),
            raw_params,
            user,
        )
        flash(
            request,
            f"Đã tạo test data pack {pack['pack_id']}. QE cần xác minh trước khi sử dụng.",
        )
        query = urlencode({
            "tab": "datatest",
            "pack": pack["pack_id"],
        })
    except (ValueError, tdfsvc.TestDataFactoryError) as exc:
        flash(request, f"Không thể tạo test data pack: {exc}", "error")
        query = urlencode({"tab": "datatest"})
    return RedirectResponse(
        url=f"/features/{slug}?{query}",
        status_code=303,
    )

@router.post("/features/{slug}/test-data/{pack_id}/verify")
async def feature_verify_test_data_pack(
    request: Request,
    slug: str,
    pack_id: str,
    user: str = Depends(require_login),
):
    if slug not in MAIN_FEATURES:
        raise HTTPException(status_code=404, detail="Feature không tồn tại.")
    try:
        pack = await asyncio.to_thread(
            tdfsvc.mark_verified,
            slug,
            pack_id,
            user,
        )
        flash(request, f"Đã ghi nhận QE xác minh data pack {pack_id}.")
    except tdfsvc.TestDataFactoryError as exc:
        flash(request, f"Không thể xác minh data pack: {exc}", "error")
        pack = {"pack_id": pack_id}
    return RedirectResponse(
        url=(
            f"/features/{slug}?"
            + urlencode({"tab": "datatest", "pack": pack["pack_id"]})
        ),
        status_code=303,
    )

@router.post("/features/{slug}/test-data-override/save")
async def test_data_override_save(
    slug: str, tc_id: str = Form(...), field_key: str = Form(...),
    value: str = Form(...), user: str = Depends(require_login),
):
    fields = TC_OVERRIDE_FIELDS_BY_SLUG.get(slug, {}).get(tc_id, [])
    if field_key not in {f["key"] for f in fields}:
        raise HTTPException(status_code=400, detail=f"Field '{field_key}' không hợp lệ cho {tc_id}.")
    try:
        tdovsvc.set_override(slug, tc_id, field_key, value, user)
    except tdovsvc.TestDataOverrideError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return {"value": tdovsvc.get_current_value(slug, tc_id, field_key, value)}

@router.post("/features/{slug}/test-data-override/reset")
async def test_data_override_reset(
    slug: str, tc_id: str = Form(...), field_key: str = Form(...),
    user: str = Depends(require_login),
):
    fields = TC_OVERRIDE_FIELDS_BY_SLUG.get(slug, {}).get(tc_id, [])
    field = next((f for f in fields if f["key"] == field_key), None)
    if field is None:
        raise HTTPException(status_code=400, detail=f"Field '{field_key}' không hợp lệ cho {tc_id}.")
    try:
        tdovsvc.reset_to_default(slug, tc_id, field_key)
    except tdovsvc.TestDataOverrideError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return {"value": field["default"]()}

# ── TC-01..TC-07 (7 request type của Out-App Ticket) — case regression chạy thật, 2 chế độ ──
#
# "api": gọi thẳng REST API owl-out-app-ticket-core (service_outapp.py) — nhanh, không cửa
#        sổ, cần OUTAPP_TICKET_CORE_URL/BFF_URL/SESSION_TOKEN trong .env. CHƯA verify với hệ
#        thống thật, và chỉ hỗ trợ ① (không tự submit chứng từ được — không có browser tab).
# "browser": mở 1 cửa sổ Chromium thật (headed, browser_outapp.py) điều khiển CS Tool y hệt
#        user thật — chậm hơn nhưng nhìn thấy trực tiếp. CHỈ TC-01 (Xác minh chính chủ) đã
#        verify end-to-end thật (2026-07-29) cả 3 nút ①②③ liên tiếp thành công tới "Hoàn thành".
#        TC-02..TC-07 dùng CHUNG code với TC-01 (create_ticket()/submit_documents()/
#        approve_ticket() trong browser_outapp.py đều nhận request_type/bank_source_label/
#        expected_final_status tham số qua OUTAPP_TC_CONFIG dưới đây) nhưng CHƯA chạy thật lần
#        nào — coi là khung sườn, cần chạy live qua UI rồi sửa lại OUTAPP_TC_CONFIG/selector
#        theo DOM/hành vi thật của từng loại (xem docs/features/outapp_ticket.md để biết loại
#        nào đã có mô tả flow, loại nào chưa).
#
# Tên field JSON / status code trong service_outapp.py là suy đoán hợp lý từ tài liệu
# Confluence, CHƯA verify với response thật — cần chỉnh lại sau lần gọi thật đầu tiên.
OUTAPP_STATUS_PENDING = "PENDING"   # "Chờ xử lý"

OUTAPP_STATUS_DONE = "DONE"         # "Hoàn thành"

# ticket_id -> user_id của user MỚI do outapp_fixture tạo ở bước ① — ② Submit chứng từ và ③ Duyệt
# chỉ nhận ticket_id từ trình duyệt nên tra ngược user từ đây; không có (server restart giữa
# chừng, ticket tạo tay) thì rơi về OUTAPP_TICKET_TEST_USER_ID dùng chung như trước.
_OUTAPP_TICKET_USERS_FILE = Path(__file__).resolve().parent / ".data" / "outapp_ticket_users.json"

def _outapp_remember_ticket_user(ticket_id, user_id):
    """Ghi ra file (không chỉ trong bộ nhớ) để ② ③ vẫn tìm đúng user sau khi restart server."""
    try:
        data = json.loads(_OUTAPP_TICKET_USERS_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        data = {}
    data[str(ticket_id)] = str(user_id)
    _OUTAPP_TICKET_USERS_FILE.parent.mkdir(parents=True, exist_ok=True)
    tmp = _OUTAPP_TICKET_USERS_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, _OUTAPP_TICKET_USERS_FILE)

def _outapp_user_for(ticket_id):
    try:
        found = json.loads(_OUTAPP_TICKET_USERS_FILE.read_text(encoding="utf-8")).get(str(ticket_id))
    except (OSError, ValueError):
        found = None
    return found or _require_test_user_id()

def _require_outapp_tc_config(tc_id):
    cfg = OUTAPP_TC_CONFIG.get(tc_id)
    if cfg is None:
        raise HTTPException(status_code=404, detail=f"Không có cấu hình automation cho {tc_id}")
    return cfg

# Text cố định cho 2 action browser_userquery.create_account_request() tự chạy quanh TC-04 (xem
# "lock_before_create"/"unlock_after_approve" ở OUTAPP_TC_CONFIG) — tách hằng số để dễ chỉnh sửa
# nếu cần thêm ngữ cảnh, không lặp lại chuỗi literal ở 2 route bên dưới.
OUTAPP_LOCK_ACCOUNT_DESCRIPTION = ("Test tự động - CE Agent regression: khoá tài khoản trước khi "
                                   "test Mở khoá tài khoản (TC-04)")

OUTAPP_UNLOCK_ACCOUNT_DESCRIPTION = ("Test tự động - CE Agent regression: mở khoá lại tài khoản "
                                     "dùng chung sau khi chạy xong TC-04")

# TC-01/02/03 có step "create" tách riêng theo checkpoint thật của _do_create(); TC-04/07/12
# chỉ có 1 dòng "create" trong REGRESSION_CASES nên gộp cả 5 checkpoint thành 1 chuỗi.
_OUTAPP_CREATE_MULTI_STEP_TCS = {"TC-01", "TC-02", "TC-03"}

_OUTAPP_CREATE_CHECKPOINT_ORDER = ("login", "navigate", "fill", "submit_api", "open_hash_link")

def _outapp_create_steps(tc_id, result, lock_note=None):
    checkpoints = result.get("checkpoints") or {}
    if tc_id in _OUTAPP_CREATE_MULTI_STEP_TCS:
        return {
            key: {"status": "pass", "actual": checkpoints.get(key, "Không có dữ liệu checkpoint")}
            for key in _OUTAPP_CREATE_CHECKPOINT_ORDER
        }
    combined = " → ".join(
        checkpoints.get(key, "?") for key in _OUTAPP_CREATE_CHECKPOINT_ORDER
    )
    if lock_note:
        combined = f"{lock_note} → {combined}"
    return {"create": {"status": "pass", "actual": combined}}

@router.post("/features/outapp-ticket/regression/{tc_id}/create")
async def outapp_regression_create(tc_id: str, mode: str = Form("browser"), user: str = Depends(require_login)):
    return await _recorded_run("outapp-ticket", tc_id, user, lambda: _outapp_regression_create_impl(tc_id, mode, user),
                               step_label="① Tạo ticket:", final=False)

async def _outapp_regression_create_impl(tc_id: str, mode: str, user: str):
    cfg = _require_outapp_tc_config(tc_id)
    fresh_user = None
    if outapp_fixture.enabled() and not (cfg.get("user_profile") or {}).get("shared_user"):
        # User MỚI với điều kiện đầu (KYC 3 + NFC + nhiều bank + số dư > 200.000) cho mỗi lần
        # chạy ① — không dùng account dùng chung. Lỗi chuẩn bị báo rõ bước và user_id đã tạo.
        try:
            make_user = outapp_fixture.get_or_create_user if cfg.get("reuse_user") else outapp_fixture.create_user
            fresh_user = await asyncio.to_thread(
                functools.partial(make_user, cfg.get("user_profile"), topup=cfg.get("topup_on_reuse", 0))
                if cfg.get("reuse_user") else functools.partial(make_user, cfg.get("user_profile")))
        except tfx.FixtureError as e:
            raise HTTPException(status_code=400, detail=str(e))
        test_user_id = fresh_user["user_id"]
    else:
        test_user_id = _require_test_user_id()
    if mode == "api":
        try:
            result = await asyncio.to_thread(
                osvc.create_ticket, test_user_id, cfg["request_type_enum"],
            )
        except osvc.OutAppTicketError as e:
            raise HTTPException(status_code=400, detail=str(e))
        api_ticket_id = result.get("ticketId") or result.get("id")
        if fresh_user and api_ticket_id:
            _outapp_remember_ticket_user(api_ticket_id, test_user_id)
        return {
            "ticket_id": api_ticket_id,
            "hash_link": result.get("hashLink") or result.get("link"),
            "detail_url": f"{bosvc.OUTAPP_TICKET_CS_URL}/{api_ticket_id}" if api_ticket_id else None,
            "status": result.get("status"),
            "user_id": test_user_id,
        }
    lock_note = None
    if cfg.get("lock_before_create"):
        # TC-04 cần account THẬT SỰ đang bị khoá để verify hết được flow "Mở khóa tài khoản" —
        # xem ghi chú ở OUTAPP_TC_CONFIG["TC-04"]. Khoá qua trang Thông tin tài khoản TRƯỚC khi
        # tạo ticket — nếu bước này lỗi thì dừng luôn, không tạo ticket trên 1 account chưa chắc
        # đã bị khoá thật.
        try:
            await buqsvc.create_account_request(
                test_user_id, "Khóa tài khoản", OUTAPP_LOCK_ACCOUNT_DESCRIPTION,
                reason=buqsvc.DEFAULT_LOCK_REASON,
            )
        except buqsvc.BrowserUserQueryError as e:
            raise HTTPException(
                status_code=400,
                detail=f"Không khoá được tài khoản trước khi tạo ticket Mở khoá tài khoản: {e}",
            )
        lock_note = "Đã khoá tài khoản thành công trước khi tạo ticket"
    try:
        result = await bosvc.create_ticket(test_user_id, request_type=cfg["request_type_label"])
    except bosvc.BrowserOutAppError as e:
        raise HTTPException(status_code=400, detail=str(e))
    if fresh_user and result.get("ticket_id"):
        _outapp_remember_ticket_user(result["ticket_id"], test_user_id)
    result["user_id"] = test_user_id
    result["steps"] = _outapp_create_steps(tc_id, result, lock_note=lock_note)
    if fresh_user:
        result["fresh_user"] = fresh_user["description"]
    return result

def _outapp_stage_text(stage):
    uploads = stage.get("uploads") or []
    detail = ", ".join(f"{'✅' if u.get('ok') else '❌'} {u.get('label')}" for u in uploads)
    return (
        f"{stage.get('stage')}: {stage.get('slots_set')}/{stage.get('slots_found')} ảnh set — "
        f"{detail}"
    )

def _outapp_stage_ok(stage):
    uploads = stage.get("uploads") or []
    return bool(uploads) and all(u.get("ok") for u in uploads)

# Số stage THẬT ổn định đã quan sát được cho TC-01/02 (2: "Xác minh nguồn gốc số dư Ví" rồi
# CCCD/chân dung) và TC-03 (1: không có bước "Xác minh nguồn gốc", vào thẳng 4 ảnh) — nhưng số
# giai đoạn nói chung KHÔNG cố định (phụ thuộc điều kiện thật của user), nên nếu số stage thật
# khác kỳ vọng này, _outapp_submit_steps() tự rơi về nhánh gộp 1 key thay vì cố ép vào
# submit_1/submit_2/submit_final và lỗi index.
_OUTAPP_SUBMIT_EXPECTED_STAGES = {"TC-01": 2, "TC-02": 2, "TC-03": 1}

def _outapp_liquidation_cfg(cfg):
    """Thông tin màn cuối "Thanh lý số dư" (phương án + ngân hàng + tài khoản) của TC, hoặc None."""
    if "liquidate_option" not in cfg:
        return None
    return {"option": cfg["liquidate_option"], "bank": cfg.get("liquidate_bank"),
            "full_name": cfg.get("liquidate_full_name"), "account_no": cfg.get("liquidate_account_no"),
            "name_differs": cfg.get("liquidate_name_differs", False), "phone": cfg.get("liquidate_phone")}

def _outapp_ui_expect_checks(tc_id, stages):
    """Đối chiếu UI màn upload với kỳ vọng theo điều kiện user của TC (OUTAPP_TC_CONFIG[tc]
    ["ui_expect"]): bank_frames (số khung ảnh bank; 0 = không có section bank), device_field
    (True/False/None=không kiểm), id_and_selfie (True = có ô 2 mặt giấy tờ + ảnh chân dung).
    Trả list (tên, mong đợi, thực tế, ok)."""
    expect = (OUTAPP_TC_CONFIG.get(tc_id) or {}).get("ui_expect")
    if not expect:
        return []
    uis = [(st, st.get("ui") or {}) for st in stages]
    checks = []
    if "bank_frames" in expect:
        want = expect["bank_frames"]
        bank = next((st for st, ui in uis if ui.get("bank_section")), None)
        got = bank["slots_found"] if bank else 0
        checks.append(("Số khung upload ảnh Bank", str(want), str(got), got == want))
    if expect.get("device_field") is not None:
        want = expect["device_field"]
        got = any(ui.get("device_field") for _, ui in uis)
        checks.append(("Ô Thiết bị từng giao dịch hoặc đăng nhập", "có" if want else "không có",
                       "có" if got else "không có", got == want))
    if expect.get("id_and_selfie"):
        got = any(ui.get("id_section") and ui.get("selfie_section") for _, ui in uis)
        checks.append(("Ô hình chụp 2 mặt giấy tờ tùy thân và hình chân dung", "có",
                       "có" if got else "không có", got))
    return checks

def _outapp_submit_steps(tc_id, result):
    steps = _outapp_submit_steps_core(tc_id, result)
    liq = result.get("liquidation")
    if liq:
        ok = bool(liq.get("success_screen"))
        key = "submit_final" if "submit_final" in steps else next(iter(steps))
        steps[key] = {
            "status": "pass" if steps[key]["status"] == "pass" and ok else "fail",
            "actual": (f"{steps[key]['actual']} | Thanh lý: {liq.get('option')} → {liq.get('bank')}, "
                       f"STK {liq.get('account_no')}, chủ TK {liq.get('full_name')} "
                       + ("→ ✅ Bổ sung thông tin thành công" if ok else "→ ❌ không thấy màn thành công")),
        }
    checks = _outapp_ui_expect_checks(tc_id, result.get("stages") or [])
    if checks:
        text = " | ".join(
            f"{'✅' if ok else '❌'} {name}: {got}" + ("" if ok else f" (mong đợi: {want})")
            for name, want, got, ok in checks)
        all_ok = all(ok for *_, ok in checks)
        last = "submit_final" if "submit_final" in steps else next(iter(steps))
        steps[last] = {
            "status": "pass" if steps[last]["status"] == "pass" and all_ok else "fail",
            "actual": f"{steps[last]['actual']} | UI: {text}",
        }
        result["ui_checks"] = [{"check": n, "expected": w, "actual": g, "ok": ok} for n, w, g, ok in checks]
    return steps

def _outapp_submit_steps_core(tc_id, result):
    stages = result.get("stages") or []
    final_status = result.get("final_status")
    search_error = result.get("search_error")
    final_actual = (
        f"Lỗi khi tìm lại ticket để verify status cuối: {search_error}" if search_error
        else f"Ticket chuyển status: {final_status}"
    )
    final_ok = (not search_error) and final_status == "Chờ xử lý"

    expected_n = _OUTAPP_SUBMIT_EXPECTED_STAGES.get(tc_id)
    if expected_n is not None and len(stages) == expected_n:
        steps = {
            f"submit_{i + 1}": {
                "status": "pass" if _outapp_stage_ok(stages[i]) else "fail",
                "actual": _outapp_stage_text(stages[i]),
            }
            for i in range(expected_n)
        }
        steps["submit_final"] = {"status": "pass" if final_ok else "fail", "actual": final_actual}
        return steps

    combined = "; ".join(_outapp_stage_text(s) for s in stages) + f" | {final_actual}"
    all_ok = all(_outapp_stage_ok(s) for s in stages) and final_ok
    # TC-01/02/03's test_steps rows are keyed submit_1/submit_2/submit_final (no row keyed
    # literally "submit") — if the real stage count doesn't match _OUTAPP_SUBMIT_EXPECTED_STAGES
    # for these 3, falling back to a "submit" key would match 0 rows and leave the whole group
    # stuck on "pending" forever. Anchor to submit_final (always present for these 3) instead, so
    # at least 1 row shows the real combined result. TC-04/07/12/13/14 (expected_n is None) keep
    # the original "submit" key, which does match their only row.
    fallback_key = "submit_final" if expected_n is not None else "submit"
    return {fallback_key: {"status": "pass" if all_ok else "fail", "actual": combined}}

@router.post("/features/outapp-ticket/regression/{tc_id}/submit-documents")
async def outapp_regression_submit_documents(tc_id: str, ticket_id: str = Form(...), mode: str = Form("browser"),
                                              user: str = Depends(require_login)):
    return await _recorded_run("outapp-ticket", tc_id, user, lambda: _outapp_regression_submit_documents_impl(tc_id, ticket_id, mode, user),
                               step_label="② Submit chứng từ:", final=False)

async def _outapp_regression_submit_documents_impl(tc_id: str, ticket_id: str, mode: str,
                                              user: str):
    cfg = _require_outapp_tc_config(tc_id)
    if mode == "api":
        raise HTTPException(status_code=400,
                             detail="Chưa hỗ trợ tự động submit chứng từ ở mode Gọi API — chỉ "
                                    "browser mode có tab thật để thao tác upload ảnh.")
    test_user_id = _outapp_user_for(ticket_id)
    try:
        result = await bosvc.submit_documents(ticket_id, user_id=test_user_id,
                                               bank_source_label=cfg["bank_source_label"],
                                               extra_fields=cfg.get("extra_fields"),
                                               bank_binding_evidence_choice=cfg.get("bank_binding_evidence_choice", "Có"),
                                               liquidation=_outapp_liquidation_cfg(cfg))
    except bosvc.BrowserOutAppError as e:
        raise HTTPException(status_code=400, detail=str(e))
    result["steps"] = _outapp_submit_steps(tc_id, result)
    return result

def _outapp_reject_steps(result):
    old, new = result.get("old_ticket") or {}, result.get("new_ticket")
    verify_ok = bool(result.get("rejected"))
    verify_actual = (f"Lý do: {result.get('reason')} | Trạng thái ticket cũ {old.get('id')} sau khi từ chối: "
                     f"{result.get('status')}")
    if new is None:
        final_ok, final_actual = False, "Không thấy ticket mới nào ở trạng thái 'Tạo mới' của user sau khi từ chối"
    else:
        diffs = result.get("diffs") or []
        count = result.get("new_ticket_count")
        final_ok = not diffs and count == 1
        final_actual = (f"Ticket mới {new.get('id')} trạng thái Tạo mới (hash_link {new.get('hash_link')}); "
                        + ("thông tin giống ticket cũ " + ", ".join(OUTAPP_REJECT_FIELDS) if not diffs else
                           "KHÁC ticket cũ: " + "; ".join(f"{d['field']}: {d['old']} → {d['new']}" for d in diffs))
                        + ("" if count == 1 else f" | có {count} ticket mới (kỳ vọng đúng 1)"))
    return {"verify": {"status": "pass" if verify_ok else "fail", "actual": verify_actual},
            "final": {"status": "pass" if final_ok else "fail", "actual": final_actual}}

OUTAPP_REJECT_FIELDS = bosvc.REJECT_COMPARE_FIELDS

def _outapp_update_link_steps(result):
    verify_ok = bool(result.get("waiting_customer"))
    rows = result.get("link_update_rows") or []
    final_ok = bool(result.get("link_update_created"))
    up = result.get("update_submit")
    if up is None:
        update_step = {"status": "fail", "actual": "Không mở được link cập nhật để nộp ảnh (không đọc được URL từ Lịch sử)"}
    else:
        stage_text = "; ".join(
            f"{st.get('stage')}: {st.get('slots_set')}/{st.get('slots_found')} ảnh"
            + (" — " + ", ".join(f"{'✅' if u.get('ok') else '❌'} {u.get('label')}" for u in st.get("uploads", []))
               if st.get("uploads") else " (chỉ điền thông tin)")
            for st in up.get("stages", [])) or "không có giai đoạn nào"
        screen = (f"✅ {up.get('success_text')}" if up.get("success_screen")
                  else "❌ không thấy màn 'Bổ sung thông tin thành công'")
        want = result.get("expected_update_slots")
        got = sum(st.get("slots_found") or 0 for st in up.get("stages", []))
        slots_ok = want is None or got == want
        slots_text = "" if want is None else f" | Số ảnh cần nộp: {got} ({'✅' if slots_ok else '❌ mong đợi ' + str(want)})"
        update_step = {"status": "pass" if up.get("submitted_ok") and slots_ok else "fail",
                       "actual": f"{up.get('url')} | {stage_text}{slots_text} | {screen}"}
    return {
        "update": update_step,
        "verify": {"status": "pass" if verify_ok else "fail",
                   "actual": f"Trạng thái ticket sau khi bấm 'Chờ khách hàng': {result.get('status')}"},
        "final": {"status": "pass" if final_ok else "fail",
                  "actual": (f"Nhóm thông tin đã chọn: {result.get('chosen_group')} | "
                             f"Lý do đã chọn (ngẫu nhiên): {result.get('chosen_reason') or '(không có lý do)'} | "
                             + (f"Lịch sử có: {rows[0][:200]}" if rows else
                                "Lịch sử KHÔNG có dòng 'Link update'"))},
    }

def _outapp_approve_steps(tc_id, result):
    vba = result.get("verified_before_approve") or {}
    verify_actual = (
        f"Loại yêu cầu: {vba.get('request_type')}, Trạng thái trước duyệt: {vba.get('status_before')}, "
        f"có chứng từ: {vba.get('has_documents')}, bình luận đã lưu: {result.get('comment_posted')}"
    )
    verify_ok = bool(vba) and bool(result.get("comment_posted"))
    final_actual = f"Trạng thái sau khi duyệt: {result.get('status')}"
    if result.get("restore_warning"):
        final_actual += f" | {result['restore_warning']}"
    final_ok = bool(result.get("passed"))

    if tc_id == "TC-07":
        return {"approve": {
            "status": "pass" if verify_ok and final_ok else "fail",
            "actual": f"{verify_actual} | {final_actual}",
        }}
    return {
        "verify": {"status": "pass" if verify_ok else "fail", "actual": verify_actual},
        "final": {"status": "pass" if final_ok else "fail", "actual": final_actual},
    }

@router.post("/features/outapp-ticket/regression/{tc_id}/check-and-approve")
async def outapp_regression_check_and_approve(tc_id: str, ticket_id: str = Form(...), mode: str = Form("browser"),
                                               user: str = Depends(require_login)):
    return await _recorded_run("outapp-ticket", tc_id, user, lambda: _outapp_regression_check_and_approve_impl(tc_id, ticket_id, mode, user),
                               step_label="③ Duyệt:", final=True)

async def _outapp_regression_check_and_approve_impl(tc_id: str, ticket_id: str, mode: str,
                                               user: str):
    cfg = _require_outapp_tc_config(tc_id)
    if mode == "api":
        try:
            detail = await asyncio.to_thread(osvc.get_detail, ticket_id)
        except osvc.OutAppTicketError as e:
            raise HTTPException(status_code=400, detail=str(e))

        status = detail.get("status")
        if status != OUTAPP_STATUS_PENDING:
            return {"passed": False, "status": status,
                    "detail": f"Ticket chưa ở trạng thái Chờ xử lý (hiện tại: {status}) — "
                              f"có thể user chưa hoàn tất submit chứng từ qua hash link (mode api "
                              f"không tự submit được — dùng mode browser với nút ②)."}

        try:
            await asyncio.to_thread(osvc.approve_ticket, ticket_id)
            final = await asyncio.to_thread(osvc.get_detail, ticket_id)
        except osvc.OutAppTicketError as e:
            raise HTTPException(status_code=400, detail=str(e))

        final_status = final.get("status")
        passed = final_status == OUTAPP_STATUS_DONE
        return {"passed": passed, "status": final_status, "detail": f"Trạng thái cuối: {final_status}"}

    test_user_id = _outapp_user_for(ticket_id)
    if cfg.get("final_action") == "wait_customer_update_link":
        try:
            result = await bosvc.wait_customer_and_create_update_link(
                ticket_id, user_id=test_user_id, expected_request_type=cfg["request_type_label"],
                update_group=cfg.get("update_group"))
        except bosvc.BrowserOutAppError as e:
            raise HTTPException(status_code=400, detail=str(e))
        result["expected_update_slots"] = cfg.get("update_slots")
        result["steps"] = _outapp_update_link_steps(result)
        up = result.get("update_submit") or {}
        result["passed"] = bool(result["waiting_customer"] and result["link_update_created"]
                                and result["steps"]["update"]["status"] == "pass")
        return result
    if cfg.get("final_action") == "reject":
        try:
            result = await bosvc.reject_ticket(ticket_id, user_id=test_user_id,
                                               reason=cfg["reject_reason"],
                                               expected_request_type=cfg["request_type_label"])
        except bosvc.BrowserOutAppError as e:
            raise HTTPException(status_code=400, detail=str(e))
        result["steps"] = _outapp_reject_steps(result)
        result["passed"] = bool(result["rejected"] and result["same_info"] and result["new_ticket_count"] == 1)
        return result
    try:
        result = await bosvc.approve_ticket(ticket_id, user_id=test_user_id,
                                             expected_request_type=cfg["request_type_label"],
                                             expected_final_status=cfg["expected_final_status"],
                                             settle_seconds=cfg.get("approve_settle_seconds", 0))
        approve_error = None
    except bosvc.BrowserOutAppError as e:
        result = None
        approve_error = str(e)

    unlock_warning = None
    if cfg.get("unlock_after_approve"):
        # OUTAPP_TICKET_TEST_USER_ID dùng chung cho mọi TC khác — LUÔN trả về trạng thái hoạt
        # động sau TC-04 bất kể ③ ở trên pass hay fail, để không kẹt các TC khác chạy sau. Lỗi ở
        # bước này KHÔNG được che mất kết quả approve gốc — chỉ đính kèm cảnh báo.
        try:
            await buqsvc.create_account_request(
                test_user_id, "Mở khóa tài khoản", OUTAPP_UNLOCK_ACCOUNT_DESCRIPTION,
            )
        except buqsvc.BrowserUserQueryError as e:
            unlock_warning = (
                f"Đã thử tạo lại yêu cầu 'Mở khóa tài khoản' để trả account dùng chung về trạng "
                f"thái hoạt động NHƯNG THẤT BẠI: {e} — cần vào CS Tool mở khoá tay trước khi chạy "
                f"các TC khác."
            )

    if approve_error is not None:
        detail = approve_error if not unlock_warning else f"{approve_error} | {unlock_warning}"
        raise HTTPException(status_code=400, detail=detail)
    if unlock_warning:
        result["restore_warning"] = unlock_warning
    result["steps"] = _outapp_approve_steps(tc_id, result)
    if cfg.get("recovery_approve") and result.get("passed"):
        try:
            rec = await bosvc.approve_liquidation_recovery(ticket_id)
        except bosvc.BrowserOutAppError as e:
            raise HTTPException(status_code=400, detail=f"Duyệt ticket Thu hồi nối tiếp thất bại: {e}")
        result["recovery"] = {k: rec[k] for k in ("recovery_id", "approvals", "recovery_status", "final_status")}
        result["steps"]["approve"] = result["steps"].pop("final")  # "Chờ thanh lý số dư" sau Chấp thuận
        result["steps"].update({c["key"]: {"status": c["status"], "actual": c["actual"]} for c in rec["checks"]})
        result["passed"] = all(v["status"] == "pass" for v in result["steps"].values())
        result["status"] = rec["final_status"] or result.get("status")
    return result

async def _run_test_design_case(slug, tc_id, user):
    module = TEST_DESIGN_REGRESSION[slug]["module"]
    path = _test_design_file(slug)
    approved = {r["id"] for r in tdsvc.approved_testcases(path)} if path else set()
    if tc_id not in approved or tc_id not in module.HANDLERS:
        raise HTTPException(status_code=404, detail=f"{tc_id} chưa được duyệt hoặc chưa tự động hoá")
    result = await module.run_case(tc_id)
    await asyncio.to_thread(
        runsvc.record, slug, tc_id, result["started_at"], result["duration_s"],
        result["status"], result["actual"], user,
    )
    return {"checks": result["checks"], "duration_s": result["duration_s"],
            "steps": {"run": {"status": result["status"], "actual": result["actual"]}}}

# ── Freeze Balance (Phong tỏa số dư) — luồng 1 tác nhân (CS tự điền form), chỉ 1 hành động
# chính nên dùng route "run" chung thay vì tách ①②③ như Out-App Ticket. TC cũ (TC-01..05) dùng
# chung OUTAPP_TICKET_TEST_USER_ID (test user đã dùng cho Out-App Ticket) theo yêu cầu người vận
# hành; case TC-FB-xxx thì KHÔNG — chúng dùng user test do freeze_fixture.py tự tạo mỗi lần chạy.
@router.post("/features/freeze-balance/regression/{tc_id}/run")
async def freeze_balance_regression_run(tc_id: str, user: str = Depends(require_login)):
    if tc_id.startswith("TC-FB-"):
        return await _run_test_design_case("freeze-balance", tc_id, user)
    test_user_id = _require_test_user_id()

    if tc_id in FREEZE_BULK_TC_CONFIG:
        # Đính chính 2026-09-11: không còn tải template + tự điền qua openpyxl (luôn gặp lỗi
        # backend HTTP 500 "Failed to upload file") — bfsvc.create_bulk() giờ upload thẳng 1 file
        # test cố định (bfsvc.FREEZE_BULK_TEST_FILE) đã được người vận hành xác nhận test thật
        # thành công. Xem docstring bfsvc.create_bulk() cho chi tiết đầy đủ.
        try:
            bulk_result = await bfsvc.create_bulk()
        except bfsvc.BrowserFreezeError as e:
            raise HTTPException(status_code=400, detail=str(e))

        result = {
            "bulk_id": bulk_result.get("bulk_id"),
            "steps": {
                "select_file": {
                    "status": "pass" if bulk_result.get("upload_file_path") else "fail",
                    "actual": f"File dùng để upload: {bulk_result.get('upload_file_path')}",
                },
                "upload": {
                    "status": "pass",
                    "actual": f"Bulk Id: {bulk_result.get('bulk_id')}, response: "
                              f"{bulk_result.get('upload_response')}",
                },
            },
        }
        return result

    if tc_id in FREEZE_UNFREEZE_TC_CONFIG:
        cfg = FREEZE_UNFREEZE_TC_CONFIG[tc_id]
        try:
            create_result = await bfsvc.create_ticket(test_user_id, amount=cfg["amount"])
            request_id = ((create_result.get("response") or {}).get("blockade_dto") or {}).get("request_id")
            if not request_id:
                raise HTTPException(
                    status_code=400,
                    detail="Không lấy được request_id từ ticket vừa tạo để mở phong tỏa.",
                )
            unfreeze_result = await bfsvc.unfreeze_and_approve(request_id)
        except bfsvc.BrowserFreezeError as e:
            raise HTTPException(status_code=400, detail=str(e))

        # Shape response thật của unfreeze/approve (verify sống 2026-09-04) là envelope
        # return_code/return_message/data — KHÁC error_dto/blockade_dto của create_ticket() —
        # xem docstring bfsvc.unfreeze_and_approve() cho chi tiết 2 URL dễ nhầm.
        unfreeze_body = unfreeze_result.get("unfreeze_response") or {}
        approve_body = unfreeze_result.get("approve_response") or {}
        result = {
            "request_id": request_id,
            "steps": {
                "create": {
                    "status": "pass" if request_id else "fail",
                    "actual": f"Ticket phong tỏa tạo thành công, Request ID: {request_id}",
                },
                "unfreeze": {
                    "status": "pass" if unfreeze_body.get("return_code") == 1 else "fail",
                    "actual": f"Gọi API mở phong tỏa — return_code={unfreeze_body.get('return_code')}, "
                              f"return_message={unfreeze_body.get('return_message')}",
                },
                "approve": {
                    "status": "pass" if approve_body.get("return_code") == 1 else "fail",
                    "actual": f"Đã bấm 'Đồng ý' duyệt mở phong tỏa (cùng tài khoản, không đổi role) — "
                              f"return_code={approve_body.get('return_code')}, "
                              f"return_message={approve_body.get('return_message')}",
                },
            },
        }
        return result

    if tc_id in FREEZE_FILTER_TC_CONFIG:
        try:
            search_result = await bfsvc.search_and_export(test_user_id)
        except bfsvc.BrowserFreezeError as e:
            raise HTTPException(status_code=400, detail=str(e))

        result = {
            "steps": {
                "search": {
                    "status": "pass" if search_result.get("row_count", 0) > 0 else "fail",
                    "actual": f"Số dòng kết quả: {search_result.get('row_count')}",
                },
                "export": {
                    "status": "pass" if search_result.get("export_file_size", 0) > 0 else "fail",
                    "actual": f"Kích thước file export: {search_result.get('export_file_size')} bytes",
                },
            },
        }
        return result

    cfg = FREEZE_TC_CONFIG.get(tc_id)
    if cfg is None:
        raise HTTPException(status_code=404, detail=f"Không có cấu hình automation cho {tc_id}")
    values = _resolve_override_values("freeze-balance", tc_id)
    test_user_id = values.get("user_id") or _require_test_user_id()
    amount = values.get("amount") or values.get("amount_tc02") or cfg["amount"]
    try:
        result = await bfsvc.create_ticket(
            test_user_id, amount=amount,
            freeze_days=values.get("days", bfsvc.DEFAULT_FREEZE_DAYS),
            option_index=values.get("option_index", bfsvc.DEFAULT_OPTION_INDEX),
        )
    except bfsvc.BrowserFreezeError as e:
        raise HTTPException(status_code=400, detail=str(e))

    response = result.get("response") or {}
    login_step = {"status": "pass", "actual": "Đăng nhập CS Tool thành công (không lỗi tới bước tạo yêu cầu)"}
    create_step = {
        "status": "pass" if not response.get("error_dto") else "fail",
        "actual": f"Gọi API thành công — error_dto={response.get('error_dto')}, "
                  f"blockade_dto.amount={(response.get('blockade_dto') or {}).get('amount')}",
    }
    if tc_id == "TC-01":
        result["steps"] = {
            "login": login_step,
            "autofill": {
                "status": "pass" if result.get("zas_id") else "fail",
                "actual": f"Tự lấy đúng ZasID {result.get('zas_id')}",
            },
            "create": create_step,
            "verify": {
                "status": "pass" if (response.get('blockade_dto') or {}).get('request_id') else "fail",
                "actual": f"Request ID: {(response.get('blockade_dto') or {}).get('request_id')}",
            },
        }
    elif tc_id == "TC-02":
        result["steps"] = {
            "login": login_step,
            "blockade_type": {
                "status": "pass" if result.get("blockade_type") == "Phong toả âm" else "fail",
                "actual": f"Loại phong toả đọc lại: {result.get('blockade_type')}",
            },
            "create": {
                "status": "pass" if not response.get("error_dto") else "fail",
                "actual": f"Gọi API thành công — error_dto={response.get('error_dto')}, "
                          f"request_id={(response.get('blockade_dto') or {}).get('request_id')}",
            },
        }
    return result

# ── Thu hồi tiền (Money Recovery) — cùng pattern "run" 1 hành động như Freeze Balance. Chỉ tạo
# yêu cầu (status INIT), KHÔNG tự động hoá phê duyệt đa cấp (cần nhiều role khác nhau).
# Case TC-MR-xxx (sinh từ file test design) dùng user test do regression_recovery tự tạo, không
# dùng OUTAPP_TICKET_TEST_USER_ID.
@router.post("/features/money-recovery/regression/{tc_id}/run")
async def money_recovery_regression_run(tc_id: str, user: str = Depends(require_login)):
    if tc_id.startswith("TC-MR-"):
        return await _run_test_design_case("money-recovery", tc_id, user)
    test_user_id = _require_test_user_id()

    if tc_id in MONEY_RECOVERY_BULK_TC_CONFIG:
        # Đính chính 2026-09-15 (theo yêu cầu người vận hành, cùng cách brsvc.create_bulk() dùng
        # cho freeze-balance từ 2026-09-11): không còn tải template + tự điền qua openpyxl (luôn
        # gặp lỗi backend HTTP 500 "Failed to upload evidence files") — brsvc.create_bulk() giờ
        # upload thẳng 1 file test cố định (brsvc.MONEY_RECOVERY_BULK_TEST_FILE, người vận hành tự
        # chuẩn bị sẵn data). Xem docstring brsvc.create_bulk() cho chi tiết đầy đủ.
        try:
            bulk_result = await brsvc.create_bulk()
        except brsvc.BrowserRecoveryError as e:
            raise HTTPException(status_code=400, detail=str(e))

        result = {
            "bulk_id": bulk_result.get("bulk_id"),
            "steps": {
                "select_file": {
                    "status": "pass" if bulk_result.get("upload_file_path") else "fail",
                    "actual": f"File dùng để upload: {bulk_result.get('upload_file_path')}",
                },
                "upload": {
                    "status": "pass",
                    "actual": f"Bulk Id: {bulk_result.get('bulk_id')}, response: "
                              f"{bulk_result.get('upload_response')}",
                },
            },
        }
        return result

    if tc_id in MONEY_RECOVERY_FILTER_TC_CONFIG:
        try:
            search_result = await brsvc.search_and_export(test_user_id)
        except brsvc.BrowserRecoveryError as e:
            raise HTTPException(status_code=400, detail=str(e))

        result = {
            "steps": {
                "search": {
                    "status": "pass" if search_result.get("row_count", 0) > 0 else "fail",
                    "actual": f"Số dòng kết quả: {search_result.get('row_count')}",
                },
                "export": {
                    "status": "pass" if search_result.get("export_file_size", 0) > 0 else "fail",
                    "actual": f"Kích thước file export: {search_result.get('export_file_size')} bytes",
                },
            },
        }
        return result

    cfg = MONEY_RECOVERY_TC_CONFIG.get(tc_id)
    if cfg is None:
        raise HTTPException(status_code=404, detail=f"Không có cấu hình automation cho {tc_id}")
    values = _resolve_override_values("money-recovery", tc_id)
    test_user_id = values.get("user_id") or _require_test_user_id()
    try:
        result = await brsvc.create_request(
            test_user_id,
            trans_id=values.get("trans_id", cfg["trans_id"]),
            description=cfg["description"],
            amount=values.get("amount", brsvc.DEFAULT_AMOUNT),
            department=values.get("department", brsvc.DEFAULT_DEPARTMENT),
            request_type_index=values.get("type_index", cfg.get("request_type_index", brsvc.DEFAULT_REQUEST_TYPE_INDEX)),
            money_source=values.get("money_source", brsvc.DEFAULT_MONEY_SOURCE),
            issue_by=cfg.get("issue_by"),
        )
    except brsvc.BrowserRecoveryError as e:
        raise HTTPException(status_code=400, detail=str(e))

    response = result.get("response") or {}
    # expected_recall_type (khi có) buộc pass/fail bước "create" phải khớp ĐÚNG RecallType submit
    # lên (response["request_type"]), không chỉ dựa vào có ticket id hay không — có id nhưng sai
    # RecallType (vd CS Tool đổi thứ tự dropdown "Loại yêu cầu") vẫn phải là "fail", vì RecallType
    # đúng chính là điều TC-16..25 tồn tại để verify. TC-01/TC-02 không có key này nên giữ hành vi
    # cũ (chỉ cần có id).
    expected_recall_type = cfg.get("expected_recall_type")
    has_id = bool(response.get("id"))
    recall_type_ok = expected_recall_type is None or response.get("request_type") == expected_recall_type
    create_step_ok = has_id and recall_type_ok
    if create_step_ok:
        create_actual = (
            f"Ticket id {response.get('id')} tạo thành công — "
            f"current_status={response.get('current_status')}, "
            f"current_step={response.get('current_step')}, "
            f"current_approve_by={response.get('current_approve_by')}"
        )
    elif has_id:
        create_actual = (
            f"Ticket id {response.get('id')} được tạo nhưng SAI RecallType — response thật "
            f"request_type={response.get('request_type')}, kỳ vọng {expected_recall_type}"
        )
    else:
        create_actual = f"Không tạo được ticket — response thật: {response}"
    create_step = {
        "status": "pass" if create_step_ok else "fail",
        "actual": create_actual,
    }
    if tc_id != "TC-02":
        result["steps"] = {
            "login": {"status": "pass", "actual": "Đăng nhập CS Tool thành công (không lỗi tới bước tạo yêu cầu)"},
            "autofill": {
                "status": "pass",
                "actual": "Điền đủ field bắt buộc, không báo lỗi validate trước khi tạo yêu cầu",
            },
            "create": create_step,
        }
    elif tc_id == "TC-02":
        result["steps"] = {
            "field_check": {
                "status": "fail" if result.get("trans_id_field_disabled") else "pass",
                "actual": (
                    "Field TransID DISABLED trong modal — khác mô tả docs"
                    if result.get("trans_id_field_disabled")
                    else "Field TransID ENABLED trong modal — khớp mô tả docs"
                ),
            },
            "create": {
                "status": "pass" if response.get("id") else "fail",
                "actual": (
                    f"Ticket id {response.get('id')} tạo thành công"
                    if response.get("id")
                    else f"Không tạo được ticket — response thật: {response}"
                ),
            },
        }
    return result

# ── Thông tin tài khoản (User Query) — cùng pattern "run" 1 hành động, nhưng là hành động ĐỌC
# thuần (không tạo/sửa gì) nên rủi ro thấp nhất trong các TC đã tự động hoá. TC-07 là ngoại lệ
# GHI thật (tạo yêu cầu Khóa/Mở khóa tài khoản) — tách khỏi USER_QUERY_TC_CONFIG (chỉ dùng cho
# các TC đọc) để không lẫn với search_profile().
USER_QUERY_LOCK_DESCRIPTION = "Test tự động - CE Agent regression TC-07 (kiểm tra khóa/mở khóa)"

USER_QUERY_UNLOCK_DESCRIPTION = "Test tự động - CE Agent regression TC-07 (khôi phục sau kiểm tra)"

USER_QUERY_MMF_RESTORE_REASON = "Test tự động - CE Agent regression TC-09 (khôi phục sau kiểm tra)"

# TC-14/TC-15 — hậu kiểm KYC (browser_userquery.review_kyc_post_check()). KHÁC mọi TC khác:
# thao tác trên hồ sơ eKYC THẬT của khách hàng thật đang chờ hậu kiểm (dòng đầu danh sách tại
# thời điểm chạy), không phải OUTAPP_TICKET_TEST_USER_ID — đã xác nhận với người vận hành trước
# khi thêm 2 TC này.
USER_QUERY_KYC_DESCRIPTION = "Test tự động - CE Agent regression"

# TC-17/18/19 — tạo yêu cầu Reset Mật khẩu thanh toán/Reset Profile Level/Reset KYC từ THẲNG menu
# "Yêu cầu" (browser_userquery.create_and_process_user_request()) rồi Xử lý ngay. UserID tự tạo
# mới qua gRPC ngay trong lúc Run (xem user_query_regression_run()) — không còn dùng 1 UserID cố
# định dùng chung nữa, vì account dùng chung từng bị đổi/thiếu SĐT hợp lệ giữa các lần chạy.
USER_QUERY_RESET_REQUEST_DESCRIPTION = "Test tự động - CE Agent regression"

USER_QUERY_RESET_REQUEST_PROCESS_DESCRIPTION = "Test tự động - CE Agent regression (xử lý)"

# PIN dùng khi TC-17/18/19 tự tạo UserID mới qua gRPC (RegisterByPhone) — xem
# service_grpc_user_life_cycle.py: định dạng/hash PIN thật server yêu cầu CHƯA xác nhận (server
# trả INVALID_ARGUMENT "Pin is empty or has invalid length" với PIN dạng số thuần bất kể độ dài),
# nên bước tạo user tự động này vẫn có thể fail cho tới khi có xác nhận từ team quản lý service.
USER_QUERY_GRPC_AUTO_CREATE_PIN = os.getenv("USER_QUERY_GRPC_AUTO_CREATE_PIN", "111111")

def _generate_test_phone_number() -> str:
    """Sinh SĐT test ngẫu nhiên (84 + 9 chữ số) cho mỗi lần tự tạo UserID mới qua gRPC — không thể
    dùng lại 1 SĐT cố định vì RegisterByPhone yêu cầu SĐT chưa từng đăng ký."""
    return "84" + "".join(str(random.randint(0, 9)) for _ in range(9))

def _kyc_face_query_step(query: dict) -> dict:
    """Dựng nội dung dòng step 'query' (lọc Trạng thái hậu kiểm) hiển thị trên UI, dùng chung
    cho TC-14/15 (review_kyc_post_check, có thêm 'first_action') và TC-16
    (review_face_authen_post_check, chỉ có 'row_count')."""
    detail = f"Lọc \"Trạng thái hậu kiểm\" = \"{query['status_filter']}\": {query['row_count']} hồ sơ"
    if "first_action" in query:
        detail += f", dòng đầu action cell = \"{query['first_action']}\""
    return {"status": "pass" if query.get("passed") else "fail", "actual": detail}

def _kyc_face_verify_step(post_verify: dict) -> dict:
    """Dựng nội dung dòng step 'verify' (kiểm tra lại hành động hậu kiểm vừa thực hiện có đúng
    chưa, bằng cách lọc lại theo verdict + tìm theo UserID rồi đối chiếu hồ sơ) — dùng chung cho
    TC-14/15/16, xem browser_userquery.py's _verify_reviewed_row()."""
    if post_verify is None:
        return {"status": "fail", "actual": "Không có dữ liệu verify."}
    if post_verify.get("error"):
        return {
            "status": "fail",
            "actual": f"Lỗi khi verify lại: {post_verify['error']}",
        }
    filter_text = f"Lọc \"Trạng thái hậu kiểm\" = \"{post_verify['filter']}\", tìm theo UserID: "
    if post_verify.get("found"):
        detail = (
            filter_text + f"tìm thấy đúng hồ sơ vừa xử lý — Người hậu kiểm/xử lý="
            f"\"{post_verify.get('reviewer')}\", Ngày={post_verify.get('reviewed_at')}"
        )
        return {"status": "pass", "actual": detail}
    return {
        "status": "fail",
        "actual": filter_text + "KHÔNG tìm thấy hồ sơ vừa xử lý trong danh sách đã lọc.",
    }

# TC-01/02/04/05/06 đều gọi chung buqsvc.search_profile(), vốn chỉ trả về 1 dict flat — nhưng
# test_steps trên UI của các TC này có 2-5 dòng riêng, trước đây đều gán chung "key": "run" nên
# JS đổ CÙNG 1 text JSON thô vào MỌI dòng (bug thật gặp: TC-01 chạy xong cả 5 dòng cùng 1 actual
# giống nhau). Build lại đúng breakdown theo dữ liệu THẬT đã có sẵn trong `result`
# (fields/sections/kyc_detail) — không cần thêm automation mới.
_USER_QUERY_LOOKUP_STEP_TCS = {"TC-01", "TC-02", "TC-04", "TC-05", "TC-06"}

def _user_query_lookup_steps(tc_id: str, result: dict) -> dict | None:
    """Dựng dict 'steps' cho các TC tra cứu profile theo 1 trong 5 info_type. TC-02/04/05/06 chỉ
    có 2 bước chung (search/verify_userid); TC-01 (ZALOPAY_ID) có thêm 2 bước riêng
    (kyc_modal/sections) vì search_profile() chỉ verify 2 phần đó ở dạng card, xem
    browser_userquery.py's _verify_kyc_detail_modal()/_verify_expandable_sections(). search_profile()
    đã tự raise BrowserUserQueryError nếu UserID không khớp hoặc có section lỗi — tới được đây
    nghĩa là các verify đó đã pass thật, không cần tự đánh giá lại pass/fail."""
    if tc_id not in _USER_QUERY_LOOKUP_STEP_TCS:
        return None
    fields = result.get("fields") or {}
    userid = fields.get("UserID", result.get("user_id"))
    fields_summary = "; ".join(f"{k}: {v}" for k, v in fields.items()) or "(không đọc được field nào)"
    steps = {
        "search": {"status": "pass", "actual": f"Kết quả tra cứu thật: {fields_summary}"},
        "verify_userid": {
            "status": "pass",
            "actual": f"UserID trong kết quả ({userid}) khớp đúng UserID đã tra cứu — "
                      "search_profile() đã tự verify khi chạy, không tới được đây nếu không khớp.",
        },
    }
    if tc_id == "TC-01":
        steps["login"] = {
            "status": "pass",
            "actual": "Đăng nhập CS Tool (session chung) và vào đúng module Thông tin tài "
                      "khoản, vào được form tra cứu — không lỗi.",
        }
        kyc_detail = result.get("kyc_detail")
        steps["kyc_modal"] = {
            "status": "pass",
            "actual": (
                "Modal 'Thông tin định danh' mở và đóng lại thành công."
                if kyc_detail else
                "Field 'KYC Level' không có tag 'Chi tiết' để bấm (KYC level thấp/chưa định "
                "danh) — bỏ qua bước này, không phải lỗi."
            ),
        }
        sections = result.get("sections") or []
        steps["sections"] = {
            "status": "pass",
            "actual": (
                f"{len(sections)}/{len(sections)} section mở OK: "
                + ", ".join(s["title"] for s in sections)
                if sections else
                "Không có section Collapse để verify (kết quả dạng bảng, không phải card)."
            ),
        }
    return steps

# ── Lịch sử chạy cho case kiểu cũ (Thông tin tài khoản, Thông tin giao dịch) ──────────────────
# Trước 2026-10-06 các route Run này chỉ trả kết quả về trang, không ghi lại → trang Tổng quan hiện
# "— chưa ghi lịch sử chạy". Giờ mỗi lần Run ghi vào service_regression_runs giống TC-FB/TC-MR.
def _legacy_run_summary(result):
    """(status, summary) từ response route Run: "passed" nếu có, không thì mọi step phải pass."""
    steps = result.get("steps") if isinstance(result, dict) else None
    steps = steps if isinstance(steps, dict) else {}
    if isinstance(result, dict) and isinstance(result.get("passed"), bool):
        ok = result["passed"]
    else:
        ok = all(s.get("status") == "pass" for s in steps.values() if isinstance(s, dict))
    lines = [f"{'✅' if s.get('status') == 'pass' else '❌'} {s.get('actual', '')}".rstrip()
             for s in steps.values() if isinstance(s, dict)]
    if not lines and isinstance(result, dict) and result.get("detail"):
        lines = [f"{'✅' if ok else '❌'} {result['detail']}"]
    return ("pass" if ok else "fail"), ("\n".join(lines) or ("Chạy xong, không lỗi" if ok else "FAIL"))

async def _recorded_run(slug, tc_id, user, run, step_label="", final=True):
    """Ghi lịch sử 1 lần Run. Luồng nhiều bước (Quản lý chứng từ ①②③): bước giữa (final=False) chỉ
    ghi khi FAIL — kèm tên bước — để lượt chạy dở dang không hiện PASS; bước cuối luôn ghi."""
    started, t0 = datetime.now(), time.monotonic()
    prefix = f"{step_label} " if step_label else ""

    async def save(status, summary):
        try:
            await asyncio.to_thread(runsvc.record, slug, tc_id, started.isoformat(timespec="seconds"),
                                    round(time.monotonic() - t0, 1), status, summary, user)
        except Exception:
            logger.exception("Không ghi được lịch sử chạy %s %s", slug, tc_id)

    try:
        result = await run()
    except HTTPException as e:
        if e.status_code == 400:  # lỗi automation/dữ liệu khi chạy thật — 404 (TC không tồn tại) không ghi
            await save("fail", f"Lỗi: {prefix}{e.detail}")
        raise
    status, summary = _legacy_run_summary(result)
    if final or status == "fail":
        await save(status, f"{prefix}{summary}")
    return result

@router.post("/features/user-query/regression/{tc_id}/run")
async def user_query_regression_run(request: Request, tc_id: str, user: str = Depends(require_login)):
    return await _recorded_run("user-query", tc_id, user, lambda: _user_query_run_impl(request, tc_id, user))

async def _user_query_run_impl(request: Request, tc_id: str, user: str):
    if tc_id in EKYC_TC_RUNNERS:  # trang Yêu cầu KYC — không cần user test cố định
        return await _run_ekyc_case(tc_id)
    if tc_id == "TC-31":
        try:
            return _checks_to_result(await buqsvc.verify_wallet_balance_vs_statement(
                _resolve_override_values("user-query", "TC-31")["user_id"]))
        except buqsvc.BrowserUserQueryError as e:
            raise HTTPException(status_code=400, detail=str(e))
    test_user_id = _require_test_user_id()

    if tc_id == "TC-07":
        values = _resolve_override_values("user-query", "TC-07")
        try:
            await buqsvc.create_account_request(
                values["user_id"], "Khóa tài khoản", USER_QUERY_LOCK_DESCRIPTION,
                reason=values["lock_reason"],
            )
            locked = await buqsvc.search_profile(values["user_id"], info_type="ZALOPAY_ID")
            locked_status = locked["fields"].get("Trạng thái", "")
        except buqsvc.BrowserUserQueryError as e:
            raise HTTPException(status_code=400, detail=f"Lỗi khi tạo yêu cầu khóa: {e}")

        try:
            await buqsvc.create_account_request(
                values["user_id"], "Mở khóa tài khoản", USER_QUERY_UNLOCK_DESCRIPTION,
            )
            unlocked = await buqsvc.search_profile(values["user_id"], info_type="ZALOPAY_ID")
            unlocked_status = unlocked["fields"].get("Trạng thái", "")
        except buqsvc.BrowserUserQueryError as e:
            raise HTTPException(
                status_code=400,
                detail=f"Đã khóa thành công (Trạng thái: {locked_status}) NHƯNG mở khóa lại thất "
                       f"bại: {e} — cần vào CS Tool mở khóa tay trước khi chạy các TC khác.",
            )

        passed = "khóa" in locked_status.lower() and unlocked_status.strip() == "Đang hoạt động"
        return {
            "passed": passed, "locked_status": locked_status, "unlocked_status": unlocked_status,
            "steps": {
                "lock": {
                    "status": "pass" if "khóa" in locked_status.lower() else "fail",
                    "actual": f"Trạng thái sau khi tạo yêu cầu khóa: {locked_status}",
                },
                "unlock": {
                    "status": "pass" if unlocked_status.strip() == "Đang hoạt động" else "fail",
                    "actual": f"Trạng thái sau khi tạo yêu cầu mở khóa: {unlocked_status}",
                },
            },
        }

    if tc_id == "TC-08":
        values = _resolve_override_values("user-query", "TC-08")
        try:
            marked = await buqsvc.set_fraud_status(values["user_id"], True, values["fraud_comment"])
        except buqsvc.BrowserUserQueryError as e:
            raise HTTPException(status_code=400, detail=f"Lỗi khi đánh dấu gian lận: {e}")

        try:
            unmarked = await buqsvc.set_fraud_status(values["user_id"], False, values["fraud_comment"])
        except buqsvc.BrowserUserQueryError as e:
            raise HTTPException(
                status_code=400,
                detail=f"Đã đánh dấu gian lận thành công NHƯNG bỏ đánh dấu lại thất bại: {e} — "
                       "cần vào CS Tool bỏ đánh dấu tay trước khi chạy các TC khác.",
            )

        passed = marked["mark_fraud"] is True and unmarked["mark_fraud"] is False
        return {
            "passed": passed,
            "marked_entry": marked["latest_entry"],
            "unmarked_entry": unmarked["latest_entry"],
            "steps": {
                "mark": {
                    "status": "pass" if marked["mark_fraud"] is True else "fail",
                    "actual": f"Dòng lịch sử mới nhất sau khi đánh dấu: {marked['latest_entry']}",
                },
                "unmark": {
                    "status": "pass" if unmarked["mark_fraud"] is False else "fail",
                    "actual": f"Dòng lịch sử mới nhất sau khi bỏ đánh dấu: {unmarked['latest_entry']}",
                },
            },
        }

    if tc_id == "TC-09":
        values = _resolve_override_values("user-query", "TC-09")
        try:
            toggled = await buqsvc.toggle_mmf_lock(values["user_id"], values["toggle_reason"])
        except buqsvc.BrowserUserQueryError as e:
            raise HTTPException(status_code=400, detail=f"Lỗi khi khóa/mở khóa MMF: {e}")

        try:
            restored = await buqsvc.toggle_mmf_lock(values["user_id"], USER_QUERY_MMF_RESTORE_REASON)
        except buqsvc.BrowserUserQueryError as e:
            raise HTTPException(
                status_code=400,
                detail=f"Đã đổi trạng thái MMF thành công (→ {toggled['status_after']}) NHƯNG "
                       f"khôi phục lại thất bại: {e} — cần vào CS Tool đổi tay trước khi chạy "
                       "các TC khác.",
            )

        passed = (
            toggled["status_after"] != toggled["status_before"]
            and restored["status_after"] == toggled["status_before"]
        )
        return {
            "passed": passed,
            "status_before": toggled["status_before"],
            "status_toggled": toggled["status_after"],
            "status_restored": restored["status_after"],
            "steps": {
                "toggle": {
                    "status": "pass" if toggled["status_after"] != toggled["status_before"] else "fail",
                    "actual": f"Trạng thái đổi {toggled['status_before']} → {toggled['status_after']}",
                },
                "restore": {
                    "status": "pass" if restored["status_after"] == toggled["status_before"] else "fail",
                    "actual": f"Trạng thái đổi {toggled['status_after']} → {restored['status_after']}",
                },
            },
        }

    if tc_id == "TC-10":
        try:
            result = await buqsvc.open_device_activity_log(_resolve_override_values("user-query", "TC-10")["user_id"])
        except buqsvc.BrowserUserQueryError as e:
            raise HTTPException(status_code=400, detail=str(e))
        # Cả 2 step hardcode "pass" vì open_device_activity_log() đã raise BrowserUserQueryError
        # trước khi trả kết quả nếu không mở được tab hoặc không có dòng nào khớp user_id — tới
        # được đây nghĩa là cả "open" lẫn "verify_userid" chắc chắn đã thành công.
        return {
            "passed": True, **result,
            "steps": {
                "open": {
                    "status": "pass",
                    "actual": f"Tab mới mở đúng URL {result['url']}, bảng có "
                              f"{result['row_count']} dòng",
                },
                "verify_userid": {
                    "status": "pass",
                    "actual": f"Dòng khớp UserID: {' | '.join(result['matched_row'])}",
                },
            },
        }

    if tc_id == "TC-11":
        try:
            result = await buqsvc.search_request_list(
                request_type="Mở khóa tài khoản",
                search_value=_resolve_override_values("user-query", "TC-11")["user_id"], status="DONE",
                verify_export=True,
            )
        except buqsvc.BrowserUserQueryError as e:
            raise HTTPException(status_code=400, detail=str(e))
        return {
            "passed": result["count"] > 0 and result["exports"] is not None, **result,
            "steps": {
                "filter": {
                    "status": "pass" if result["count"] > 0 else "fail",
                    "actual": (
                        f"Trả về {result['count']} dòng, tất cả khớp đúng cả 3 điều kiện lọc "
                        "(Yêu cầu/UserId/Trạng thái)"
                        if result["count"] > 0
                        else "Trả về 0 dòng — không có yêu cầu nào khớp bộ lọc"
                    ),
                },
                "export": {
                    "status": "pass" if result["exports"] is not None else "fail",
                    "actual": (
                        ", ".join(
                            f"{label}: {info['kind']} ({info['size']} bytes)"
                            for label, info in result["exports"].items()
                        )
                        if result["exports"] is not None
                        else "Không export được file nào"
                    ),
                },
            },
        }

    if tc_id == "TC-12":
        try:
            rows = await buqsvc.bulk_toggle_account_via_file(_resolve_override_values("user-query", "TC-12")["file_path"])
        except buqsvc.BrowserUserQueryError as e:
            raise HTTPException(status_code=400, detail=str(e))
        # "passed" = automation hoàn tất, MỌI dòng có status rõ ràng (đảm bảo sẵn bởi
        # bulk_toggle_account_via_file(), raise nếu không) — KHÔNG có nghĩa mọi dòng đều
        # SUCCESS, vì 1 dòng FAIL do lỗi nghiệp vụ thật (VD unlock account chưa bị khoá) là kết
        # quả hợp lệ cần thấy, không phải lỗi automation.
        return {"passed": True, "rows": rows}

    if tc_id == "TC-13":
        try:
            result = await buqsvc.bulk_toggle_mmf_via_file(_resolve_override_values("user-query", "TC-13")["file_path"])
        except buqsvc.BrowserUserQueryError as e:
            raise HTTPException(status_code=400, detail=str(e))
        return {"passed": result["submitted"], **result}

    if tc_id == "TC-14":
        try:
            result = await buqsvc.review_kyc_post_check(
                "Yêu cầu định danh", "Đạt", USER_QUERY_KYC_DESCRIPTION,
            )
        except buqsvc.BrowserUserQueryError as e:
            raise HTTPException(status_code=400, detail=str(e))
        run_passed = "thành công" in result["message"].lower()
        return {
            "passed": run_passed, **result,
            # Hồ sơ thật xử lý lần này (danh sách đổi liên tục, khác value tĩnh ví dụ trong
            # REGRESSION_CASES) — frontend dùng field này để tự cập nhật dòng "Hồ sơ" của Test
            # Data (xem saveTestDataValue() trong feature_detail.html), theo yêu cầu người vận hành.
            "profile_display": f"UserID {result['user_id']}, EkycID {result['ekyc_id']}",
            "steps": {
                "query": _kyc_face_query_step(result["query"]),
                "run": {"status": "pass" if run_passed else "fail", "actual": result["message"]},
                "verify": _kyc_face_verify_step(result.get("post_verify")),
            },
        }

    if tc_id == "TC-15":
        try:
            result = await buqsvc.review_kyc_post_check(
                "Cập nhật định danh", "Không đạt", USER_QUERY_KYC_DESCRIPTION,
                reason="Số giấy tờ bị mờ",
            )
        except buqsvc.BrowserUserQueryError as e:
            raise HTTPException(status_code=400, detail=str(e))
        run_passed = "thành công" in result["message"].lower()
        return {
            "passed": run_passed, **result,
            "profile_display": f"UserID {result['user_id']}, EkycID {result['ekyc_id']}",
            "steps": {
                "query": _kyc_face_query_step(result["query"]),
                "run": {"status": "pass" if run_passed else "fail", "actual": result["message"]},
                "verify": _kyc_face_verify_step(result.get("post_verify")),
            },
        }

    if tc_id == "TC-16":
        try:
            result = await buqsvc.review_face_authen_post_check("Accept", row_index=-1)
        except buqsvc.BrowserUserQueryError as e:
            raise HTTPException(status_code=400, detail=str(e))
        run_passed = "thành công" in result["message"].lower()
        return {
            "passed": run_passed, **result,
            # Khác TC-14/15: review_face_authen_post_check() không trả ekyc_id, chỉ user_id.
            "profile_display": f"UserID {result['user_id']}",
            "steps": {
                "query": _kyc_face_query_step(result["query"]),
                "run": {"status": "pass" if run_passed else "fail", "actual": result["message"]},
                "verify": _kyc_face_verify_step(result.get("post_verify")),
            },
        }

    if tc_id == "TC-20":
        try:
            result = await buqsvc.view_tap2pay_card_history(_resolve_override_values("user-query", "TC-20")["user_id"])
        except buqsvc.BrowserUserQueryError as e:
            raise HTTPException(status_code=400, detail=str(e))
        return {
            **result,
            "steps": {
                "open": {
                    "status": "pass",
                    "actual": f"Modal '{result['modal_title']}' mở đúng sau khi bấm Card "
                              "Reference ID",
                },
                "search": {
                    "status": "pass",
                    "actual": (
                        f"Bấm 'Tìm kiếm' xong, không lỗi — {result['row_count']} dòng"
                        + (f", hiện '{result['empty_text']}'" if result["empty_text"] else "")
                    ),
                },
                "close": {
                    "status": "pass" if result.get("modal_closed") else "fail",
                    "actual": "Đã đóng modal 'Lịch sử thẻ'" if result.get("modal_closed")
                              else "Modal không xác nhận đã đóng",
                },
            },
        }

    RESET_REQUEST_TC_TYPES = {
        "TC-17": "Reset Mật khẩu thanh toán",
        "TC-18": "Reset Profile Level",
        "TC-19": "Reset KYC",
    }
    if tc_id in RESET_REQUEST_TC_TYPES:
        # Tự tạo UserID MỚI HOÀN TOÀN qua gRPC (RegisterByPhone, SĐT mới mỗi lần — xem
        # _generate_test_phone_number()) ở MỌI lần Run, không tái dùng gì cả — giải quyết đúng
        # vấn đề gốc: UserID cố định dùng chung có thể đã đổi/thiếu SĐT hợp lệ giữa các lần chạy
        # (xem TC-17/18 ở docs/features/user_query.md). Đổi 2026-08-23 (theo yêu cầu người vận
        # hành, sau khi thử phương án "mỗi TC giữ lại UserID riêng của nó" thì đổi ý muốn LUÔN
        # tạo mới): không còn đọc/ghi session cho nhánh này nữa — UserID + SĐT chung
        # (`user_query_grpc_user_id`, tạo qua form "Tạo user qua gRPC" ở /data-test) KHÔNG còn
        # được dùng làm fallback cho TC-17/18/19 nữa, dù form đó vẫn còn và vẫn hoạt động cho
        # mục đích thủ công khác.
        phone_number = _generate_test_phone_number()
        try:
            new_user_id = await asyncio.to_thread(
                ulcsvc.register_by_phone, phone_number, USER_QUERY_GRPC_AUTO_CREATE_PIN,
            )
        except ulcsvc.UserLifeCycleError as exc:
            raise HTTPException(
                status_code=400,
                detail=f"Không thể tự tạo UserID mới qua gRPC trước khi chạy {tc_id}: {exc}",
            )
        effective_user_id = str(new_user_id)
        try:
            result = await buqsvc.create_and_process_user_request(
                effective_user_id, RESET_REQUEST_TC_TYPES[tc_id],
                USER_QUERY_RESET_REQUEST_DESCRIPTION, USER_QUERY_RESET_REQUEST_PROCESS_DESCRIPTION,
            )
        except buqsvc.BrowserUserQueryError as e:
            raise HTTPException(status_code=400, detail=str(e))
        return {
            **result,
            "user_id_used": effective_user_id,
            "phone_number_used": phone_number,
            "steps": {
                "create": {
                    "status": "pass" if result["created_ticket_id"] else "fail",
                    "actual": f"UserID {effective_user_id} — " + result["create_message"]
                              + " — dòng trong danh sách: " + str(result["query_row"]),
                },
                "run": {
                    "status": "pass" if result["passed"] else "fail",
                    "actual": result["process_message"] + f" (trạng thái cuối: {result['final_status']})",
                },
            },
        }

    cfg = USER_QUERY_TC_CONFIG.get(tc_id)
    if cfg is None:
        raise HTTPException(status_code=404, detail=f"Không có cấu hình automation cho {tc_id}")
    values = _resolve_override_values("user-query", tc_id)
    lookup_user_id = values.get("user_id", test_user_id)
    lookup_search_value = values.get("search_value", cfg["search_value"])
    try:
        result = await buqsvc.search_profile(lookup_user_id, info_type=cfg["info_type"],
                                              search_value=lookup_search_value,
                                              expect_not_found=cfg["expect_not_found"])
    except buqsvc.BrowserUserQueryError as e:
        raise HTTPException(status_code=400, detail=str(e))
    steps = _user_query_lookup_steps(tc_id, result)
    return {**result, "steps": steps} if steps else result

def _tpe_find_cell(headers, first_row, needle):
    for i, h in enumerate(headers):
        if needle.lower() in h.lower():
            return first_row[i] if i < len(first_row) else None
    return None

# Cột trong bảng kết quả TPE chứa giá trị đã tra cứu, theo từng "Loại thông tin" — tên cột thật
# đọc từ DOM sống (_debug_tpe.html, docs/features/tpe_transaction.md): tra TransID ra cột "Mã giao
# dịch", AppTransID ra cột "Mã đơn hàng", Description ra cột "Ghi chú" (so "chứa" vì ghi chú có thể
# dài hơn chuỗi đã tra). "Phone number" cố ý KHÔNG có ở đây — bảng kết quả không có cột SĐT nào để
# đối chiếu, xem _tpe_match_check().
_TPE_MATCH_COLUMN = {
    "UserID": ("userid", "equals"),
    "TransID": ("mã giao dịch", "equals"),
    "AppTransID": ("mã đơn hàng", "equals"),
    "AppUser": ("app user", "equals"),
    "Description": ("ghi chú", "contains"),
    "RefTransID": ("reftransid", "equals"),
}

def _tpe_match_check(result):
    """So giá trị đã tra cứu với cột tương ứng ở dòng đầu kết quả — trước đây verify_row chỉ kiểm
    tra "có ít nhất 1 dòng", nên tra ra SAI giao dịch vẫn Pass. Trả về (ok, actual_text)."""
    if (result.get("total_rows") or 0) <= 0:
        return False, "Không có dòng kết quả nào để đối chiếu"
    headers = result.get("headers") or []
    first_row = result.get("first_row") or []
    search_value = str(result.get("search_value") or "").strip()
    rule = _TPE_MATCH_COLUMN.get(result.get("info_type"))
    if rule is None:
        trans_id = (_tpe_find_cell(headers, first_row, "mã giao dịch") or "").strip()
        return bool(trans_id), (
            f"Bảng kết quả không có cột SĐT để đối chiếu với {search_value!r} — chỉ kiểm tra dòng "
            f"đầu có Mã giao dịch hợp lệ: {trans_id or '(trống)'}"
        )
    column, mode = rule
    cell = _tpe_find_cell(headers, first_row, column)
    cell_text = (cell or "").strip()
    if mode == "contains":
        ok = bool(search_value) and search_value.casefold() in cell_text.casefold()
    else:
        ok = bool(search_value) and cell_text.casefold() == search_value.casefold()
    if cell is None:
        return False, f"Không tìm thấy cột '{column}' trong bảng kết quả để đối chiếu"
    verb = "chứa" if mode == "contains" else "bằng"
    return ok, (f"Dòng đầu — cột '{column}': {cell_text!r}, kỳ vọng {verb} giá trị đã tra "
                f"{search_value!r} → {'khớp' if ok else 'KHÔNG khớp'}")

def _tpe_lookup_steps(result, include_login, expected_user_id=None):
    steps = {}
    if include_login:
        steps["login"] = {
            "status": "pass",
            "actual": "Đăng nhập CS Tool thành công (không lỗi tới bước tra cứu)",
        }
    total_rows = result.get("total_rows") or 0
    steps["search"] = {
        "status": "pass" if total_rows > 0 else "fail",
        "actual": f"Trả về {total_rows} dòng giao dịch",
    }
    ok, actual = _tpe_match_check(result)
    if expected_user_id is not None:
        userid_val = (_tpe_find_cell(result.get("headers") or [], result.get("first_row") or [],
                                     "userid") or "").strip()
        userid_ok = userid_val == str(expected_user_id).strip()
        ok = ok and userid_ok
        actual += (f"; cột userID: {userid_val!r}, kỳ vọng {str(expected_user_id)!r} → "
                   f"{'khớp' if userid_ok else 'KHÔNG khớp'}")
    steps["verify_row"] = {"status": "pass" if ok else "fail", "actual": actual}
    return steps

def _tpe_single_run_step(result):
    """TC-03/04/09 chỉ có 1 dòng step "run" — gộp tra cứu + đối chiếu cột vào chung dòng đó. Trước
    đây 3 TC này không trả "steps", nên UI rơi vào nhánh mặc định đánh Pass cho mọi response."""
    total_rows = result.get("total_rows") or 0
    ok, actual = _tpe_match_check(result)
    return {"run": {"status": "pass" if ok else "fail",
                    "actual": f"Trả về {total_rows} dòng giao dịch. {actual}"}}

def _tpe_reftransid_detail_steps(result):
    """test_steps cho TC-06 — giống _tpe_lookup_steps(include_login=False) (search/verify_row)
    cộng thêm bước "detail_verify": bấm 'Detail' ở cột RefTransID của dòng đầu, đọc field
    'TransID' trong modal, đối chiếu với chính RefTransID đã search (search_value) — xác nhận
    2026-09-11 là 2 giá trị này phải khớp nhau."""
    steps = _tpe_lookup_steps(result, include_login=False)
    # Cột RefTransId của bảng chỉ hiện link "Detail" (không có giá trị — verify sống 2026-10-06),
    # nên không đối chiếu ở verify_row được: dòng đầu chỉ cần có Mã giao dịch, còn RefTransID được
    # đối chiếu thật ở bước detail_verify (mở modal Detail) bên dưới.
    trans_id = (_tpe_find_cell(result.get("headers") or [], result.get("first_row") or [],
                               "mã giao dịch") or "").strip()
    row_ok = (result.get("total_rows") or 0) > 0 and bool(trans_id)
    steps["verify_row"] = {
        "status": "pass" if row_ok else "fail",
        "actual": (f"Dòng đầu có Mã giao dịch: {trans_id or '(trống)'} — cột RefTransId chỉ hiện link "
                   "'Detail', RefTransID được đối chiếu qua modal Detail ở bước dưới"),
    }
    search_value = result.get("search_value")
    detail_trans_id = result.get("detail_trans_id")
    detail_match = detail_trans_id is not None and str(detail_trans_id) == str(search_value)
    steps["detail_verify"] = {
        "status": "pass" if detail_match else "fail",
        "actual": f"RefTransID đã search: {search_value}; TransID đọc từ modal Detail: {detail_trans_id}",
    }
    return steps

# Đính chính 2026-09-11: nhiều vòng sửa lỗi so khớp Trạng Thái/header/căn dòng (dịch tiếng Việt
# khác UI, file có nhiều dòng hơn UI, 3 dòng đầu PDF là text phụ...) cho thấy so khớp nội dung
# file export với UI không ổn định/đáng tin cậy để tự động hoá — theo yêu cầu người vận hành, bỏ
# hẳn bước so khớp nội dung, chỉ còn xác nhận export ra file không rỗng (cùng mức verify đơn giản
# đã dùng cho freeze-balance/money-recovery's export TC).
def _tpe_excel_export_steps(result):
    ui_rows = result.get("ui_total_rows") or 0
    file_size = result.get("export_file_size") or 0
    return {
        "search": {"status": "pass" if ui_rows > 0 else "fail", "actual": f"UI trả về {ui_rows} dòng giao dịch"},
        "export": {"status": "pass" if file_size > 0 else "fail", "actual": f"File Excel tải về {file_size} bytes"},
    }

def _tpe_pdf_export_steps(result):
    ui_rows = result.get("ui_total_rows") or 0
    file_size = result.get("export_file_size") or 0
    return {
        "search": {"status": "pass" if ui_rows > 0 else "fail", "actual": f"UI trả về {ui_rows} dòng giao dịch"},
        "export": {"status": "pass" if file_size > 0 else "fail", "actual": f"File PDF tải về {file_size} bytes"},
    }

# ── TPE - Thông tin giao dịch — cùng pattern "run" 1 hành động, hành động ĐỌC thuần như User Query.
@router.post("/features/submit-ticket/regression/{tc_id}/run")
async def submit_ticket_regression_run(tc_id: str, user: str = Depends(require_login)):
    async def _impl():
        if tc_id != "TC-01":
            raise HTTPException(status_code=404, detail=f"Không có cấu hình automation cho {tc_id}")
        try:
            return await bchatsvc.run_submit_ticket_flow()
        except bchatsvc.BrowserChatbotError as e:
            raise HTTPException(status_code=400, detail=str(e))
    return await _recorded_run("submit-ticket", tc_id, user, _impl)

@router.post("/features/livechat/regression/{tc_id}/run")
async def livechat_regression_run(tc_id: str, user: str = Depends(require_login)):
    async def _impl():
        if tc_id != "TC-01":
            raise HTTPException(status_code=404, detail=f"Không có cấu hình automation cho {tc_id}")
        try:
            return await bchatsvc.run_livechat_flow()
        except bchatsvc.BrowserChatbotError as e:
            raise HTTPException(status_code=400, detail=str(e))
    return await _recorded_run("livechat", tc_id, user, _impl)

@router.post("/features/chatbot/regression/{tc_id}/run")
async def chatbot_regression_run(tc_id: str, user: str = Depends(require_login)):
    return await _recorded_run("chatbot", tc_id, user, lambda: _chatbot_run_impl(tc_id))

async def _chatbot_run_impl(tc_id: str):
    runners = {"TC-01": bchatsvc.run_ticket_flow, "TC-04": bchatsvc.run_inapp_flow,
               "TC-02": bchatsvc.run_keys_flow, "TC-03": bchatsvc.run_vietqr_flow}
    if tc_id not in runners:
        raise HTTPException(status_code=404, detail=f"Không có cấu hình automation cho {tc_id}")
    try:
        return await runners[tc_id]()
    except bchatsvc.BrowserChatbotError as e:
        raise HTTPException(status_code=400, detail=str(e))

@router.post("/features/tpe-transaction/regression/{tc_id}/run")
async def tpe_transaction_regression_run(tc_id: str, user: str = Depends(require_login)):
    return await _recorded_run("tpe-transaction", tc_id, user, lambda: _tpe_run_impl(tc_id, user))

async def _tpe_run_impl(tc_id: str, user: str):
    if tc_id in TPE_EXPORT_TC_CONFIG:
        export_values = _resolve_override_values("tpe-transaction", tc_id)
        export_user_id = export_values.get("user_id") or _require_test_user_id()
        export_format = TPE_EXPORT_TC_CONFIG[tc_id]
        export_dates = {k: export_values.get(k, TPE_EXPORT_DATE_RANGE[k]) for k in ("date_from", "date_to")}
        try:
            if export_format == "pdf":
                result = await btpesvc.search_and_export_pdf(export_user_id, **export_dates)
                result["steps"] = _tpe_pdf_export_steps(result)
            else:
                result = await btpesvc.search_and_export_excel(export_user_id, **export_dates)
                result["steps"] = _tpe_excel_export_steps(result)
        except btpesvc.BrowserTpeError as e:
            raise HTTPException(status_code=400, detail=str(e))
        return result

    cfg = TPE_TC_CONFIG.get(tc_id)
    if cfg is None:
        raise HTTPException(status_code=404, detail=f"Không có cấu hình automation cho {tc_id}")
    values = _resolve_override_values("tpe-transaction", tc_id)
    # TC-01's search_value falls back to user_id inside search_transactions() when None is
    # passed — cfg["search_value"] is None for TC-01 by design (see TPE_TC_CONFIG), so
    # values.get("search_value", cfg["search_value"]) naturally yields None there, unaffected
    # by the override (TC-01 has no "search_value" override field, only "user_id" — Task 1).
    test_user_id = values.get("user_id") or _require_test_user_id()
    search_value = values.get("search_value", cfg["search_value"])
    # "date" override (TC-06 only) covers both date_from/date_to — always a single specific day,
    # not a multi-day range, so 1 field drives both. Other TCs have no "date" override field, so
    # values.get("date", ...) naturally falls through to cfg.get("date_from"/"date_to") (None for
    # every TC except TC-06).
    if "date" in values:  # TC-06: 1 ngày cụ thể cho cả Từ ngày và Đến ngày
        date_from = date_to = values["date"]
    else:
        date_from = values.get("date_from", cfg.get("date_from"))
        date_to = values.get("date_to", cfg.get("date_to"))
    try:
        result = await btpesvc.search_transactions(test_user_id, info_type=cfg["info_type"],
                                                     search_value=search_value,
                                                     date_from=date_from, date_to=date_to,
                                                     verify_ref_detail=cfg.get("verify_ref_detail", False))
    except btpesvc.BrowserTpeError as e:
        raise HTTPException(status_code=400, detail=str(e))

    if tc_id == "TC-01":
        result["steps"] = _tpe_lookup_steps(result, include_login=True)
    elif tc_id == "TC-02":
        # Expected của TC-02: giao dịch tìm theo TransID phải thuộc đúng UserId đối chiếu.
        result["steps"] = _tpe_lookup_steps(result, include_login=False, expected_user_id=test_user_id)
    elif tc_id == "TC-05":
        result["steps"] = _tpe_lookup_steps(result, include_login=False)
    elif tc_id == "TC-06":
        result["steps"] = _tpe_reftransid_detail_steps(result)
    else:
        result["steps"] = _tpe_single_run_step(result)
    return result
