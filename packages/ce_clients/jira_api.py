#!/usr/bin/env python3
"""Jira REST API CLI — Zalopay CE Team (Jira Data Center, Personal Access Token / Bearer auth)"""

import os
import sys
import json
import argparse
import urllib.request
import urllib.error
import urllib.parse
from pathlib import Path


def load_env():
    env_path = Path(__file__).resolve().parent.parent.parent / ".env"
    if env_path.exists():
        for line in env_path.read_text().splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                key, _, value = line.partition("=")
                key = key.strip()
                value = value.strip()
                if key not in os.environ:
                    os.environ[key] = value


load_env()

JIRA_URL = os.getenv("JIRA_URL", "https://jira.zalopay.vn").rstrip("/")
JIRA_API_TOKEN = os.getenv("JIRA_API_TOKEN", "")


class JiraError(Exception):
    pass


def _call(method, path, params=None, body=None):
    """Gọi Jira REST API (Data Center) — auth bằng Personal Access Token qua Bearer."""
    url = f"{JIRA_URL}{path}"
    if params:
        url += "?" + urllib.parse.urlencode(params)
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req = urllib.request.Request(
        url,
        data=data,
        method=method,
        headers={
            "Authorization": f"Bearer {JIRA_API_TOKEN}",
            "Accept": "application/json",
            "Content-Type": "application/json",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            raw = resp.read()
            return json.loads(raw) if raw else {}
    except urllib.error.HTTPError as e:
        detail = e.read().decode("utf-8", errors="replace")
        raise JiraError(f"HTTP {e.code}: {detail[:500]}") from None


# ── Core operations ───────────────────────────────────────────────────────

def get_issue(key, fields=None, expand=None):
    params = {}
    if fields:
        params["fields"] = fields
    if expand:
        params["expand"] = expand
    return _call("GET", f"/rest/api/2/issue/{key}", params=params or None)


def search(jql, max_results=50, fields=None, start_at=0, validate_query=True):
    params = {"jql": jql, "maxResults": max_results, "startAt": start_at}
    if fields:
        params["fields"] = fields
    if not validate_query:
        # Key không tồn tại (bị xoá) chỉ thành cảnh báo thay vì lỗi 400 cho cả câu JQL.
        params["validateQuery"] = "false"
    return _call("GET", "/rest/api/2/search", params=params)


def add_comment(key, body):
    return _call("POST", f"/rest/api/2/issue/{key}/comment", body={"body": body})


def get_transitions(key):
    return _call("GET", f"/rest/api/2/issue/{key}/transitions")


def transition_issue(key, transition_id):
    return _call("POST", f"/rest/api/2/issue/{key}/transitions",
                 body={"transition": {"id": transition_id}})


WORKSTREAM_FIELD = "customfield_12104"  # xác nhận thật qua createmeta PCPOP/Bug, 2026-09-07
SUB_DOMAIN_FIELD = "customfield_13711"  # field Sub Domain (select): CS Tool -> "Internal Tool", in-app -> "Help Center"
SEVERITY_FIELD = "customfield_11102"  # xác nhận thật qua createmeta PCPOP/Bug, 2026-09-08
ENVIRONMENTS_FIELD = "customfield_13800"  # "Bug in Environments", xác nhận thật 2026-09-08
EPIC_LINK_FIELD = "customfield_10101"  # "Epic Link", xác nhận thật 2026-09-08


def create_issue(project_key, summary, description="", issue_type="Bug",
                  priority=None, assignee=None, workstream="User Operation",
                  severity=None, environments=None, epic_link=None, sub_domain=None):
    fields = {
        "project": {"key": project_key},
        "summary": summary,
        "issuetype": {"name": issue_type},
    }
    if description:
        fields["description"] = description
    if priority:
        fields["priority"] = {"name": priority}
    if assignee:
        fields["assignee"] = {"name": assignee}
    if workstream:
        fields[WORKSTREAM_FIELD] = {"value": workstream}
    if severity:
        fields[SEVERITY_FIELD] = {"value": severity}
    if environments:
        fields[ENVIRONMENTS_FIELD] = [{"value": environments}]
    if epic_link:
        fields[EPIC_LINK_FIELD] = epic_link
    if sub_domain:
        fields[SUB_DOMAIN_FIELD] = {"value": sub_domain}
    result = _call("POST", "/rest/api/2/issue", body={"fields": fields})
    return result.get("key")


def link_issues(from_key, to_key, link_type="Relates"):
    _call("POST", "/rest/api/2/issueLink", body={
        "type": {"name": link_type},
        "inwardIssue": {"key": from_key},
        "outwardIssue": {"key": to_key},
    })


# ── CLI ─────────────────────────────────────────────────────────────────────

def ok(data):
    print(json.dumps(data, ensure_ascii=False, indent=2, default=str))


def err(msg):
    print(json.dumps({"error": msg}, ensure_ascii=False), file=sys.stderr)
    sys.exit(1)


def cmd_get_issue(args):
    try:
        ok(get_issue(args.key, fields=args.fields, expand=args.expand))
    except JiraError as e:
        err(str(e))


def cmd_search(args):
    try:
        ok(search(args.jql, max_results=args.max_results, fields=args.fields))
    except JiraError as e:
        err(str(e))


def cmd_add_comment(args):
    try:
        ok(add_comment(args.key, args.body))
    except JiraError as e:
        err(str(e))


def cmd_get_transitions(args):
    try:
        ok(get_transitions(args.key))
    except JiraError as e:
        err(str(e))


def cmd_transition(args):
    try:
        ok(transition_issue(args.key, args.transition_id))
    except JiraError as e:
        err(str(e))


def cmd_create_issue(args):
    try:
        key = create_issue(args.project, args.summary, description=args.description,
                            issue_type=args.issue_type, priority=args.priority,
                            assignee=args.assignee, workstream=args.workstream,
                            severity=args.severity, environments=args.environments,
                            epic_link=args.epic_link)
        ok({"key": key})
    except JiraError as e:
        err(str(e))


def cmd_link_issues(args):
    try:
        link_issues(args.from_key, args.to_key, link_type=args.link_type)
        ok({"linked": True})
    except JiraError as e:
        err(str(e))


def main():
    if not JIRA_API_TOKEN:
        err("JIRA_API_TOKEN chưa được set. Thêm vào file .env.")

    p = argparse.ArgumentParser(description="Jira REST API CLI — Zalopay CE")
    sub = p.add_subparsers(dest="cmd", required=True)

    sp = sub.add_parser("get-issue")
    sp.add_argument("--key", required=True)
    sp.add_argument("--fields", default=None)
    sp.add_argument("--expand", default=None)

    sp = sub.add_parser("search")
    sp.add_argument("--jql", required=True)
    sp.add_argument("--max-results", type=int, default=50)
    sp.add_argument("--fields", default=None)

    sp = sub.add_parser("add-comment")
    sp.add_argument("--key", required=True)
    sp.add_argument("--body", required=True)

    sp = sub.add_parser("get-transitions")
    sp.add_argument("--key", required=True)

    sp = sub.add_parser("transition")
    sp.add_argument("--key", required=True)
    sp.add_argument("--transition-id", required=True)

    sp = sub.add_parser("create-issue")
    sp.add_argument("--project", required=True)
    sp.add_argument("--summary", required=True)
    sp.add_argument("--description", default="")
    sp.add_argument("--issue-type", default="Bug")
    sp.add_argument("--priority", default=None)
    sp.add_argument("--assignee", default=None)
    sp.add_argument("--workstream", default="User Operation")
    sp.add_argument("--severity", default=None)
    sp.add_argument("--environments", default=None)
    sp.add_argument("--epic-link", default=None)

    sp = sub.add_parser("link-issues")
    sp.add_argument("--from-key", required=True)
    sp.add_argument("--to-key", required=True)
    sp.add_argument("--link-type", default="Relates")

    args = p.parse_args()

    {
        "get-issue": cmd_get_issue,
        "search": cmd_search,
        "add-comment": cmd_add_comment,
        "get-transitions": cmd_get_transitions,
        "transition": cmd_transition,
        "create-issue": cmd_create_issue,
        "link-issues": cmd_link_issues,
    }[args.cmd](args)


if __name__ == "__main__":
    main()
