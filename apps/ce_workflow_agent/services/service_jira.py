"""Lớp service bọc jira_api.py cho web app — trả về dữ liệu đã chuẩn hoá, không print/exit."""

import html
import json
import os
import re
import sys
from app_paths import REPO_ROOT
from urllib.parse import urlparse

sys.path.insert(0, str(REPO_ROOT / "packages" / "ce_clients"))
import jira_api as jra  # noqa: E402  (load_env() chạy khi import)

JIRA_URL = jra.JIRA_URL
CONFLUENCE_HOST = urlparse(
    os.getenv("CONFLUENCE_URL", "https://confluence.zalopay.vn")
).hostname
_URL_RE = re.compile(r'https?://[^\s<>"\']+', re.IGNORECASE)


class JiraError(Exception):
    pass


def _person(p, empty="Unassigned"):
    return (p or {}).get("displayName") or (p or {}).get("name") or empty


def _username(p):
    return (p or {}).get("name") or ""


def _normalize_issue(raw):
    f = raw.get("fields", {})
    comments = []
    for c in f.get("comment", {}).get("comments", []):
        comments.append({
            "id": c.get("id"),
            "author": _person(c.get("author")),
            "body": c.get("body", ""),
            "created": c.get("created", ""),
        })
    return {
        "key": raw.get("key"),
        "summary": f.get("summary", ""),
        "description": f.get("description") or "",
        "status": (f.get("status") or {}).get("name", ""),
        "priority": (f.get("priority") or {}).get("name", ""),
        "issue_type": (f.get("issuetype") or {}).get("name", ""),
        "assignee": _person(f.get("assignee")),
        "assignee_username": _username(f.get("assignee")),
        "epic_link": f.get("customfield_10101") or "",
        "reporter": _person(f.get("reporter")),
        "created": f.get("created", ""),
        "updated": f.get("updated", ""),
        "comments": comments,
        "url": f"{JIRA_URL}/browse/{raw.get('key')}",
    }


def get_issue(key):
    try:
        raw = jra.get_issue(
            key,
            fields="summary,description,status,priority,issuetype,assignee,reporter,created,updated,comment,customfield_10101",
        )
    except jra.JiraError as e:
        raise JiraError(str(e)) from None
    return _normalize_issue(raw)


_CICD_LINK_INWARD = "is deployed by"
_CICD_KEY_RE = re.compile(r"^([A-Z][A-Z0-9]*)-(\d+)$")


def get_latest_cicd_link(issue_key):
    """Tìm link "is deployed by" mới nhất của issue tới 1 ticket CICD-* (release ticket).

    Mỗi lần deploy tạo 1 issue link loại "Deployed" mới trỏ tới 1 ticket bên project
    CICD (ví dụ CICD-279165, summary "Release ticket - project [...] version [...]") —
    1 issue có thể có nhiều link này (1 lần mỗi lần release). "Mới nhất" = key CICD có
    số thứ tự lớn nhất, vì Jira key tăng dần theo thời gian tạo issue.

    Trả về None nếu issue không có link "is deployed by" nào.
    """
    try:
        raw = jra.get_issue(issue_key, fields="issuelinks")
    except jra.JiraError as e:
        raise JiraError(str(e)) from None
    links = (raw.get("fields") or {}).get("issuelinks") or []
    candidates = []
    for link in links:
        if (link.get("type") or {}).get("inward") != _CICD_LINK_INWARD:
            continue
        linked = link.get("inwardIssue")
        if not linked:
            continue
        m = _CICD_KEY_RE.match(linked.get("key", ""))
        if not m:
            continue
        candidates.append((int(m.group(2)), linked))
    if not candidates:
        return None
    candidates.sort(key=lambda c: c[0])
    linked = candidates[-1][1]
    return {
        "key": linked.get("key"),
        "summary": (linked.get("fields") or {}).get("summary", ""),
        "url": f"{JIRA_URL}/browse/{linked.get('key')}",
    }


