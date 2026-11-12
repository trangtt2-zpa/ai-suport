"""Generate and render QA test-plan drafts from Jira and Confluence evidence."""

from __future__ import annotations

import importlib.util
import json
import os
import re
from pathlib import Path
from app_paths import APP_DIR
from urllib.parse import urlparse

from services import llm
from services import service_confluence as csvc
from services import service_jira as jsvc


BASE_DIR = APP_DIR
PROJECT_ROOT = BASE_DIR.parent.parent
REFERENCE_ROOT = PROJECT_ROOT / "reference" / "generate-test-plan-master"
TEMPLATE_PATH = Path(os.getenv(
    "TEST_PLAN_TEMPLATE_PATH",
    str(REFERENCE_ROOT / "references" / "template_storage_cache.html"),
))
FILL_TEMPLATE_PATH = REFERENCE_ROOT / "scripts" / "fill_template.py"
MAX_TICKETS = 30
MAX_CONFLUENCE_PAGES = 6
MAX_CONTENT_JSON_CHARS = 500_000


class TestPlanError(Exception):
    pass


SECTION_ALIASES = {
    "context": "context",
    "background": "context",
    "requirement": "requirement",
    "requirements": "requirement",
    "acceptance criteria": "acceptance_criteria",
    "acceptance criterias": "acceptance_criteria",
    "acceptance criterion": "acceptance_criteria",
    "ac": "acceptance_criteria",
}
_SECTION_LABEL = r"(context|background|requirements?|acceptance criterias?|acceptance criterion|ac)"
_HEADING_RE = re.compile(rf"^\s*(?:h[1-6]\.|#{{1,6}})\s*{_SECTION_LABEL}\s*$", re.I)
_BOLD_RE = re.compile(rf"^\s*\*{{1,2}}\s*{_SECTION_LABEL}\s*\*{{1,2}}\s*:?\s*$", re.I)
_COLON_RE = re.compile(rf"^\s*\*{{0,2}}{_SECTION_LABEL}\*{{0,2}}\s*:\s*(.*)$", re.I)
_ISSUE_KEY_RE = re.compile(r"\b[A-Z][A-Z0-9]+-\d+\b", re.I)


def parse_issue_keys(raw: str) -> list[str]:
    keys = []
    for match in _ISSUE_KEY_RE.findall(raw or ""):
        key = match.upper()
        if key not in keys:
            keys.append(key)
    if not keys:
        raise TestPlanError("Cần nhập ít nhất một Jira ticket key thuộc Epic.")
    if len(keys) > MAX_TICKETS:
        raise TestPlanError(f"Mỗi Test Plan hỗ trợ tối đa {MAX_TICKETS} Jira tickets.")
    return keys


def parse_confluence_urls(raw: str) -> list[str]:
    urls = []
    for line in re.split(r"[\r\n,]+", raw or ""):
        value = line.strip()
        if not value:
            continue
        parsed = urlparse(value)
        if parsed.scheme not in {"http", "https"} or not parsed.netloc:
            raise TestPlanError(f"Confluence URL không hợp lệ: {value}")
        if value not in urls:
            urls.append(value)
    if not urls:
        raise TestPlanError("Cần nhập ít nhất một link tài liệu Confluence của Epic.")
    if len(urls) > MAX_CONFLUENCE_PAGES:
        raise TestPlanError(f"Mỗi Test Plan hỗ trợ tối đa {MAX_CONFLUENCE_PAGES} trang Confluence.")
    return urls


def split_description_sections(description: str | None) -> dict:
    result = {
        "context": None,
        "requirement": None,
        "acceptance_criteria": None,
        "raw": description or "",
        "parsed": False,
    }
    buffers = {"context": [], "requirement": [], "acceptance_criteria": []}
    current = None
    for line in (description or "").splitlines():
        match = None
        trailing = ""
        for pattern in (_HEADING_RE, _BOLD_RE):
            found = pattern.match(line)
            if found:
                match = found.group(1)
                break
        if match is None:
            found = _COLON_RE.match(line)
            if found:
                match = found.group(1)
                trailing = found.group(2).strip()
        if match:
            current = SECTION_ALIASES.get(re.sub(r"\s+", " ", match.strip().lower()))
            result["parsed"] = True
            if current and trailing:
                buffers[current].append(trailing)
            continue
        if current:
            buffers[current].append(line)
    if result["parsed"]:
        for key, lines in buffers.items():
            value = "\n".join(lines).strip()
            result[key] = value or None
    return result


