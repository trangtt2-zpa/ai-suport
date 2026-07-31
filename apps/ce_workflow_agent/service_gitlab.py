"""Read-only GitLab Merge Request context for Quality Time Machine."""

from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path
from urllib.parse import unquote, urlsplit


sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent / "packages" / "ce_clients"))
import gitlab_api as glapi  # noqa: E402


MAX_DIFF_FILES = max(1, min(100, int(os.getenv("QTM_GITLAB_MAX_DIFF_FILES", "50"))))
MAX_CONTEXT_CHARS = 12000
MAX_DESCRIPTION_CHARS = 1800
MAX_DIFF_CHARS_PER_FILE = 2200
MAX_FILE_LIST_CHARS = 3000
CONTEXT_MARKER = "GITLAB_MR_CONTEXT_V1"

_PROJECT_SEGMENT = re.compile(r"^[A-Za-z0-9_.-]+$")
_SHORTHAND = re.compile(
    r"(?P<project>[A-Za-z0-9_.-]+(?:/[A-Za-z0-9_.-]+)+)!(?P<iid>[1-9]\d*)"
)
_SENSITIVE_LINE = re.compile(
    r"(?i)(?:password|passwd|secret|private[_-]?key|api[_-]?key|access[_-]?token|"
    r"api[_-]?token|authorization|client[_-]?secret)\s*[:=]"
)
_TOKEN_LITERAL = re.compile(r"\bglpat-[A-Za-z0-9_-]{8,}\b")
_CREDENTIAL_URL = re.compile(r"://[^/\s:@]+:[^@\s/]+@")
_MR_URL_IN_TEXT = re.compile(
    r"https?://[^\s<>'\"|)\]}]+/-/merge_requests/[1-9]\d*",
    re.IGNORECASE,
)


class GitLabMergeRequestError(Exception):
    pass


def status() -> dict:
    return {
        "configured": glapi.configured(),
        "url": glapi.GITLAB_URL,
        "max_diff_files": MAX_DIFF_FILES,
    }


def _validate_project(project: str) -> str:
    project = unquote(project).strip("/")
    segments = project.split("/")
    if len(segments) < 2 or any(
        not segment
        or segment in {".", ".."}
        or not _PROJECT_SEGMENT.fullmatch(segment)
        for segment in segments
    ):
        raise GitLabMergeRequestError("Project path trong Merge Request không hợp lệ.")
    return "/".join(segments)


def parse_merge_request_reference(reference: str) -> tuple[str, int, str]:
    reference = (reference or "").strip()
    if not reference:
        raise GitLabMergeRequestError("Hãy nhập URL hoặc project!IID của Merge Request.")

    shorthand = _SHORTHAND.fullmatch(reference)
    if shorthand:
        project = _validate_project(shorthand.group("project"))
        iid = int(shorthand.group("iid"))
        return project, iid, f"{glapi.GITLAB_URL}/{project}/-/merge_requests/{iid}"

    parsed = urlsplit(reference)
    base = urlsplit(glapi.GITLAB_URL)
    if (
        parsed.scheme not in {"http", "https"}
        or parsed.scheme != base.scheme
        or parsed.netloc.lower() != base.netloc.lower()
        or parsed.username
        or parsed.password
    ):
        raise GitLabMergeRequestError(
            f"Merge Request phải thuộc GitLab đã cấu hình: {glapi.GITLAB_URL}"
        )
    match = re.fullmatch(r"/(.+?)/-/merge_requests/([1-9]\d*)/?", parsed.path)
    if not match:
        raise GitLabMergeRequestError(
            "URL Merge Request không đúng format /<group>/<project>/-/merge_requests/<iid>."
        )
    project = _validate_project(match.group(1))
    iid = int(match.group(2))
    return project, iid, f"{glapi.GITLAB_URL}/{project}/-/merge_requests/{iid}"


def _comment_text(body: object) -> str:
    if isinstance(body, str):
        return body
    try:
        return json.dumps(body, ensure_ascii=False)
    except (TypeError, ValueError):
        return str(body or "")


def _references_from_comment(comment: dict) -> list[str]:
    body = _comment_text(comment.get("body"))
    candidates = [match.group(0) for match in _MR_URL_IN_TEXT.finditer(body)]
    candidates.extend(match.group(0) for match in _SHORTHAND.finditer(body))
    references = []
    for candidate in candidates:
        try:
            _project, _iid, canonical = parse_merge_request_reference(candidate)
        except GitLabMergeRequestError:
            continue
        if canonical not in references:
            references.append(canonical)
    return references


