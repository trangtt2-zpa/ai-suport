#!/usr/bin/env python3
"""Minimal read-only GitLab REST client for merge request analysis."""

from __future__ import annotations

import json
import os
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode
from urllib.request import Request, urlopen


def load_env() -> None:
    env_path = Path(__file__).resolve().parent.parent.parent / ".env"
    if not env_path.exists():
        return
    for line in env_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        os.environ.setdefault(key.strip(), value.strip())


load_env()

GITLAB_URL = os.getenv("GITLAB_URL", "https://gitlab.zalopay.vn").rstrip("/")
GITLAB_API_TOKEN = os.getenv("GITLAB_API_TOKEN", "").strip()
GITLAB_API_TIMEOUT_SECONDS = max(
    5,
    min(60, int(os.getenv("GITLAB_API_TIMEOUT_SECONDS", "20"))),
)


class GitLabError(Exception):
    pass


def configured() -> bool:
    return bool(GITLAB_URL and GITLAB_API_TOKEN)


def _call(path: str, params: dict | None = None):
    url = f"{GITLAB_URL}/api/v4{path}"
    if params:
        url += "?" + urlencode(params)
    headers = {
        "Accept": "application/json",
        "User-Agent": "ce-quality-time-machine/1.0",
    }
    if GITLAB_API_TOKEN:
        headers["PRIVATE-TOKEN"] = GITLAB_API_TOKEN
    request = Request(url, headers=headers)
    try:
        with urlopen(request, timeout=GITLAB_API_TIMEOUT_SECONDS) as response:
            raw = response.read()
    except HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")[:500]
        if exc.code == 401:
            raise GitLabError("GitLab token không hợp lệ hoặc đã hết hạn.") from None
        if exc.code == 403:
            raise GitLabError("GitLab từ chối quyền đọc project hoặc Merge Request.") from None
        if exc.code == 404:
            raise GitLabError("Không tìm thấy project hoặc Merge Request trên GitLab.") from None
        raise GitLabError(f"GitLab API lỗi HTTP {exc.code}: {detail}") from None
    except (URLError, TimeoutError) as exc:
        raise GitLabError(f"Không kết nối được GitLab API: {exc}") from None
    try:
        return json.loads(raw) if raw else {}
    except json.JSONDecodeError:
        raise GitLabError("GitLab API trả về dữ liệu không hợp lệ.") from None


def get_merge_request(project_path: str, iid: int) -> dict:
    project = quote(project_path, safe="")
    result = _call(f"/projects/{project}/merge_requests/{int(iid)}")
    if not isinstance(result, dict):
        raise GitLabError("GitLab không trả về metadata Merge Request hợp lệ.")
    return result


def list_merge_request_diffs(project_path: str, iid: int, per_page: int = 50) -> list[dict]:
    project = quote(project_path, safe="")
    result = _call(
        f"/projects/{project}/merge_requests/{int(iid)}/diffs",
        params={"page": 1, "per_page": max(1, min(100, int(per_page)))},
    )
    if not isinstance(result, list):
        raise GitLabError("GitLab không trả về danh sách diff hợp lệ.")
    return [item for item in result if isinstance(item, dict)]
