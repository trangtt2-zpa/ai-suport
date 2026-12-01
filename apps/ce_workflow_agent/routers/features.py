"""Trang tính năng CS Tool (/features): tài liệu, test design, regression Run, automation theo từng module."""
from fastapi import APIRouter
import os
import time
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
from services import service_test_data_factory as tdfsvc
from services import service_test_data_override as tdovsvc
from config.features import MAIN_FEATURES
from config.test_data_guide import TEST_DATA_GUIDE
from config.regression_cases import REGRESSION_CASES
from web_core import BASE_DIR, require_login, flash, render
from web_shared import (
    MD_EXTENSIONS,
    TC_OVERRIDE_FIELDS_BY_SLUG,
    TEST_DESIGN_REGRESSION,
    USER_QUERY_HIDDEN_TCS,
    _grouped_regression_cases,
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

# Field Sub Domain của bug: tính năng chạy trên web/app end-user (in-app) -> "Help Center", còn lại
# (CS Tool) -> "Internal Tool".
IN_APP_FEATURE_SLUGS = {"chatbot", "livechat", "submit-ticket"}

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
            sub_domain="Help Center" if slug in IN_APP_FEATURE_SLUGS else "Internal Tool",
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


def _checks_to_result(result):
    steps = {c["key"]: {"status": c["status"], "actual": c["actual"]} for c in result["checks"]}
    return {"passed": all(v["status"] == "pass" for v in steps.values()), "steps": steps}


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