def _ordered_comments(issue: dict) -> list[dict]:
    comments = [
        item for item in (issue.get("comments") or [])
        if isinstance(item, dict)
    ]
    ordered = sorted(
        enumerate(comments),
        key=lambda pair: (
            str(pair[1].get("created") or ""),
            pair[0],
        ),
        reverse=True,
    )
    return [comment for _index, comment in ordered]


def find_impact_analysis_merge_requests(issue: dict) -> list[str]:
    """Return MR references from the newest Impact Analysis comment containing links."""
    for comment in _ordered_comments(issue):
        body = _comment_text(comment.get("body"))
        if "impact analysis" not in body.lower():
            continue
        references = _references_from_comment(comment)
        if references:
            return references
    return []


def find_issue_merge_requests(issue: dict) -> tuple[list[str], str]:
    """Find MR references, preferring Impact Analysis then any Jira comment."""
    impact_references = find_impact_analysis_merge_requests(issue)
    if impact_references:
        return impact_references, "impact_analysis"

    for comment in _ordered_comments(issue):
        references = _references_from_comment(comment)
        if references:
            return references, "all_comments"
    return [], ""


def _safe_text(value: object, limit: int) -> str:
    lines = []
    for raw_line in str(value or "").replace("\x00", "").splitlines():
        if (
            "-----BEGIN " in raw_line
            or _SENSITIVE_LINE.search(raw_line)
            or _TOKEN_LITERAL.search(raw_line)
            or _CREDENTIAL_URL.search(raw_line)
        ):
            lines.append("[REDACTED potentially sensitive line]")
        else:
            lines.append(raw_line.rstrip())
    return "\n".join(lines).strip()[:limit]


def _file_flag(diff: dict) -> str:
    if diff.get("new_file"):
        return "added"
    if diff.get("deleted_file"):
        return "deleted"
    if diff.get("renamed_file"):
        return "renamed"
    return "modified"