def _fetch_sources(issue_keys: list[str], confluence_urls: list[str]) -> tuple[list[dict], list[dict], list[str]]:
    issues = []
    pages = []
    warnings = []
    for key in issue_keys:
        try:
            issue = jsvc.get_issue(key)
            sections = split_description_sections(issue.get("description"))
            issue.update(sections)
            issues.append(issue)
            if not sections["parsed"]:
                warnings.append(
                    f"{key}: description chưa nhận diện đủ Context / Requirement / Acceptance Criteria; "
                    "bot đã dùng toàn bộ description làm nguồn."
                )
        except jsvc.JiraError as exc:
            warnings.append(f"{key}: không đọc được Jira ({exc}).")
    if not issues:
        raise TestPlanError("Không đọc được Jira ticket nào; chưa thể tạo Test Plan có căn cứ.")

    for url in confluence_urls:
        try:
            page = csvc.get_page_by_url(url, max_chars=14_000)
            pages.append(page)
        except (csvc.ConfluenceError, ValueError) as exc:
            warnings.append(f"Không đọc được Confluence {url} ({exc}).")
    if not pages:
        raise TestPlanError("Không đọc được tài liệu Confluence nào; chưa thể xác định scope của Epic.")
    return issues, pages, warnings


def _list(value) -> list:
    return value if isinstance(value, list) else []


def _text(value, default="") -> str:
    return str(value).strip() if value is not None else default


def normalize_content(content: dict, issues: list[dict], pages: list[dict]) -> dict:
    if not isinstance(content, dict):
        raise TestPlanError("Bot trả về Test Plan không đúng JSON object.")

    overview = content.get("project_overview") if isinstance(content.get("project_overview"), dict) else {}
    references = []
    supplied_urls = {page.get("url") for page in pages}
    for ref in _list(overview.get("references")):
        if not isinstance(ref, dict) or ref.get("url") not in supplied_urls:
            continue
        references.append({"label": _text(ref.get("label"), "Confluence reference"), "url": ref["url"]})
    if not references:
        references = [
            {"label": f"Requirement/Tech spec - {page.get('title') or 'Confluence'}", "url": page.get("url", "")}
            for page in pages
        ]

    normalized = {
        "project_overview": {
            "summary": [_text(item) for item in _list(overview.get("summary")) if _text(item)][:5],
            "references": references,
        },
        "features": [],
        "regression_candidates": [],
        "non_functional_tests": _text(content.get("non_functional_tests")),
        "other_scopes": _text(content.get("other_scopes")),
        "not_to_be_tested": [],
        "test_approach": _text(content.get("test_approach")),
        "test_design": [],
        "entry_criteria": [_text(item) for item in _list(content.get("entry_criteria")) if _text(item)],
        "exit_criteria": [_text(item) for item in _list(content.get("exit_criteria")) if _text(item)],
        "risks": [],
        "assumptions": [],
        "dependencies": [],
    }

    issue_urls = {issue.get("url") for issue in issues}
    for index, item in enumerate(_list(content.get("features")), 1):
        if not isinstance(item, dict):
            continue
        docs = item.get("docs") if item.get("docs") in issue_urls else ""
        normalized["features"].append({
            "no": index,
            "feature": _text(item.get("feature"), "Feature chưa đặt tên"),
            "sub_l1": _text(item.get("sub_l1")),
            "sub_l2": _text(item.get("sub_l2")),
            "status": "TODO",
            "quality_summary": "",
            "description": _text(item.get("description")),
            "docs": docs,
        })

    # Bảo đảm mỗi ticket đọc thành công xuất hiện ít nhất một lần trong scope.
    represented = {row["docs"] for row in normalized["features"]}
    for issue in issues:
        if issue.get("url") in represented:
            continue
        normalized["features"].append({
            "no": len(normalized["features"]) + 1,
            "feature": issue.get("summary") or issue.get("key"),
            "sub_l1": issue.get("key", ""),
            "sub_l2": "",
            "status": "TODO",
            "quality_summary": "",
            "description": (issue.get("requirement") or issue.get("description") or "")[:220],
            "docs": issue.get("url", ""),
        })

    for index, item in enumerate(_list(content.get("regression_candidates")), 1):
        if isinstance(item, dict):
            normalized["regression_candidates"].append({
                "no": index,
                "impacted_feature": _text(item.get("impacted_feature")),
                "description": _text(item.get("description")),
            })
    for item in _list(content.get("not_to_be_tested")):
        if isinstance(item, dict):
            normalized["not_to_be_tested"].append({
                "feature": _text(item.get("feature")), "reason": _text(item.get("reason")),
            })
    for item in _list(content.get("test_design")):
        if not isinstance(item, dict):
            continue
        entry = {
            "feature": _text(item.get("feature"), "Feature chưa đặt tên"),
            "requirement_overview": [_text(v) for v in _list(item.get("requirement_overview")) if _text(v)],
            "requirement_analysis": [_text(v) for v in _list(item.get("requirement_analysis")) if _text(v)],
            "happy_case": [],
            "unhappy_case": [],
        }
        for key in ("happy_case", "unhappy_case"):
            for case in _list(item.get(key)):
                if isinstance(case, dict) and _text(case.get("test_case")):
                    entry[key].append({
                        "test_case": _text(case.get("test_case")), "status": "TODO", "note": _text(case.get("note")),
                    })
        normalized["test_design"].append(entry)
    for key, fields in {
        "risks": ("risk", "mitigation", "contingency"),
        "assumptions": ("assumption", "impact"),
        "dependencies": ("dependency", "description", "tool"),
    }.items():
        for item in _list(content.get(key)):
            if isinstance(item, dict):
                normalized[key].append({field: _text(item.get(field)) for field in fields})

    if not normalized["project_overview"]["summary"]:
        normalized["project_overview"]["summary"] = [
            f"Kiểm thử phạm vi Epic dựa trên {len(issues)} Jira ticket đã đọc.",
            "Phạm vi và test design được đối chiếu với tài liệu Confluence do QE cung cấp.",
            "Kết quả hiện là bản thiết kế; trạng thái thực thi vẫn để TODO.",
        ]
    if not normalized["test_design"]:
        raise TestPlanError("Bot chưa tạo được mục Test Design; vui lòng thử lại với tài liệu rõ hơn.")
    return normalized