def extract_confluence_links(value):
    """Extract configured Confluence URLs from Jira text or rich-text payloads."""
    if value is None:
        return []
    text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
    links = []
    seen = set()
    for match in _URL_RE.findall(html.unescape(text)):
        url = match.rstrip("|]),.;}>\\")
        try:
            host = (urlparse(url).hostname or "").lower()
        except ValueError:
            continue
        if host != (CONFLUENCE_HOST or "").lower() or url in seen:
            continue
        seen.add(url)
        links.append(url)
    return links


def _search_epic_children(jql, max_results):
    """Search Epic children while retaining description/comments for source discovery."""
    try:
        raw = jra.search(
            jql,
            max_results=max_results,
            fields="summary,description,status,priority,issuetype,assignee,reporter,created,updated,comment",
        )
    except jra.JiraError as e:
        raise JiraError(str(e)) from None
    issues = [_normalize_issue(item) for item in raw.get("issues", [])]
    return {"total": raw.get("total", len(issues)), "issues": issues}


def _confluence_sources(issue):
    sources = []
    for url in extract_confluence_links(issue.get("description")):
        sources.append({"url": url, "ticket_key": issue.get("key"), "field": "description"})
    for comment in issue.get("comments") or []:
        for url in extract_confluence_links(comment.get("body")):
            sources.append({"url": url, "ticket_key": issue.get("key"), "field": "comment"})
    return sources


def get_epic_scope(epic_key, max_results=200):
    """Read an Epic and its direct Jira children without changing Jira state."""
    key = (epic_key or "").strip().upper()
    if not re.fullmatch(r"[A-Z][A-Z0-9]+-\d+", key):
        raise JiraError("Epic key không hợp lệ, ví dụ: PCPOP-123456.")
    epic = get_issue(key)
    if epic.get("issue_type") and epic["issue_type"].strip().lower() != "epic":
        raise JiraError(f"{key} có issue type '{epic['issue_type']}', không phải Epic.")

    queries = [
        f'"Epic Link" = {key} ORDER BY key ASC',
        f'parent = {key} ORDER BY key ASC',
    ]
    result = None
    errors = []
    for jql in queries:
        try:
            candidate = _search_epic_children(jql, max_results=max_results)
            if candidate["issues"]:
                result = candidate
                break
            if result is None:
                result = candidate
        except JiraError as exc:
            errors.append(str(exc))
    if result is None:
        raise JiraError(errors[-1] if errors else f"Không thể đọc tickets thuộc Epic {key}.")

    confluence_sources = []
    confluence_urls = []
    seen_urls = set()
    for issue in [epic, *result["issues"]]:
        for source in _confluence_sources(issue):
            if source["url"] not in seen_urls:
                seen_urls.add(source["url"])
                confluence_urls.append(source["url"])
            confluence_sources.append(source)

    return {
        "key": key,
        "name": epic.get("summary") or key,
        "url": epic.get("url"),
        "issue_type": epic.get("issue_type"),
        "tickets": result["issues"],
        "total": result.get("total", len(result["issues"])),
        "truncated": result.get("total", 0) > len(result["issues"]),
        "confluence_urls": confluence_urls,
        "confluence_sources": confluence_sources,
    }


QC_PIC_FIELD = "customfield_10418"

# Quy ước checklist cho ticket Story: Description phải có đủ 5 phần (Context / Requirement /
# Back-end Technical / Front-end Technical / Acceptance Criteria), và phải có 1 comment "IMPACT
# ANALYSIS" — thiếu phần nào thì hiện icon cảnh báo trong /jira. CHỈ áp dụng cho type "Story" —
# đã thử mở rộng sang mọi issue type (2026-08-13, phát hiện thiếu cảnh báo ở PCPOP-156197, issue
# type Task) nhưng người vận hành yêu cầu quay lại giới hạn Story-only ngay sau đó; "back-end
# technical" vẫn được giữ lại trong danh sách phần bắt buộc (trước đó thiếu, chỉ đòi "front-end
# technical") vì đó là 1 gap thật riêng biệt với phạm vi issue type.
REQUIRED_DESCRIPTION_SECTIONS = [
    "context", "requirement", "back-end technical", "front-end technical", "acceptance criteria",
]
# Dùng stem "impact analys" (regex, không match chuỗi cố định) thay vì đòi đúng "impact
# analysis" — phát hiện thật PCPOP-151437: comment IA thật có tiêu đề gõ nhầm "Impact Analysic"
# (thiếu chữ "s"), khiến match cứng cũ báo sai "thiếu IA" dù comment đã có. Stem này vẫn khớp
# Analysis/Analysic/Analyses và cho phép khoảng trắng/xuống dòng linh hoạt giữa 2 từ, nhưng không
# lỏng tới mức khớp nhầm văn bản không liên quan.
STORY_IMPACT_ANALYSIS_PATTERN = re.compile(r"impact\s+analys", re.IGNORECASE)