def _format_context(
    project: str,
    iid: int,
    web_url: str,
    mr: dict,
    diffs: list[dict],
) -> tuple[str, dict]:
    diff_refs = mr.get("diff_refs") if isinstance(mr.get("diff_refs"), dict) else {}
    head_sha = str(diff_refs.get("head_sha") or mr.get("sha") or "")
    changed_count = str(mr.get("changes_count") or len(diffs))
    files = []
    omitted_diffs = 0
    diff_sections = []

    for item in diffs[:MAX_DIFF_FILES]:
        old_path = _safe_text(item.get("old_path"), 180).replace("\n", " ")
        new_path = _safe_text(item.get("new_path") or old_path, 180).replace("\n", " ")
        flag = _file_flag(item)
        path_label = f"{old_path} → {new_path}" if old_path and old_path != new_path else new_path
        files.append(f"- [{flag}] {path_label}")
        raw_diff = str(item.get("diff") or "")
        unavailable = bool(
            item.get("too_large")
            or item.get("collapsed")
            or item.get("generated_file")
            or not raw_diff
        )
        if unavailable:
            omitted_diffs += 1
            if item.get("generated_file"):
                reason = "generated file"
            elif item.get("too_large") or item.get("collapsed"):
                reason = "too large/collapsed"
            else:
                reason = "empty"
            diff_sections.append(f"### {path_label}\n[Diff unavailable: {reason}]")
            continue
        safe_diff = _safe_text(raw_diff, MAX_DIFF_CHARS_PER_FILE)
        diff_sections.append(f"### {path_label}\n{safe_diff}")

    reported_match = re.search(r"\d+", changed_count)
    reported_minimum = int(reported_match.group()) if reported_match else len(diffs)
    truncated_files = max(0, reported_minimum - min(len(diffs), MAX_DIFF_FILES))
    title = _safe_text(mr.get("title"), 500)
    description = _safe_text(mr.get("description"), MAX_DESCRIPTION_CHARS)
    source_branch = _safe_text(mr.get("source_branch"), 300)
    target_branch = _safe_text(mr.get("target_branch"), 300)
    state = _safe_text(mr.get("state"), 80)
    merge_status = _safe_text(mr.get("detailed_merge_status"), 120)

    visible_files = []
    file_list_chars = 0
    for file_line in files:
        if file_list_chars + len(file_line) + 1 > MAX_FILE_LIST_CHARS:
            break
        visible_files.append(file_line)
        file_list_chars += len(file_line) + 1
    file_names_omitted = len(files) - len(visible_files)
    if file_names_omitted:
        visible_files.append(
            f"[{file_names_omitted} file name omitted by context limit]"
        )

    metadata = [
        CONTEXT_MARKER,
        f"MR URL: {web_url}",
        f"Project: {project}",
        f"MR IID: !{iid}",
        f"Title: {title}",
        f"State: {state}",
        f"Branches: {source_branch} -> {target_branch}",
        f"Head SHA: {head_sha}",
        f"Merge status: {merge_status}",
        f"Changed files reported: {changed_count}",
        f"Diff files collected: {min(len(diffs), MAX_DIFF_FILES)}",
        f"Diffs unavailable: {omitted_diffs}",
        f"Files truncated by QTM limit: {truncated_files}",
        f"File names omitted by context limit: {file_names_omitted}",
        "Diff excerpts omitted by context limit: 0",
    ]
    body = [
        "",
        "MR description:",
        description or "(empty)",
        "",
        "Changed files:",
        *(visible_files or ["(no diff files returned)"]),
        "",
        "Diff excerpts (code context only; not proof of runtime behavior):",
    ]
    base = "\n".join(metadata + body).strip()
    available_chars = max(0, MAX_CONTEXT_CHARS - len(base) - 160)
    included_diff_sections = []
    used_chars = 0
    for section in diff_sections:
        required_chars = len(section) + 2
        if used_chars + required_chars > available_chars:
            break
        included_diff_sections.append(section)
        used_chars += required_chars
    context_diffs_omitted = len(diff_sections) - len(included_diff_sections)
    metadata[-1] = (
        f"Diff excerpts omitted by context limit: {context_diffs_omitted}"
    )
    context_parts = metadata + body + included_diff_sections
    if context_diffs_omitted:
        context_parts.append(
            f"[{context_diffs_omitted} diff excerpt omitted by context limit]"
        )
    context = "\n".join(context_parts).strip()[:MAX_CONTEXT_CHARS]
    summary = {
        "url": web_url,
        "project": project,
        "iid": iid,
        "title": title,
        "state": state,
        "source_branch": source_branch,
        "target_branch": target_branch,
        "head_sha": head_sha,
        "changed_count": changed_count,
        "collected_files": min(len(diffs), MAX_DIFF_FILES),
        "unavailable_diffs": omitted_diffs,
        "truncated_files": truncated_files,
        "file_names_omitted": file_names_omitted,
        "context_diffs_omitted": context_diffs_omitted,
    }
    return context, summary


def fetch_merge_request_context(reference: str) -> tuple[str, dict]:
    if not glapi.configured():
        raise GitLabMergeRequestError(
            "Chưa cấu hình GITLAB_API_TOKEN cho web app."
        )
    project, iid, canonical_url = parse_merge_request_reference(reference)
    try:
        mr = glapi.get_merge_request(project, iid)
        diffs = glapi.list_merge_request_diffs(project, iid, per_page=MAX_DIFF_FILES)
    except glapi.GitLabError as exc:
        raise GitLabMergeRequestError(str(exc)) from None
    return _format_context(project, iid, canonical_url, mr, diffs)


def context_summary(content: str) -> dict | None:
    if not (content or "").startswith(CONTEXT_MARKER + "\n"):
        return None
    fields: dict[str, str] = {}
    for line in content.splitlines()[1:24]:
        if not line.strip():
            break
        key, separator, value = line.partition(": ")
        if separator:
            fields[key] = value
    try:
        iid = int(fields.get("MR IID", "").lstrip("!"))
    except ValueError:
        return None
    branches = fields.get("Branches", "").partition(" -> ")
    return {
        "url": fields.get("MR URL", ""),
        "project": fields.get("Project", ""),
        "iid": iid,
        "title": fields.get("Title", ""),
        "state": fields.get("State", ""),
        "source_branch": branches[0],
        "target_branch": branches[2],
        "head_sha": fields.get("Head SHA", ""),
        "changed_count": fields.get("Changed files reported", ""),
        "collected_files": fields.get("Diff files collected", ""),
        "unavailable_diffs": fields.get("Diffs unavailable", ""),
        "truncated_files": fields.get("Files truncated by QTM limit", ""),
        "file_names_omitted": fields.get("File names omitted by context limit", ""),
        "context_diffs_omitted": fields.get("Diff excerpts omitted by context limit", ""),
    }
