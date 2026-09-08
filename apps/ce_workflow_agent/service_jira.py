"""Lớp service bọc jira_api.py cho web app — trả về dữ liệu đã chuẩn hoá, không print/exit."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent / "packages" / "ce_clients"))
import jira_api as jra  # noqa: E402  (load_env() chạy khi import)

JIRA_URL = jra.JIRA_URL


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


QC_PIC_FIELD = "customfield_10418"

# Quy ước checklist cho ticket Story: Description phải có đủ 3 phần, và phải có
# 1 comment "IMPACT ANALYSIS" — thiếu phần nào thì hiện icon cảnh báo trong /jira.
STORY_REQUIRED_SECTIONS = ["context", "requirement", "front-end technical", "acceptance criteria"]
STORY_IMPACT_ANALYSIS_MARKER = "impact analysis"


def _story_missing_format(description):
    text = (description or "").lower()
    return not all(section in text for section in STORY_REQUIRED_SECTIONS)


def _story_missing_impact_analysis(comments):
    return not any(STORY_IMPACT_ANALYSIS_MARKER in (c.get("body") or "").lower() for c in comments)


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
            missing_format = _story_missing_format(f.get("description"))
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
                severity=None, environments=None, epic_link=None):
    project_key = story_key.split("-")[0]
    try:
        bug_key = jra.create_issue(
            project_key, summary, description=description,
            issue_type="Bug", priority=priority, assignee=assignee,
            severity=severity, environments=environments, epic_link=epic_link,
        )
    except jra.JiraError as e:
        raise JiraError(str(e)) from None
    try:
        jra.link_issues(bug_key, story_key, link_type="Relates")
    except Exception as e:
        return bug_key, f"Đã tạo bug {bug_key} nhưng link tới {story_key} thất bại: {e}"
    return bug_key, None
