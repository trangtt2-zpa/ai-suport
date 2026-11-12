#!/usr/bin/env python3
"""Confluence REST API CLI — Zalopay CE Team (Confluence Data Center, Personal Access Token / Bearer auth)"""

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

CONFLUENCE_URL = os.getenv("CONFLUENCE_URL", "https://confluence.zalopay.vn").rstrip("/")
CONFLUENCE_API_TOKEN = os.getenv("CONFLUENCE_API_TOKEN", "")


class ConfluenceError(Exception):
    pass


def _call(path, params=None, method="GET", body=None, timeout=20):
    url = f"{CONFLUENCE_URL}{path}"
    if params:
        url += "?" + urllib.parse.urlencode(params)
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req = urllib.request.Request(
        url,
        data=data,
        method=method,
        headers={
            "Authorization": f"Bearer {CONFLUENCE_API_TOKEN}",
            "Accept": "application/json",
            "Content-Type": "application/json",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read()
            return json.loads(raw) if raw else {}
    except urllib.error.HTTPError as e:
        detail = e.read().decode("utf-8", errors="replace")
        raise ConfluenceError(f"HTTP {e.code}: {detail[:500]}") from None


# ── Core operations ───────────────────────────────────────────────────────

def search(cql, limit=10, expand=None):
    params = {"cql": cql, "limit": limit}
    if expand:
        params["expand"] = expand
    return _call("/rest/api/content/search", params=params)


def search_pages(text_query, limit=5, spaces=("PD", "DOCS")):
    """Tìm trang (type=page) chứa từ khóa — giới hạn trong các space cho trước.

    Mặc định chỉ tìm trong PD (PRD) và DOCS (technical docs) — 2 space chứa
    toàn bộ tài liệu domain CE theo kb-customer-experience.md. Giới hạn này
    tránh search tràn sang space khác (có thể chứa nội dung không liên quan
    hoặc nhạy cảm) khi câu hỏi mơ hồ khiến CQL fuzzy match match nhầm.
    """
    safe_query = text_query.replace('"', '\\"')
    cql = f'type = page AND text ~ "{safe_query}"'
    if spaces:
        space_list = ", ".join(spaces)
        cql += f" AND space in ({space_list})"
    return search(cql, limit=limit)


def get_page(page_id, expand="body.storage,space"):
    return _call(f"/rest/api/content/{page_id}", params={"expand": expand})


def create_page(space_key, title, storage_value, status="draft"):
    payload = {
        "type": "page",
        "title": title,
        "space": {"key": space_key},
        "body": {
            "storage": {
                "value": storage_value,
                "representation": "storage",
            }
        },
    }
    if status:
        payload["status"] = status
    return _call("/rest/api/content", method="POST", body=payload, timeout=30)


# ── CLI ─────────────────────────────────────────────────────────────────────

def ok(data):
    print(json.dumps(data, ensure_ascii=False, indent=2, default=str))


def err(msg):
    print(json.dumps({"error": msg}, ensure_ascii=False), file=sys.stderr)
    sys.exit(1)


def cmd_search(args):
    try:
        ok(search_pages(args.query, limit=args.limit))
    except ConfluenceError as e:
        err(str(e))


def cmd_get_page(args):
    try:
        ok(get_page(args.page_id, expand=args.expand))
    except ConfluenceError as e:
        err(str(e))


def main():
    if not CONFLUENCE_API_TOKEN:
        err("CONFLUENCE_API_TOKEN chưa được set. Thêm vào file .env.")

    p = argparse.ArgumentParser(description="Confluence REST API CLI — Zalopay CE")
    sub = p.add_subparsers(dest="cmd", required=True)

    sp = sub.add_parser("search")
    sp.add_argument("--query", required=True)
    sp.add_argument("--limit", type=int, default=5)

    sp = sub.add_parser("get-page")
    sp.add_argument("--page-id", required=True)
    sp.add_argument("--expand", default="body.storage,space")

    args = p.parse_args()

    {
        "search": cmd_search,
        "get-page": cmd_get_page,
    }[args.cmd](args)


if __name__ == "__main__":
    main()