def parse_content_json(raw: str) -> dict:
    if len(raw or "") > MAX_CONTENT_JSON_CHARS:
        raise TestPlanError("Nội dung Test Plan vượt quá giới hạn cho phép.")
    text = (raw or "").strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text, flags=re.I)
        text = re.sub(r"\s*```$", "", text)
    try:
        value = json.loads(text)
    except json.JSONDecodeError as exc:
        raise TestPlanError(f"JSON Test Plan không hợp lệ tại dòng {exc.lineno}, cột {exc.colno}.") from None
    if not isinstance(value, dict):
        raise TestPlanError("JSON Test Plan phải là một object.")
    return value


def generate_test_plan(epic_key: str, epic_title: str, ticket_keys_raw: str, confluence_urls_raw: str) -> dict:
    epic_key = _text(epic_key).upper()
    epic_title = _text(epic_title)
    if not _ISSUE_KEY_RE.fullmatch(epic_key):
        raise TestPlanError("Epic key không hợp lệ, ví dụ: PCPOP-123456.")
    if not epic_title:
        raise TestPlanError("Cần nhập tên Epic để đặt tiêu đề Test Plan.")
    issue_keys = parse_issue_keys(ticket_keys_raw)
    urls = parse_confluence_urls(confluence_urls_raw)
    issues, pages, warnings = _fetch_sources(issue_keys, urls)
    raw = llm.generate_test_plan_content(epic_key, epic_title, issues, pages)
    content = normalize_content(parse_content_json(raw), issues, pages)
    return {
        "epic_key": epic_key,
        "epic_title": epic_title,
        "ticket_keys": issue_keys,
        "confluence_urls": urls,
        "issues": issues,
        "pages": pages,
        "warnings": warnings,
        "content": content,
        "content_json": json.dumps(content, ensure_ascii=False, indent=2),
    }


def validate_for_draft(content: dict) -> dict:
    # Progress fields are facts, not AI-authored content. Preserve the template's
    # TBD and force every generated execution status back to TODO.
    content.pop("quality_evaluation", None)
    if not isinstance(content.get("project_overview"), dict):
        raise TestPlanError("Thiếu Project overview.")
    if not _list(content.get("features")):
        raise TestPlanError("Test Plan chưa có feature scope.")
    if not _list(content.get("test_design")):
        raise TestPlanError("Test Plan chưa có Test Design.")
    for feature in _list(content.get("features")):
        if isinstance(feature, dict):
            feature["status"] = "TODO"
            feature["quality_summary"] = ""
    for design in _list(content.get("test_design")):
        if not isinstance(design, dict):
            continue
        for key in ("happy_case", "unhappy_case"):
            for case in _list(design.get(key)):
                if isinstance(case, dict):
                    case["status"] = "TODO"
    return content


def _load_fill_template():
    if not FILL_TEMPLATE_PATH.exists() or not TEMPLATE_PATH.exists():
        raise TestPlanError("Không tìm thấy Confluence template cache trong folder reference.")
    spec = importlib.util.spec_from_file_location("ce_test_plan_fill_template", FILL_TEMPLATE_PATH)
    module = importlib.util.module_from_spec(spec)
    try:
        spec.loader.exec_module(module)
    except ModuleNotFoundError as exc:
        raise TestPlanError("Thiếu dependency beautifulsoup4 để render Confluence template.") from exc
    return module.fill_template