def _missing_required_sections(description):
    text = (description or "").lower()
    return not all(section in text for section in REQUIRED_DESCRIPTION_SECTIONS)


def _story_missing_impact_analysis(comments):
    return not any(
        STORY_IMPACT_ANALYSIS_PATTERN.search(c.get("body") or "") for c in comments
    )


def search(jql, max_results=50, start_at=0):
    try:
        raw = jra.search(
            jql, max_results=max_results, start_at=start_at,
            fields=f"summary,status,assignee,priority,issuetype,updated,description,comment,{QC_PIC_FIELD},customfield_10101",
        )
    except jra.JiraError as e:
        raise JiraError(str(e)) from None
    issues = []
    for it in raw.get("issues", []):
        f = it.get("fields", {})
        issue_type = (f.get("issuetype") or {}).get("name", "")
        missing_format = missing_impact_analysis = False
        if issue_type == "Story":
            missing_format = _missing_required_sections(f.get("description"))
            comments = f.get("comment", {}).get("comments", [])
            missing_impact_analysis = _story_missing_impact_analysis(comments)
        issues.append({
            "key": it.get("key"),
            "summary": f.get("summary", ""),
            "status": (f.get("status") or {}).get("name", ""),
            "priority": (f.get("priority") or {}).get("name", ""),
            "issue_type": issue_type,
            "assignee": _person(f.get("assignee")),
            "assignee_username": _username(f.get("assignee")),
            "epic_link": f.get("customfield_10101") or "",
            "qc_pic": _person(f.get(QC_PIC_FIELD), empty="—"),
            "url": f"{JIRA_URL}/browse/{it.get('key')}",
            "missing_format": missing_format,
            "missing_impact_analysis": missing_impact_analysis,
        })
    return {"total": raw.get("total", len(issues)), "issues": issues}


def add_comment(key, body):
    try:
        return jra.add_comment(key, body)
    except jra.JiraError as e:
        raise JiraError(str(e)) from None


def report_bug(story_key, summary, description, priority=None, assignee=None,
                severity=None, environments=None, epic_link=None, sub_domain=None):
    project_key = story_key.split("-")[0]
    try:
        bug_key = jra.create_issue(
            project_key, summary, description=description,
            issue_type="Bug", priority=priority, assignee=assignee,
            severity=severity, environments=environments, epic_link=epic_link,
            sub_domain=sub_domain,
        )
    except jra.JiraError as e:
        raise JiraError(str(e)) from None
    try:
        jra.link_issues(bug_key, story_key, link_type="Relates")
    except Exception as e:
        return bug_key, f"Đã tạo bug {bug_key} nhưng link tới {story_key} thất bại: {e}"
    return bug_key, None


def issue_statuses(keys):
    """{key: {"status": tên trạng thái, "done": đã Resolved/Closed}} cho các issue — "done" khi
    statusCategory là "done" hoặc đã có resolution. Issue không còn trên Jira thì không có trong kết quả."""
    keys = [k for k in keys if k]
    if not keys:
        return {}
    try:
        raw = jra.search(f"key in ({','.join(keys)})", max_results=len(keys),
                         fields="status,resolution", validate_query=False)
    except jra.JiraError as e:
        raise JiraError(str(e)) from None
    out = {}
    for it in raw.get("issues", []):
        f = it.get("fields", {})
        status = f.get("status") or {}
        done = (status.get("statusCategory") or {}).get("key") == "done" or bool(f.get("resolution"))
        out[it.get("key")] = {"status": status.get("name", ""), "done": done}
    return out
