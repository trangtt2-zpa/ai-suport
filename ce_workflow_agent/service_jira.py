"""Lớp service bọc jira_api.py cho web app — trả về dữ liệu đã chuẩn hoá, không print/exit."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import jira_api as jra  # noqa: E402  (load_env() chạy khi import)

JIRA_URL = jra.JIRA_URL


class JiraError(Exception):
    pass


def _person(p, empty="Unassigned"):
    return (p or {}).get("displayName") or (p or {}).get("name") or empty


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
            fields="summary,description,status,priority,issuetype,assignee,reporter,created,updated,comment",
        )
    except jra.JiraError as e:
        raise JiraError(str(e)) from None
    return _normalize_issue(raw)


QC_PIC_FIELD = "customfield_10418"


def search(jql, max_results=50, start_at=0):
    try:
        raw = jra.search(
            jql, max_results=max_results, start_at=start_at,
            fields=f"summary,status,assignee,priority,issuetype,updated,{QC_PIC_FIELD}",
        )
    except jra.JiraError as e:
        raise JiraError(str(e)) from None
    issues = []
    for it in raw.get("issues", []):
        f = it.get("fields", {})
        issues.append({
            "key": it.get("key"),
            "summary": f.get("summary", ""),
            "status": (f.get("status") or {}).get("name", ""),
            "priority": (f.get("priority") or {}).get("name", ""),
            "issue_type": (f.get("issuetype") or {}).get("name", ""),
            "assignee": _person(f.get("assignee")),
            "qc_pic": _person(f.get(QC_PIC_FIELD), empty="—"),
            "url": f"{JIRA_URL}/browse/{it.get('key')}",
        })
    return {"total": raw.get("total", len(issues)), "issues": issues}


def add_comment(key, body):
    try:
        return jra.add_comment(key, body)
    except jra.JiraError as e:
        raise JiraError(str(e)) from None