def render_storage(content: dict, epic_title: str) -> str:
    fill_template = _load_fill_template()
    template_html = TEMPLATE_PATH.read_text(encoding="utf-8")
    return fill_template(template_html, validate_for_draft(content), f"Test Plan - {_text(epic_title)}")


def create_confluence_draft(content: dict, epic_title: str, space_key: str) -> dict:
    space_key = _text(space_key)
    if not space_key.startswith("~"):
        raise TestPlanError("Draft space phải là personal space key bắt đầu bằng '~'.")
    storage = render_storage(content, epic_title)
    return csvc.create_draft_page(space_key, f"Test Plan - {_text(epic_title)}", storage)


def _cell(value) -> str:
    return _text(value).replace("|", "\\|").replace("\n", "<br>")


def content_to_markdown(content: dict, epic_title: str) -> str:
    lines = [f"# Test Plan - {_text(epic_title)}", "", "## A. Introduction", "", "### A1. Project overview"]
    overview = content.get("project_overview") or {}
    lines.extend(f"- {_text(item)}" for item in _list(overview.get("summary")))
    if overview.get("references"):
        lines.extend(["", "**References:**"])
        lines.extend(f"- [{_text(ref.get('label'))}]({_text(ref.get('url'))})" for ref in overview["references"])
    lines.extend(["", "### A2. Summary status", "", "TODO", "", "### A3. Quality evaluation", "", "TBD"])
    lines.extend(["", "## C. Scope of Features Under Test", "", "### C1. New features to be tested", "",
                  "| No | Feature | Sub-feature L1 | Description | Status | Docs |", "|---:|---|---|---|---|---|"])
    for row in _list(content.get("features")):
        lines.append(f"| {_cell(row.get('no'))} | {_cell(row.get('feature'))} | {_cell(row.get('sub_l1'))} | {_cell(row.get('description'))} | TODO | {_cell(row.get('docs'))} |")
    lines.extend(["", "### C2. Regression test on impacted features"])
    for item in _list(content.get("regression_candidates")):
        lines.append(f"- **{_text(item.get('impacted_feature'))}:** {_text(item.get('description'))}")
    lines.extend(["", "### C3. Non-functional tests", "", _text(content.get("non_functional_tests"), "Chưa xác định."),
                  "", "### C4. Other scopes", "", _text(content.get("other_scopes"), "Chưa xác định."),
                  "", "## D. Test Approach and Test Design", "", "### D1. Test approach", "", _text(content.get("test_approach"))])
    for index, design in enumerate(_list(content.get("test_design")), 1):
        lines.extend(["", f"### D2.{index}. {_text(design.get('feature'))}", "", "**Requirement overview:**"])
        lines.extend(f"- {_text(item)}" for item in _list(design.get("requirement_overview")))
        lines.extend(["", "**Requirement analysis:**"])
        lines.extend(f"- {_text(item)}" for item in _list(design.get("requirement_analysis")))
        for label, key in (("Happy case", "happy_case"), ("Unhappy case", "unhappy_case")):
            cases = _list(design.get(key))
            if cases:
                lines.extend(["", f"**{label}:**"])
                lines.extend(f"{i}. {_text(case.get('test_case'))} — `TODO`" for i, case in enumerate(cases, 1))
    lines.extend(["", "## E. Entry and Exit Criteria", "", "### E1. Entry criteria"])
    lines.extend(f"- {_text(item)}" for item in _list(content.get("entry_criteria")))
    lines.extend(["", "### E2. Exit criteria"])
    lines.extend(f"- {_text(item)}" for item in _list(content.get("exit_criteria")))
    lines.extend(["", "## F. Risk, Dependencies and Assumptions", "", "### F1. Risk"])
    lines.extend(f"- **{_text(item.get('risk'))}** — Mitigation: {_text(item.get('mitigation'))}; Contingency: {_text(item.get('contingency'))}" for item in _list(content.get("risks")))
    lines.extend(["", "### F2. Assumption"])
    lines.extend(f"- **{_text(item.get('assumption'))}** — Impact: {_text(item.get('impact'))}" for item in _list(content.get("assumptions")))
    lines.extend(["", "### F3. Dependencies"])
    lines.extend(f"- **{_text(item.get('dependency'))}** — {_text(item.get('description'))} ({_text(item.get('tool'))})" for item in _list(content.get("dependencies")))
    return "\n".join(lines)
