"""Quality Time Machine: evidence-backed release pre-mortem for CE changes.

The analysis path is read-only. It retrieves a current Jira issue and optional
GitLab MR context, searches historical evidence, asks the LLM to connect failure
patterns, then normalizes and validates the report deterministically.
"""

from __future__ import annotations

import importlib.util
import hashlib
import json
import os
import re
import sqlite3
import threading
from copy import deepcopy
from datetime import datetime
from pathlib import Path
from app_paths import APP_DIR, REPO_ROOT
from typing import Any

from services import llm
from services import service as tsvc
from services import service_confluence as csvc
from services import service_jira as jsvc
from services import service_gitlab as gitsvc


MAX_JIRA_SEARCH_RESULTS = 20
MAX_JIRA_EVIDENCE = 4
MAX_CONFLUENCE_EVIDENCE = 2
MAX_TESTLINK_PLANS_SCANNED = int(os.getenv("QTM_TESTLINK_PLANS_SCANNED", "5"))
MAX_TESTLINK_EVIDENCE = 3
MAX_SOURCE_BODY_CHARS = 1600
TESTLINK_PROJECT = os.getenv("QTM_TESTLINK_PROJECT", "").strip()
ANALYZER_VERSION = "1.5"
CACHE_PATH = Path(os.getenv(
    "QTM_CACHE_PATH",
    str(APP_DIR / ".data" / "quality_time_machine.sqlite3"),
))
_CACHE_LOCK = threading.Lock()
_ANALYSIS_LOCKS_LOCK = threading.Lock()
_ANALYSIS_LOCKS: dict[str, threading.Lock] = {}

_GENERIC_TERMS = {
    "add", "bug", "change", "feature", "fix", "implement", "issue", "new",
    "story", "support", "ticket", "update", "user", "with",
}
_CONFIDENCE = {"low", "medium", "high"}
_COVERAGE = {"covered", "partial", "missing", "unknown"}
_CLASSIFICATIONS = {"direct", "analogous", "contextual"}

_IMPACT_MECHANISMS = (
    {
        "key": "retry_idempotency",
        "label": "Retry & idempotency",
        "patterns": (r"\bretr(?:y|ies|ied)\b", r"idempoten", r"dedup", r"duplicate", r"replay"),
    },
    {
        "key": "concurrency_locking",
        "label": "Concurrency & locking",
        "patterns": (r"\block(?:ing|ed|s)?\b", r"mutex", r"concurren", r"atomic", r"race condition", r"parallel"),
    },
    {
        "key": "state_transition",
        "label": "State transition",
        "patterns": (r"\bstate\b", r"\bstatus\b", r"transition", r"workflow", r"pending", r"terminal"),
    },
    {
        "key": "callback_event",
        "label": "Callback & event",
        "patterns": (r"callback", r"webhook", r"\bevent\b", r"kafka", r"consumer", r"producer", r"message queue"),
    },
    {
        "key": "data_storage",
        "label": "Database & persistence",
        "patterns": (r"database", r"\bdb\b", r"\bsql\b", r"migration", r"schema", r"repository", r"\bdao\b"),
    },
    {
        "key": "cache_configuration",
        "label": "Cache & configuration",
        "patterns": (r"\bcache\b", r"redis", r"invalidation", r"\bconfig", r"configuration", r"stale"),
    },
    {
        "key": "money_balance",
        "label": "Money & balance",
        "patterns": (r"balance", r"\bamount\b", r"debit", r"credit", r"refund", r"payment", r"transaction"),
    },
    {
        "key": "auth_permission",
        "label": "Authentication & permission",
        "patterns": (r"\bauth", r"permission", r"\brole\b", r"\bsso\b", r"access control", r"identity"),
    },
    {
        "key": "api_contract",
        "label": "API & contract",
        "patterns": (r"\bapi\b", r"\bendpoint\b", r"\bcontroller\b", r"\brequest\b", r"\bresponse\b", r"openapi", r"\bproto\b", r"\bgrpc\b"),
    },
    {
        "key": "external_dependency",
        "label": "External dependency",
        "patterns": (r"\bclient\b", r"gateway", r"partner", r"third.party", r"downstream", r"upstream", r"timeout"),
    },
    {
        "key": "notification",
        "label": "Notification",
        "patterns": (r"notification", r"\bzns\b", r"\bzms\b", r"\bsms\b", r"\bemail\b", r"push message"),
    },
    {
        "key": "rollout_flag",
        "label": "Rollout & feature flag",
        "patterns": (r"feature.?flag", r"rollout", r"cohort", r"platform", r"app.?version", r"percentage"),
    },
)

_MANUAL_FILE_PATTERN = re.compile(
    r"(?<![\w.-])("
    r"[A-Za-z0-9_.-]+(?:/[A-Za-z0-9_.-]+)*\."
    r"(?:py|go|java|kt|js|ts|tsx|jsx|sql|proto|yaml|yml|json|xml|properties|"
    r"gradle|cs|rb|php|vue|html|css|md)"
    r")(?![\w.-])",
    re.IGNORECASE,
)


class QualityTimeMachineError(Exception):
    pass


def _analysis_lock(key: str) -> threading.Lock:
    with _ANALYSIS_LOCKS_LOCK:
        return _ANALYSIS_LOCKS.setdefault(key, threading.Lock())


def _canonical_json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _canonicalize_catalog(catalog: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Stabilize evidence ordering and IDs before fingerprinting and prompting."""
    ordered = sorted(
        (deepcopy(item) for item in catalog),
        key=lambda item: (
            {
                "Jira": 0,
                "Confluence": 1,
                "Quality Learning": 2,
                "TestLink": 3,
            }.get(str(item.get("kind") or ""), 9),
            str(item.get("source") or ""),
            str(item.get("title") or ""),
            str(item.get("date") or ""),
            str(item.get("body") or ""),
        ),
    )
    for index, item in enumerate(ordered, start=1):
        item["id"] = f"E{index}"
    return ordered


def _analysis_fingerprint(
    issue: dict[str, Any],
    catalog: list[dict[str, Any]],
    searched: list[str],
    gaps: list[str],
    change_context: str = "",
) -> str:
    issue_snapshot = {
        field: issue.get(field)
        for field in (
            "key", "summary", "description", "status", "priority", "issue_type",
            "created", "updated", "comments",
        )
    }
    prompt_hash = hashlib.sha256(
        llm.QUALITY_TIME_MACHINE_SYSTEM_PROMPT.encode("utf-8")
    ).hexdigest()
    payload = {
        "analyzer_version": ANALYZER_VERSION,
        "model": llm.PREMORTEM_MODEL,
        "effort": llm.PREMORTEM_EFFORT,
        "prompt_hash": prompt_hash,
        "issue": issue_snapshot,
        "evidence": catalog,
        "searched": searched,
        "gaps": gaps,
        "change_context": change_context,
    }
    return hashlib.sha256(_canonical_json(payload).encode("utf-8")).hexdigest()


def _cache_connection() -> sqlite3.Connection:
    CACHE_PATH.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(str(CACHE_PATH), timeout=10)
    connection.execute("""
        CREATE TABLE IF NOT EXISTS quality_time_machine_reports (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            issue_key TEXT NOT NULL,
            fingerprint TEXT NOT NULL,
            version INTEGER NOT NULL,
            created_at TEXT NOT NULL,
            report_json TEXT NOT NULL,
            analyzer_version TEXT NOT NULL,
            UNIQUE(issue_key, version)
        )
    """)
    connection.execute("""
        CREATE INDEX IF NOT EXISTS idx_qtm_fingerprint
        ON quality_time_machine_reports(issue_key, fingerprint, version DESC)
    """)
    connection.execute("""
        CREATE TABLE IF NOT EXISTS quality_time_machine_feedback (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            issue_key TEXT NOT NULL,
            fingerprint TEXT NOT NULL,
            version INTEGER NOT NULL,
            outcome TEXT NOT NULL,
            confirmed_risk_ids_json TEXT NOT NULL,
            actual_issue_url TEXT NOT NULL,
            notes TEXT NOT NULL,
            created_by TEXT NOT NULL,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            UNIQUE(issue_key, version)
        )
    """)
    connection.execute("""
        CREATE TABLE IF NOT EXISTS quality_time_machine_sync_audit (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            issue_key TEXT NOT NULL,
            fingerprint TEXT NOT NULL,
            version INTEGER NOT NULL,
            target_type TEXT NOT NULL,
            target_ref TEXT NOT NULL,
            item_id TEXT NOT NULL,
            result_json TEXT NOT NULL,
            created_by TEXT NOT NULL,
            created_at TEXT NOT NULL,
            UNIQUE(issue_key, version, target_type, target_ref, item_id)
        )
    """)
    connection.execute("""
        CREATE TABLE IF NOT EXISTS quality_time_machine_change_context (
            context_id TEXT PRIMARY KEY,
            issue_key TEXT NOT NULL,
            content TEXT NOT NULL,
            created_by TEXT NOT NULL,
            created_at TEXT NOT NULL
        )
    """)
    return connection


def _cache_get(issue_key: str, fingerprint: str) -> tuple[dict[str, Any], int, str] | None:
    with _CACHE_LOCK:
        try:
            with _cache_connection() as connection:
                rows = connection.execute(
                    """
                    SELECT report_json, version, created_at
                    FROM quality_time_machine_reports
                    WHERE issue_key = ? AND fingerprint = ?
                    ORDER BY version DESC
                    LIMIT 20
                    """,
                    (issue_key, fingerprint),
                ).fetchall()
        except (OSError, sqlite3.Error):
            return None
    for row in rows or []:
        try:
            report = json.loads(row[0])
        except (TypeError, json.JSONDecodeError):
            continue
        # Bỏ qua báo cáo dự phòng do Claude chạy quá thời gian (bản cũ từng bị lưu cache) — nếu không, mở lại
        # ticket sẽ mãi hiện "Chưa đủ dữ liệu" thay vì phân tích lại.
        if isinstance(report, dict) and not _is_timeout_report(report):
            return report, int(row[1]), str(row[2])
    return None


_TIMEOUT_MARKER = "Quá trình phân tích đã quá thời gian"


def _is_timeout_report(report: dict[str, Any]) -> bool:
    return bool(report.get("timed_out")) or any(
        _TIMEOUT_MARKER in str(q) for q in report.get("open_questions") or [])


def _cache_put(
    issue_key: str,
    fingerprint: str,
    report: dict[str, Any],
) -> tuple[int, str] | None:
    created_at = datetime.now().astimezone().isoformat(timespec="seconds")
    with _CACHE_LOCK:
        try:
            with _cache_connection() as connection:
                latest = connection.execute(
                    """
                    SELECT COALESCE(MAX(version), 0)
                    FROM quality_time_machine_reports
                    WHERE issue_key = ?
                    """,
                    (issue_key,),
                ).fetchone()
                version = int(latest[0]) + 1
                connection.execute(
                    """
                    INSERT INTO quality_time_machine_reports
                        (issue_key, fingerprint, version, created_at, report_json, analyzer_version)
                    VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (
                        issue_key,
                        fingerprint,
                        version,
                        created_at,
                        _canonical_json(report),
                        ANALYZER_VERSION,
                    ),
                )
        except (OSError, sqlite3.Error):
            return None
    return version, created_at


def _attach_analysis_meta(
    report: dict[str, Any],
    *,
    fingerprint: str,
    version: int | None,
    created_at: str,
    cache_hit: bool,
    issue: dict[str, Any],
    source_count: int,
    has_change_context: bool = False,
) -> dict[str, Any]:
    result = deepcopy(report)
    try:
        created_display = datetime.fromisoformat(created_at).astimezone().strftime("%d/%m/%Y %H:%M")
    except (TypeError, ValueError):
        created_display = created_at
    jira_updated = issue.get("updated") or ""
    try:
        jira_updated_display = datetime.fromisoformat(jira_updated).astimezone().strftime("%d/%m/%Y %H:%M")
    except (TypeError, ValueError):
        jira_updated_display = jira_updated
    result["analysis_meta"] = {
        "fingerprint": fingerprint[:12],
        "fingerprint_full": fingerprint,
        "version": version,
        "created_at": created_at,
        "created_display": created_display,
        "cache_hit": cache_hit,
        "analyzer_version": ANALYZER_VERSION,
        "jira_updated": jira_updated,
        "jira_updated_display": jira_updated_display,
        "source_count": source_count,
        "has_change_context": has_change_context,
    }
    return result


_FEEDBACK_OUTCOMES = {
    "no_issue",
    "predicted_issue",
    "missed_issue",
    "mixed",
}


def get_feedback(issue_key: str, version: int | None) -> dict[str, Any] | None:
    if not version:
        return None
    with _CACHE_LOCK:
        try:
            with _cache_connection() as connection:
                row = connection.execute(
                    """
                    SELECT fingerprint, outcome, confirmed_risk_ids_json,
                           actual_issue_url, notes, created_by, created_at, updated_at
                    FROM quality_time_machine_feedback
                    WHERE issue_key = ? AND version = ?
                    """,
                    (issue_key.strip().upper(), int(version)),
                ).fetchone()
        except (OSError, sqlite3.Error, ValueError):
            return None
    if not row:
        return None
    try:
        confirmed_risk_ids = json.loads(row[2])
    except (TypeError, json.JSONDecodeError):
        confirmed_risk_ids = []
    return {
        "fingerprint": row[0],
        "outcome": row[1],
        "confirmed_risk_ids": confirmed_risk_ids,
        "actual_issue_url": row[3],
        "notes": row[4],
        "created_by": row[5],
        "created_at": row[6],
        "updated_at": row[7],
    }


def save_feedback(
    *,
    issue_key: str,
    fingerprint: str,
    version: int,
    outcome: str,
    confirmed_risk_ids: list[str],
    actual_issue_url: str,
    notes: str,
    created_by: str,
) -> dict[str, Any]:
    issue_key = issue_key.strip().upper()
    outcome = outcome.strip().lower()
    if outcome not in _FEEDBACK_OUTCOMES:
        raise QualityTimeMachineError("Kết quả sau phát hành không hợp lệ.")
    try:
        version = int(version)
    except (TypeError, ValueError):
        raise QualityTimeMachineError("Phiên bản phân tích không hợp lệ.") from None

    with _CACHE_LOCK:
        try:
            with _cache_connection() as connection:
                row = connection.execute(
                    """
                    SELECT report_json, fingerprint
                    FROM quality_time_machine_reports
                    WHERE issue_key = ? AND version = ?
                    """,
                    (issue_key, version),
                ).fetchone()
                if not row or row[1] != fingerprint:
                    raise QualityTimeMachineError(
                        "Không tìm thấy snapshot phân tích tương ứng; hãy phân tích lại ticket."
                    )
                report = json.loads(row[0])
                valid_risk_ids = {
                    item.get("id")
                    for item in report.get("risks", [])
                    if isinstance(item, dict) and item.get("id")
                }
                confirmed = [
                    risk_id for risk_id in dict.fromkeys(confirmed_risk_ids)
                    if risk_id in valid_risk_ids
                ]
                now = datetime.now().astimezone().isoformat(timespec="seconds")
                connection.execute(
                    """
                    INSERT INTO quality_time_machine_feedback (
                        issue_key, fingerprint, version, outcome,
                        confirmed_risk_ids_json, actual_issue_url, notes,
                        created_by, created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(issue_key, version) DO UPDATE SET
                        fingerprint = excluded.fingerprint,
                        outcome = excluded.outcome,
                        confirmed_risk_ids_json = excluded.confirmed_risk_ids_json,
                        actual_issue_url = excluded.actual_issue_url,
                        notes = excluded.notes,
                        created_by = excluded.created_by,
                        updated_at = excluded.updated_at
                    """,
                    (
                        issue_key,
                        fingerprint,
                        version,
                        outcome,
                        _canonical_json(confirmed),
                        actual_issue_url.strip()[:1000],
                        notes.strip()[:5000],
                        created_by.strip()[:200],
                        now,
                        now,
                    ),
                )
        except QualityTimeMachineError:
            raise
        except (OSError, sqlite3.Error, json.JSONDecodeError) as exc:
            raise QualityTimeMachineError(f"Không thể lưu post-release learning: {exc}") from None
    return get_feedback(issue_key, version) or {}


def learning_metrics() -> dict[str, Any]:
    with _CACHE_LOCK:
        try:
            with _cache_connection() as connection:
                rows = connection.execute(
                    """
                    SELECT outcome, COUNT(*)
                    FROM quality_time_machine_feedback
                    GROUP BY outcome
                    """
                ).fetchall()
        except (OSError, sqlite3.Error):
            rows = []
    counts = {outcome: 0 for outcome in _FEEDBACK_OUTCOMES}
    for outcome, count in rows:
        if outcome in counts:
            counts[outcome] = int(count)
    evaluated = sum(counts.values())
    predicted_matches = counts["predicted_issue"] + counts["mixed"]
    missed = counts["missed_issue"] + counts["mixed"]
    relevant = predicted_matches + missed
    return {
        "evaluated": evaluated,
        "predicted_matches": predicted_matches,
        "missed": missed,
        "clean": counts["no_issue"],
        "learning_rate": round(predicted_matches / relevant * 100, 1) if relevant else None,
    }


def save_change_context(issue_key: str, content: str, created_by: str) -> str:
    issue_key = issue_key.strip().upper()
    if not re.fullmatch(r"[A-Z][A-Z0-9_]+-\d+", issue_key):
        raise QualityTimeMachineError("Jira key không hợp lệ.")
    content = content.strip()
    if not content:
        raise QualityTimeMachineError("MR/diff context không được để trống.")
    if len(content) > 12000:
        raise QualityTimeMachineError("MR/diff context vượt quá 12.000 ký tự.")
    context_id = hashlib.sha256(
        f"{issue_key}\n{content}".encode("utf-8")
    ).hexdigest()[:16]
    with _CACHE_LOCK:
        try:
            with _cache_connection() as connection:
                connection.execute(
                    """
                    INSERT INTO quality_time_machine_change_context
                        (context_id, issue_key, content, created_by, created_at)
                    VALUES (?, ?, ?, ?, ?)
                    ON CONFLICT(context_id) DO UPDATE SET
                        content = excluded.content,
                        created_by = excluded.created_by
                    """,
                    (
                        context_id,
                        issue_key,
                        content,
                        created_by.strip()[:200],
                        datetime.now().astimezone().isoformat(timespec="seconds"),
                    ),
                )
        except (OSError, sqlite3.Error) as exc:
            raise QualityTimeMachineError(f"Không thể lưu MR/diff context: {exc}") from None
    return context_id


def get_change_context(issue_key: str, context_id: str) -> str | None:
    if not context_id:
        return None
    with _CACHE_LOCK:
        try:
            with _cache_connection() as connection:
                row = connection.execute(
                    """
                    SELECT content
                    FROM quality_time_machine_change_context
                    WHERE context_id = ? AND issue_key = ?
                    """,
                    (context_id.strip(), issue_key.strip().upper()),
                ).fetchone()
        except (OSError, sqlite3.Error):
            return None
    return str(row[0]) if row else None


def _load_cached_report(
    issue_key: str,
    fingerprint: str,
    version: int,
) -> dict[str, Any]:
    issue_key = issue_key.strip().upper()
    try:
        version = int(version)
    except (TypeError, ValueError):
        raise QualityTimeMachineError("Phiên bản phân tích không hợp lệ.") from None
    with _CACHE_LOCK:
        try:
            with _cache_connection() as connection:
                row = connection.execute(
                    """
                    SELECT report_json, fingerprint
                    FROM quality_time_machine_reports
                    WHERE issue_key = ? AND version = ?
                    """,
                    (issue_key, version),
                ).fetchone()
        except (OSError, sqlite3.Error) as exc:
            raise QualityTimeMachineError(f"Không thể đọc report đã lưu: {exc}") from None
    if not row or row[1] != fingerprint:
        raise QualityTimeMachineError(
            "Không tìm thấy snapshot phân tích tương ứng; hãy phân tích lại ticket."
        )
    try:
        report = json.loads(row[0])
    except (TypeError, json.JSONDecodeError):
        raise QualityTimeMachineError("Report đã lưu không còn hợp lệ.") from None
    _validate_report(report)
    report["regression_copy_text"] = regression_copy_text(report)
    return report


def get_report_by_version(issue_key: str, version: int) -> dict[str, Any]:
    issue_key = issue_key.strip().upper()
    try:
        version = int(version)
    except (TypeError, ValueError):
        raise QualityTimeMachineError("Phiên bản phân tích không hợp lệ.") from None
    with _CACHE_LOCK:
        try:
            with _cache_connection() as connection:
                row = connection.execute(
                    """
                    SELECT report_json, fingerprint, created_at
                    FROM quality_time_machine_reports
                    WHERE issue_key = ? AND version = ?
                    """,
                    (issue_key, version),
                ).fetchone()
        except (OSError, sqlite3.Error) as exc:
            raise QualityTimeMachineError(f"Không thể đọc report đã lưu: {exc}") from None
    if not row:
        raise QualityTimeMachineError(
            f"Không tìm thấy Quality Time Machine report version #{version} cho {issue_key}."
        )
    try:
        report = json.loads(row[0])
    except (TypeError, json.JSONDecodeError):
        raise QualityTimeMachineError("Report đã lưu không còn hợp lệ.") from None
    _validate_report(report)
    report["regression_copy_text"] = regression_copy_text(report)
    report["analysis_meta"] = {
        "fingerprint": str(row[1])[:12],
        "fingerprint_full": str(row[1]),
        "version": version,
        "created_at": row[2],
        "analyzer_version": ANALYZER_VERSION,
    }
    return report


def risk_context_for_test_design(report: dict[str, Any]) -> str:
    lines = [
        f"Quality Time Machine verdict: {report.get('verdict')}",
        f"Summary: {report.get('summary') or ''}",
        "Risk hypotheses that the checklist must cover:",
    ]
    for risk in report.get("risks", []):
        lines.append(
            f"- [{risk['id']}] {risk['priority']} | {risk['hypothesis']} | "
            f"Coverage hiện tại: {risk.get('coverage', 'unknown')} | "
            f"Evidence: {', '.join(risk.get('evidence_ids') or [])}"
        )
    lines.append("Risk-targeted test recommendations:")
    for test in report.get("tests", []):
        lines.append(
            f"- [{'/'.join(test.get('risk_ids') or [])}] {test['priority']} {test['title']}; "
            f"Preconditions: {'; '.join(test.get('preconditions') or [])}; "
            f"Steps: {'; '.join(test.get('steps') or [])}; "
            f"Expected: {'; '.join(test.get('expected') or [])}; "
            f"Side effects: {'; '.join(test.get('side_effects') or [])}; "
            f"Mutation caught: {test.get('mutation_caught') or ''}"
        )
    graph = report.get("impact_graph")
    if isinstance(graph, dict):
        coverage = graph.get("coverage") or {}
        mechanisms = ", ".join(
            str(item.get("label") or "")
            for item in graph.get("mechanisms") or []
            if item.get("label")
        ) or "Chưa phân loại được cơ chế tác động"
        material_percent = coverage.get("material_percent")
        coverage_text = (
            f"{material_percent}%"
            if material_percent is not None
            else "chưa có P0/P1 để tính"
        )
        lines.extend([
            "Change Impact & Coverage Graph (supporting context):",
            f"- Graph status: {coverage.get('status') or 'INSUFFICIENT_CONTEXT'}",
            f"- Impact mechanisms inferred from change context: {mechanisms}",
            f"- P0/P1 design linkage to proposed tests: {coverage_text}",
            f"- Unmapped changed files: {len(coverage.get('unmapped_file_ids') or [])}",
            f"- Diff/context gaps: {coverage.get('diff_gap_count') or 0}",
            "- This is design coverage only; it is not evidence that tests ran, passed, "
            "or that the product is ready to release.",
        ])
    if report.get("open_questions"):
        lines.append("Open questions that must not be invented:")
        lines.extend(f"- {item}" for item in report["open_questions"])
    return "\n".join(lines)


def ensure_checklist_risk_coverage(
    checklist: str,
    report: dict[str, Any],
) -> tuple[str, dict[str, Any]]:
    """Deterministically map every material risk to at least one checklist case."""
    checklist = (checklist or "").strip()
    risks = report.get("risks", [])
    tests = report.get("tests", [])
    material_risks = [risk for risk in risks if risk.get("priority") in {"P0", "P1"}]
    covered_ids = {
        risk["id"]
        for risk in material_risks
        if re.search(rf"\b{re.escape(risk['id'])}\b", checklist, flags=re.IGNORECASE)
    }
    missing_ids = [risk["id"] for risk in material_risks if risk["id"] not in covered_ids]
    additions = []
    tests_added: set[str] = set()
    for risk_id in missing_ids:
        linked = [
            test for test in tests
            if risk_id in (test.get("risk_ids") or [])
        ]
        for test in linked[:1]:
            if test["id"] in tests_added:
                continue
            tests_added.add(test["id"])
            risk_tags = " ".join(f"[{item}]" for item in test.get("risk_ids") or [])
            additions.append(
                f"- {risk_tags} **{test['priority']} — {test['title']}**: "
                f"{'; '.join(test.get('steps') or [])}. "
                f"**Kỳ vọng:** {'; '.join(test.get('expected') or [])}. "
                f"**Side effects:** {'; '.join(test.get('side_effects') or [])}. "
                f"**Bắt lỗi:** {test.get('mutation_caught') or ''}"
            )
    if additions:
        checklist = (
            checklist
            + "\n"
            + "\n".join(additions)
        ).strip()

    covered_after = {
        risk["id"]
        for risk in material_risks
        if re.search(rf"\b{re.escape(risk['id'])}\b", checklist, flags=re.IGNORECASE)
    }
    still_missing = [
        risk["id"] for risk in material_risks
        if risk["id"] not in covered_after
    ]
    if report.get("verdict") == "INSUFFICIENT_EVIDENCE" or still_missing:
        design_gate = "BLOCKED"
    elif report.get("open_questions") or report.get("verdict") in {"REVIEW", "FAIL"}:
        design_gate = "REVIEW"
    else:
        design_gate = "COVERED"
    coverage = {
        "design_gate": design_gate,
        "release_gate": "PENDING_EXECUTION",
        "material_total": len(material_risks),
        "material_covered": len(covered_after),
        "missing_risk_ids": still_missing,
        "auto_added_tests": len(additions),
        "open_questions": list(report.get("open_questions") or []),
        "qtm_verdict": report.get("verdict"),
    }
    return checklist, coverage


def _sync_audit_exists(
    issue_key: str,
    version: int,
    target_type: str,
    target_ref: str,
    item_id: str,
) -> bool:
    with _CACHE_LOCK:
        try:
            with _cache_connection() as connection:
                row = connection.execute(
                    """
                    SELECT 1 FROM quality_time_machine_sync_audit
                    WHERE issue_key = ? AND version = ? AND target_type = ?
                      AND target_ref = ? AND item_id = ?
                    """,
                    (issue_key, version, target_type, target_ref, item_id),
                ).fetchone()
        except (OSError, sqlite3.Error):
            return False
    return bool(row)


def _record_sync_audit(
    *,
    issue_key: str,
    fingerprint: str,
    version: int,
    target_type: str,
    target_ref: str,
    item_id: str,
    result: Any,
    created_by: str,
) -> None:
    with _CACHE_LOCK:
        try:
            with _cache_connection() as connection:
                connection.execute(
                    """
                    INSERT OR IGNORE INTO quality_time_machine_sync_audit (
                        issue_key, fingerprint, version, target_type, target_ref,
                        item_id, result_json, created_by, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        issue_key,
                        fingerprint,
                        version,
                        target_type,
                        target_ref,
                        item_id,
                        json.dumps(result, ensure_ascii=False, default=str),
                        created_by,
                        datetime.now().astimezone().isoformat(timespec="seconds"),
                    ),
                )
        except (OSError, sqlite3.Error):
            return


def sync_report_to_jira(
    *,
    issue_key: str,
    fingerprint: str,
    version: int,
    created_by: str,
) -> dict[str, Any]:
    issue_key = issue_key.strip().upper()
    report = _load_cached_report(issue_key, fingerprint, version)
    target_ref = issue_key
    if _sync_audit_exists(issue_key, version, "jira", target_ref, "regression-pack"):
        return {"created": False, "already_synced": True}
    body = (
        f"Quality Time Machine — report version #{version}\n\n"
        f"{report['regression_copy_text']}"
    )
    try:
        result = jsvc.add_comment(issue_key, body)
    except jsvc.JiraError as exc:
        raise QualityTimeMachineError(f"Không thể đồng bộ lên Jira: {exc}") from None
    _record_sync_audit(
        issue_key=issue_key,
        fingerprint=fingerprint,
        version=version,
        target_type="jira",
        target_ref=target_ref,
        item_id="regression-pack",
        result=result,
        created_by=created_by,
    )
    return {"created": True, "already_synced": False, "result": result}


def sync_tests_to_testlink(
    *,
    issue_key: str,
    fingerprint: str,
    version: int,
    project_id: str,
    suite_id: str,
    created_by: str,
) -> dict[str, Any]:
    issue_key = issue_key.strip().upper()
    project_id = str(project_id).strip()
    suite_id = str(suite_id).strip()
    if not project_id or not suite_id:
        raise QualityTimeMachineError("Project ID và Suite ID của TestLink là bắt buộc.")
    report = _load_cached_report(issue_key, fingerprint, version)
    target_ref = f"{project_id}:{suite_id}"
    created = []
    skipped = []
    errors = []
    for test in report.get("tests", []):
        test_id = str(test.get("id") or "")
        if _sync_audit_exists(issue_key, version, "testlink", target_ref, test_id):
            skipped.append(test_id)
            continue
        steps = [{
            "step_number": 1,
            "actions": "\n".join(test.get("steps") or []),
            "expected_results": "\n".join(test.get("expected") or []),
            "execution_type": 1,
        }]
        summary = (
            f"Quality Time Machine {issue_key} — report version #{version}\n"
            f"Risk: {', '.join(test.get('risk_ids') or [])}\n"
            f"Failure caught: {test.get('mutation_caught') or ''}\n"
            f"Side effects: {'; '.join(test.get('side_effects') or [])}"
        )
        try:
            result = tsvc.create_case(
                suite_id=suite_id,
                project_id=project_id,
                name=f"[QTM][{test.get('priority')}] {issue_key} — {test.get('title')}",
                summary=summary,
                steps=steps,
                preconditions="\n".join(test.get("preconditions") or []),
                importance=3 if test.get("priority") in {"P0", "P1"} else 2,
                execution_type=1,
                author=created_by or "api",
            )
        except tsvc.TestLinkError as exc:
            errors.append({"test_id": test_id, "error": str(exc)})
            continue
        _record_sync_audit(
            issue_key=issue_key,
            fingerprint=fingerprint,
            version=version,
            target_type="testlink",
            target_ref=target_ref,
            item_id=test_id,
            result=result,
            created_by=created_by,
        )
        created.append({"test_id": test_id, "result": result})
    return {"created": created, "skipped": skipped, "errors": errors}


def _as_string_list(value: Any) -> list[str]:
    if isinstance(value, str):
        value = [value]
    if not isinstance(value, list):
        return []
    return [str(item).strip() for item in value if str(item).strip()]


def _clamp_score(value: Any, default: int = 3) -> int:
    try:
        score = int(value)
    except (TypeError, ValueError):
        return default
    return max(1, min(score, 5))


def _priority_for(score: int) -> str:
    if score >= 60:
        return "P0"
    if score >= 30:
        return "P1"
    if score >= 12:
        return "P2"
    return "P3"


def _extract_json(raw: str) -> dict[str, Any]:
    """Extract the first JSON object from plain text or a fenced code block."""
    text = (raw or "").strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text, count=1, flags=re.IGNORECASE)
        text = re.sub(r"\s*```$", "", text, count=1)
    start = text.find("{")
    end = text.rfind("}")
    if start < 0 or end <= start:
        raise QualityTimeMachineError("LLM không trả về JSON report hợp lệ.")
    try:
        parsed = json.loads(text[start:end + 1])
    except json.JSONDecodeError as exc:
        raise QualityTimeMachineError(f"Không parse được JSON report: {exc}") from None
    if not isinstance(parsed, dict):
        raise QualityTimeMachineError("JSON report phải là một object.")
    return parsed


def _extract_terms(issue: dict[str, Any], max_terms: int = 5) -> list[str]:
    description = issue.get("description") or ""
    text = f"{issue.get('summary', '')} {description[:1200]}"
    terms = []
    for term in csvc.extract_keywords(text, max_terms=12):
        normalized = term.strip().lower()
        if normalized in _GENERIC_TERMS or len(normalized) < 3:
            continue
        if normalized not in terms:
            terms.append(normalized)
        if len(terms) >= max_terms:
            break
    if not terms:
        terms = [t.lower() for t in re.findall(r"[A-Za-z0-9][A-Za-z0-9-]{2,}", issue.get("summary", ""))[:max_terms]]
    return terms


def _jira_jql(key: str, terms: list[str]) -> str:
    if not re.fullmatch(r"[A-Z][A-Z0-9_]+-\d+", key):
        raise QualityTimeMachineError("Jira key không hợp lệ.")
    project = key.split("-", 1)[0]
    safe_terms = [re.sub(r"[^A-Za-zÀ-ỹ0-9_-]", "", term) for term in terms]
    safe_terms = [term for term in safe_terms if term]
    text_clause = " OR ".join(f'text ~ "{term}"' for term in safe_terms)
    if not text_clause:
        text_clause = f'key = "{key}"'
    return (
        f'project = {project} AND key != "{key}" AND issuetype != Epic '
        f"AND ({text_clause}) ORDER BY updated DESC"
    )


def _rank_jira_candidate(candidate: dict[str, Any], terms: list[str]) -> int:
    summary = (candidate.get("summary") or "").lower()
    issue_type = (candidate.get("issue_type") or "").lower()
    status = (candidate.get("status") or "").lower()
    score = sum(2 for term in terms if term in summary)
    if any(label in issue_type for label in ("bug", "incident", "defect", "problem")):
        score += 4
    if status in {"done", "closed", "resolved", "live"}:
        score += 1
    return score


def _issue_body(issue: dict[str, Any]) -> str:
    parts = [issue.get("description") or ""]
    comments = issue.get("comments") or []
    for comment in comments[-2:]:
        parts.append(f"Comment {comment.get('author', '')}: {comment.get('body', '')}")
    return "\n\n".join(part for part in parts if part).strip()[:MAX_SOURCE_BODY_CHARS]


def _as_dict_list(value: Any) -> list[dict[str, Any]]:
    if isinstance(value, list):
        return [item for item in value if isinstance(item, dict)]
    if isinstance(value, dict):
        if value and all(isinstance(item, dict) for item in value.values()):
            return list(value.values())
        if "id" in value:
            return [value]
    return []


def _testlink_status_label(status: str) -> str:
    return {
        "p": "Pass",
        "f": "Fail",
        "b": "Blocked",
        "n": "Not Run",
    }.get((status or "n").lower(), status or "Unknown")


def _collect_testlink_evidence(
    issue: dict[str, Any],
    terms: list[str],
) -> tuple[list[dict[str, Any]], bool, list[str]]:
    """Collect bounded, read-only TestLink execution evidence for related CE cases."""
    gaps: list[str] = []
    evidence: list[dict[str, Any]] = []
    try:
        projects = _as_dict_list(tsvc.list_projects())
        if not projects:
            return [], True, ["TestLink không có project khả dụng để tra cứu."]

        if TESTLINK_PROJECT:
            project = next(
                (item for item in projects if (item.get("name") or "").strip() == TESTLINK_PROJECT),
                None,
            )
            if not project:
                return [], True, [f"Không tìm thấy TestLink project đã cấu hình: {TESTLINK_PROJECT}."]
        elif len(projects) == 1:
            project = projects[0]
        else:
            active = [item for item in projects if str(item.get("active", "1")) != "0"]
            project = active[0] if active else projects[0]
            gaps.append(
                f"TestLink có nhiều project; tạm tra cứu project {project.get('name') or project.get('id')}. "
                "Có thể cấu hình QTM_TESTLINK_PROJECT để cố định phạm vi."
            )

        plans = _as_dict_list(tsvc.list_plans(project_id=project.get("id")))
        plans.sort(
            key=lambda item: int(item.get("id") or 0)
            if str(item.get("id") or "").isdigit()
            else 0,
            reverse=True,
        )
        issue_key = (issue.get("key") or "").lower()
        normalized_terms = [term.lower() for term in terms if len(term) >= 3]

        def plan_relevance(plan: dict[str, Any]) -> tuple[int, int]:
            name = (plan.get("name") or "").lower()
            relevance = 6 if issue_key and issue_key in name else 0
            relevance += sum(1 for term in normalized_terms if term in name)
            ce_scope = 1 if "[opf][uo]" in name or "customer experience" in name else 0
            plan_id = int(plan.get("id") or 0) if str(plan.get("id") or "").isdigit() else 0
            return relevance + ce_scope, plan_id

        plans.sort(key=plan_relevance, reverse=True)
        scanned_plans = plans[:MAX_TESTLINK_PLANS_SCANNED]
        candidates: list[tuple[int, dict[str, Any]]] = []
        for plan in scanned_plans:
            report = tsvc.sync_report(plan.get("id"))
            for case in report.get("details", []):
                haystack = " ".join([
                    str(case.get("external_id") or ""),
                    str(case.get("name") or ""),
                    str(case.get("suite") or ""),
                    str(plan.get("name") or ""),
                ]).lower()
                matched_terms = sum(1 for term in normalized_terms if term in haystack)
                direct_key = bool(issue_key and issue_key in haystack)
                if not direct_key and not matched_terms:
                    continue
                status = (case.get("status") or "n").lower()
                status_weight = {"f": 5, "b": 4, "p": 2, "n": 1}.get(status, 0)
                candidates.append((status_weight + matched_terms * 2 + (6 if direct_key else 0), {
                    "case": case,
                    "plan": plan,
                }))

        candidates.sort(
            key=lambda item: (
                -item[0],
                str(item[1]["case"].get("external_id") or ""),
                str(item[1]["case"].get("name") or ""),
            )
        )
        for _, item in candidates[:MAX_TESTLINK_EVIDENCE]:
            case = item["case"]
            plan = item["plan"]
            external_id = str(case.get("external_id") or case.get("id") or "Test case")
            status_label = _testlink_status_label(str(case.get("status") or "n"))
            evidence.append({
                "id": "",
                "kind": "TestLink",
                "title": f"{external_id} — {case.get('name') or 'Test case'} ({status_label})",
                "source": (
                    f"{tsvc.TESTLINK_URL.rstrip('/')}/linkto.php"
                    f"?item=testcase&id={external_id}"
                ),
                "date": str(plan.get("creation_ts") or ""),
                "body": (
                    f"Test case: {case.get('name') or external_id}. "
                    f"Suite: {case.get('suite') or 'không rõ'}. "
                    f"Plan: {plan.get('name') or plan.get('id')}. "
                    f"Trạng thái thực thi được TestLink ghi nhận: {status_label}. "
                    "Không suy diễn thời điểm hoặc môi trường nếu TestLink không cung cấp."
                ),
            })

        if not evidence:
            gaps.append(
                f"Đã quét {len(scanned_plans)} TestLink plan gần nhất nhưng chưa tìm thấy "
                "test case có journey hoặc cơ chế liên quan."
            )
        else:
            gaps.append(
                "TestLink hiện cung cấp trạng thái thực thi nhưng chưa có execution timestamp "
                "và environment đầy đủ trong evidence adapter."
            )
        return evidence, True, gaps
    except tsvc.TestLinkError as exc:
        return [], False, [f"Không thể tra cứu lịch sử TestLink: {exc}"]
    except Exception as exc:
        return [], False, [f"Không thể chuẩn hóa dữ liệu TestLink: {exc}"]


def _collect_learned_evidence(
    issue: dict[str, Any],
    terms: list[str],
    limit: int = 3,
) -> tuple[list[dict[str, Any]], bool]:
    """Reuse QE-confirmed post-release outcomes as traceable historical evidence."""
    with _CACHE_LOCK:
        try:
            with _cache_connection() as connection:
                rows = connection.execute(
                    """
                    SELECT f.issue_key, f.outcome, f.confirmed_risk_ids_json,
                           f.actual_issue_url, f.notes, f.updated_at, r.report_json
                    FROM quality_time_machine_feedback f
                    JOIN quality_time_machine_reports r
                      ON r.issue_key = f.issue_key AND r.version = f.version
                    WHERE f.issue_key != ?
                    ORDER BY f.updated_at DESC
                    LIMIT 50
                    """,
                    ((issue.get("key") or "").upper(),),
                ).fetchall()
        except (OSError, sqlite3.Error):
            return [], False

    normalized_terms = [term.lower() for term in terms if len(term) >= 3]
    candidates: list[tuple[int, dict[str, Any]]] = []
    for issue_key, outcome, confirmed_json, actual_url, notes, updated_at, report_json in rows:
        try:
            report = json.loads(report_json)
            confirmed_ids = set(json.loads(confirmed_json))
        except (TypeError, json.JSONDecodeError):
            continue
        report_source = ((report.get("change") or {}).get("sources") or [""])[0]
        source = actual_url or report_source
        if not source:
            continue
        for risk in report.get("risks", []):
            risk_id = risk.get("id")
            if risk_id not in confirmed_ids:
                continue
            haystack = " ".join([
                issue_key,
                risk.get("hypothesis") or "",
                risk.get("business_impact") or "",
                notes or "",
            ]).lower()
            relevance = sum(2 for term in normalized_terms if term in haystack)
            if not relevance:
                continue
            candidates.append((relevance, {
                "id": "",
                "kind": "Quality Learning",
                "title": f"{issue_key} — rủi ro {risk_id} đã được QE xác nhận",
                "source": source,
                "date": updated_at or "",
                "body": (
                    f"Post-release outcome: {outcome}. "
                    f"QE xác nhận risk {risk_id}: {risk.get('hypothesis') or ''}. "
                    f"Business impact: {risk.get('business_impact') or 'chưa ghi nhận'}. "
                    f"Bài học: {notes or 'không có ghi chú bổ sung'}."
                ),
            }))
        if outcome in {"missed_issue", "mixed"} and notes:
            haystack = f"{issue_key} {notes}".lower()
            relevance = sum(2 for term in normalized_terms if term in haystack)
            if relevance:
                candidates.append((relevance + 1, {
                    "id": "",
                    "kind": "Quality Learning",
                    "title": f"{issue_key} — failure pattern từng bị bỏ sót",
                    "source": source,
                    "date": updated_at or "",
                    "body": (
                        f"Post-release outcome: {outcome}. "
                        f"QE ghi nhận failure pattern bị bỏ sót: {notes}."
                    ),
                }))

    candidates.sort(
        key=lambda item: (
            -item[0],
            str(item[1].get("title") or ""),
        )
    )
    return [item for _, item in candidates[:limit]], True


def _collect_evidence(issue: dict[str, Any]) -> tuple[list[dict[str, Any]], list[str], list[str]]:
    terms = _extract_terms(issue)
    evidence: list[dict[str, Any]] = []
    searched = ["Jira"]
    gaps = [
        "Phạm vi tìm kiếm Jira hiện chỉ giới hạn trong cùng project với ticket đang đánh giá.",
    ]

    try:
        result = jsvc.search(_jira_jql(issue["key"], terms), max_results=MAX_JIRA_SEARCH_RESULTS)
        ranked = sorted(
            result.get("issues", []),
            key=lambda item: _rank_jira_candidate(item, terms),
            reverse=True,
        )
        for candidate in ranked[:MAX_JIRA_EVIDENCE]:
            try:
                detail = jsvc.get_issue(candidate["key"])
            except jsvc.JiraError:
                continue
            evidence.append({
                "id": f"E{len(evidence) + 1}",
                "kind": "Jira",
                "title": f"{detail['key']} — {detail['summary']}",
                "source": detail["url"],
                "date": detail.get("updated") or detail.get("created") or "",
                "body": _issue_body(detail),
            })
    except jsvc.JiraError as exc:
        gaps.append(f"Không thể tìm kiếm lịch sử Jira: {exc}")

    confluence_hits: list[dict[str, Any]] = []
    seen_page_ids: set[str] = set()
    queries = [" ".join(terms), "RCA " + " ".join(terms[:3])]
    try:
        for query in queries:
            if not query.strip():
                continue
            for hit in csvc.search_pages(query, limit=5):
                page_id = str(hit.get("id") or "")
                if page_id and page_id not in seen_page_ids:
                    seen_page_ids.add(page_id)
                    confluence_hits.append(hit)
        searched.append("Confluence")
        for hit in confluence_hits[:MAX_CONFLUENCE_EVIDENCE]:
            try:
                page = csvc.get_page_text(hit["id"], max_chars=MAX_SOURCE_BODY_CHARS)
            except csvc.ConfluenceError:
                continue
            evidence.append({
                "id": f"E{len(evidence) + 1}",
                "kind": "Confluence",
                "title": page["title"],
                "source": page["url"],
                "date": "",
                "body": page["text"],
            })
    except csvc.ConfluenceError as exc:
        gaps.append(f"Không thể tìm kiếm tài liệu Confluence: {exc}")

    testlink_evidence, testlink_searched, testlink_gaps = _collect_testlink_evidence(issue, terms)
    evidence.extend(testlink_evidence)
    gaps.extend(testlink_gaps)
    if testlink_searched:
        searched.append("TestLink")

    learned_evidence, learning_searched = _collect_learned_evidence(issue, terms)
    evidence.extend(learned_evidence)
    if learning_searched:
        searched.append("Quality Learning")

    if not evidence:
        gaps.append("Chưa tìm thấy lỗi hoặc sự cố cũ đủ liên quan với thay đổi hiện tại.")
    return evidence, searched, gaps


def _normalize_report(
    raw: dict[str, Any],
    issue: dict[str, Any],
    catalog: list[dict[str, Any]],
    searched: list[str],
    gaps: list[str],
    change_sources: list[str] | None = None,
) -> dict[str, Any]:
    catalog_by_id = {item["id"]: item for item in catalog}
    raw_evidence = {
        item.get("id"): item
        for item in (raw.get("evidence") or [])
        if isinstance(item, dict) and item.get("id") in catalog_by_id
    }

    risks = []
    for index, item in enumerate(raw.get("risks") or [], start=1):
        if not isinstance(item, dict):
            continue
        evidence_ids = [
            evidence_id for evidence_id in _as_string_list(item.get("evidence_ids"))
            if evidence_id in catalog_by_id
        ]
        if not evidence_ids:
            continue
        likelihood = _clamp_score(item.get("likelihood"))
        impact = _clamp_score(item.get("impact"))
        detectability = _clamp_score(item.get("detectability"))
        risk_score = likelihood * impact * detectability
        confidence_value = str(item.get("confidence") or "").lower()
        coverage_value = str(item.get("coverage") or "").lower()
        confidence = confidence_value if confidence_value in _CONFIDENCE else "low"
        coverage = coverage_value if coverage_value in _COVERAGE else "unknown"
        hypothesis = str(item.get("hypothesis") or "").strip()
        if not hypothesis:
            continue
        risks.append({
            "id": f"R{len(risks) + 1}",
            "_raw_id": str(item.get("id") or f"R{index}"),
            "hypothesis": hypothesis,
            "likelihood": likelihood,
            "impact": impact,
            "detectability": detectability,
            "risk_score": risk_score,
            "priority": _priority_for(risk_score),
            "confidence": confidence,
            "coverage": coverage,
            "evidence_ids": list(dict.fromkeys(evidence_ids)),
            "observed_evidence": str(item.get("observed_evidence") or "").strip(),
            "change_connection": str(item.get("change_connection") or "").strip(),
            "mitigation": str(item.get("mitigation") or "").strip(),
            "business_impact": str(item.get("business_impact") or "").strip(),
            "open_questions": _as_string_list(item.get("open_questions")),
        })

    raw_to_normalized_risk = {
        risk["_raw_id"]: risk["id"]
        for risk in risks
    }
    for risk in risks:
        risk.pop("_raw_id", None)
    valid_risk_ids = {risk["id"] for risk in risks}

    tests = []
    for item in raw.get("tests") or []:
        if not isinstance(item, dict):
            continue
        linked_risks = []
        for raw_id in _as_string_list(item.get("risk_ids")):
            normalized_id = raw_to_normalized_risk.get(raw_id, raw_id)
            if normalized_id in valid_risk_ids and normalized_id not in linked_risks:
                linked_risks.append(normalized_id)
        if not linked_risks:
            continue
        tests.append({
            "id": f"T{len(tests) + 1}",
            "risk_ids": linked_risks,
            "priority": min(
                (risk["priority"] for risk in risks if risk["id"] in linked_risks),
                key=lambda value: int(value[1]),
            ),
            "title": str(item.get("title") or f"Regression scenario {len(tests) + 1}").strip(),
            "preconditions": _as_string_list(item.get("preconditions")) or ["QE cần xác định test data phù hợp."],
            "steps": _as_string_list(item.get("steps")) or ["Thực hiện scenario theo failure hypothesis."],
            "expected": _as_string_list(item.get("expected")) or ["Hành vi phải tuân thủ acceptance criteria đã duyệt."],
            "side_effects": _as_string_list(item.get("side_effects")) or ["Xác minh side effect liên quan."],
            "mutation_caught": str(item.get("mutation_caught") or "Failure hypothesis tương ứng xảy ra.").strip(),
        })

    used_evidence_ids = {
        evidence_id for risk in risks for evidence_id in risk["evidence_ids"]
    }
    evidence = []
    for evidence_id in sorted(used_evidence_ids, key=lambda value: int(value[1:])):
        source = catalog_by_id[evidence_id]
        model_item = raw_evidence.get(evidence_id, {})
        classification = str(model_item.get("classification") or "").lower()
        if classification not in _CLASSIFICATIONS:
            classification = "contextual"
        evidence.append({
            "id": evidence_id,
            "source": source["source"],
            "title": source["title"],
            "date": source.get("date") or "",
            "kind": source["kind"],
            "classification": classification,
            "claim": str(model_item.get("claim") or f"Nguồn liên quan: {source['title']}").strip(),
        })

    open_questions = _as_string_list(raw.get("open_questions"))
    for risk in risks:
        open_questions.extend(question for question in risk["open_questions"] if question not in open_questions)

    unmitigated_p0 = any(
        risk["priority"] == "P0"
        and risk["confidence"] in {"medium", "high"}
        and risk["coverage"] != "covered"
        for risk in risks
    )
    needs_review = any(
        risk["priority"] in {"P0", "P1"} and risk["coverage"] != "covered"
        for risk in risks
    ) or bool(open_questions)
    if not risks:
        verdict = "INSUFFICIENT_EVIDENCE"
    elif unmitigated_p0:
        verdict = "FAIL"
    elif needs_review:
        verdict = "REVIEW"
    else:
        verdict = "PASS"

    summary = str(raw.get("summary") or "").strip()
    if verdict == "INSUFFICIENT_EVIDENCE":
        summary = "Chưa có đủ dữ liệu lịch sử để đưa ra đánh giá đáng tin cậy."
    elif not summary:
        summary = {
            "PASS": "Chưa phát hiện rủi ro quan trọng nào còn thiếu kiểm thử trong phạm vi đã kiểm tra.",
            "REVIEW": "Có rủi ro hoặc thông tin chưa rõ cần QE và người phụ trách xem xét trước khi phát hành.",
            "FAIL": "Có rủi ro P0 dựa trên dữ liệu lịch sử nhưng chưa được kiểm thử đầy đủ.",
        }[verdict]

    report = {
        "report_version": "1.0",
        "change": {
            "title": f"{issue['key']} — {issue['summary']}",
            "sources": list(dict.fromkeys([issue["url"], *(change_sources or [])])),
        },
        "summary": summary,
        "change_fingerprint": _as_string_list(raw.get("change_fingerprint")),
        "verdict": verdict,
        "source_coverage": {
            "searched": searched or ["Jira"],
            "gaps": list(dict.fromkeys(gaps)),
        },
        "risks": sorted(risks, key=lambda item: item["risk_score"], reverse=True),
        "tests": tests,
        "evidence": evidence,
        "open_questions": list(dict.fromkeys(open_questions)),
    }
    report["evidence_by_id"] = {item["id"]: item for item in evidence}
    report["counts"] = {
        priority: sum(1 for risk in risks if risk["priority"] == priority)
        for priority in ("P0", "P1", "P2", "P3")
    }
    return report


def _matches_impact_mechanism(text: str, definition: dict[str, Any]) -> bool:
    return any(
        re.search(pattern, text, flags=re.IGNORECASE)
        for pattern in definition.get("patterns") or ()
    )


def _changed_files_from_context(change_context: str) -> list[dict[str, Any]]:
    """Extract stable file nodes and their available diff excerpts."""
    content = (change_context or "").strip()
    if not content:
        return []

    entries: list[dict[str, Any]] = []
    by_label: dict[str, dict[str, Any]] = {}
    lines = content.splitlines()
    in_file_list = False
    for line in lines:
        stripped = line.strip()
        if stripped == "Changed files:":
            in_file_list = True
            continue
        if in_file_list and (
            not stripped
            or stripped.startswith("Diff excerpts ")
        ):
            in_file_list = False
        if not in_file_list:
            continue
        match = re.match(r"^-\s+\[([^\]]+)\]\s+(.+?)\s*$", stripped)
        if not match:
            continue
        change_type, path_label = match.groups()
        if path_label in by_label:
            continue
        entry = {
            "path": path_label,
            "change_type": change_type.lower(),
            "diff_available": False,
            "_scan_text": path_label,
        }
        entries.append(entry)
        by_label[path_label] = entry
        if len(entries) >= 50:
            break

    current_diff_label = ""
    diff_lines: list[str] = []

    def attach_diff() -> None:
        if not current_diff_label:
            return
        entry = by_label.get(current_diff_label)
        if not entry:
            return
        excerpt = "\n".join(diff_lines).strip()
        entry["_scan_text"] = f"{entry['path']}\n{excerpt}"[:8000]
        entry["diff_available"] = bool(
            excerpt and not excerpt.startswith("[Diff unavailable:")
        )

    for line in lines:
        if line.startswith("### "):
            attach_diff()
            current_diff_label = line[4:].strip()
            diff_lines = []
        elif current_diff_label:
            diff_lines.append(line)
    attach_diff()

    if not entries:
        for match in _MANUAL_FILE_PATTERN.finditer(content):
            path = match.group(1)
            if path in by_label:
                continue
            entry = {
                "path": path,
                "change_type": "mentioned",
                "diff_available": False,
                "_scan_text": path,
            }
            entries.append(entry)
            by_label[path] = entry
            if len(entries) >= 50:
                break

    for index, entry in enumerate(entries, start=1):
        entry["id"] = f"F{index}"
    return entries


def _change_context_gap_count(change_context: str) -> int:
    summary = gitsvc.context_summary(change_context)
    if not summary:
        return 0

    def number(value: Any) -> int:
        match = re.search(r"\d+", str(value or ""))
        return int(match.group()) if match else 0

    return sum(
        number(summary.get(field))
        for field in (
            "unavailable_diffs",
            "truncated_files",
            "file_names_omitted",
            "context_diffs_omitted",
        )
    )


def build_change_impact_graph(
    report: dict[str, Any],
    change_context: str,
) -> dict[str, Any]:
    """Build a transparent design-coverage graph without claiming runtime proof."""
    internal_files = _changed_files_from_context(change_context)
    description_match = re.search(
        r"(?:^|\n)MR description:\n(.*?)(?:\n\nChanged files:|\Z)",
        change_context or "",
        flags=re.DOTALL,
    )
    global_text = "\n".join([
        (
            description_match.group(1)
            if description_match
            else (change_context or "")
        ),
        " ".join(str(item) for item in report.get("change_fingerprint") or []),
    ])

    selected_definitions = [
        definition
        for definition in _IMPACT_MECHANISMS
        if _matches_impact_mechanism(global_text, definition)
    ]
    if internal_files and not selected_definitions:
        selected_definitions = [{
            "key": "unclassified",
            "label": "Cơ chế chưa phân loại",
            "patterns": (),
        }]

    mechanisms: list[dict[str, Any]] = []
    mechanism_definition_by_id: dict[str, dict[str, Any]] = {}
    for index, definition in enumerate(selected_definitions, start=1):
        mechanism_id = f"M{index}"
        matching_files = [
            item["id"]
            for item in internal_files
            if (
                definition["key"] == "unclassified"
                or _matches_impact_mechanism(item["_scan_text"], definition)
            )
        ]
        mechanism = {
            "id": mechanism_id,
            "key": definition["key"],
            "label": definition["label"],
            "file_ids": matching_files,
            "basis": "heuristic",
        }
        mechanisms.append(mechanism)
        mechanism_definition_by_id[mechanism_id] = definition

    risks: list[dict[str, Any]] = []
    for risk in report.get("risks") or []:
        risk_text = "\n".join(
            str(risk.get(field) or "")
            for field in (
                "hypothesis",
                "change_connection",
                "business_impact",
            )
        )
        mechanism_ids = [
            mechanism["id"]
            for mechanism in mechanisms
            if (
                mechanism["key"] == "unclassified"
                or _matches_impact_mechanism(
                    risk_text,
                    mechanism_definition_by_id[mechanism["id"]],
                )
            )
        ]
        risks.append({
            "id": risk["id"],
            "label": risk.get("hypothesis") or risk["id"],
            "priority": risk.get("priority") or "",
            "mechanism_ids": mechanism_ids,
        })

    tests = [{
        "id": test["id"],
        "label": test.get("title") or test["id"],
        "priority": test.get("priority") or "",
        "risk_ids": list(test.get("risk_ids") or []),
    } for test in report.get("tests") or []]

    edges: list[dict[str, str]] = []
    for mechanism in mechanisms:
        edges.extend({
            "from": file_id,
            "to": mechanism["id"],
            "relation": "may_impact",
            "confidence": "heuristic",
        } for file_id in mechanism["file_ids"])
    for risk in risks:
        edges.extend({
            "from": mechanism_id,
            "to": risk["id"],
            "relation": "may_cause",
            "confidence": "heuristic",
        } for mechanism_id in risk["mechanism_ids"])
    for test in tests:
        edges.extend({
            "from": risk_id,
            "to": test["id"],
            "relation": "covered_by_design",
            "confidence": "exact",
        } for risk_id in test["risk_ids"])

    mapped_file_ids = {
        file_id
        for mechanism in mechanisms
        for file_id in mechanism["file_ids"]
    }
    linked_risk_ids = {
        risk_id
        for test in tests
        for risk_id in test["risk_ids"]
    }
    material_risks = [
        risk for risk in risks if risk["priority"] in {"P0", "P1"}
    ]
    material_covered = sum(
        1 for risk in material_risks if risk["id"] in linked_risk_ids
    )
    unmapped_file_ids = [
        item["id"] for item in internal_files if item["id"] not in mapped_file_ids
    ]
    unmapped_risk_ids = [
        risk["id"] for risk in risks if not risk["mechanism_ids"]
    ]
    diff_gap_count = _change_context_gap_count(change_context)
    if not internal_files:
        status = "INSUFFICIENT_CONTEXT"
    elif (
        material_covered < len(material_risks)
        or diff_gap_count
        or unmapped_file_ids
        or any(item["key"] == "unclassified" for item in mechanisms)
        or any(
            risk["id"] in unmapped_risk_ids
            for risk in material_risks
        )
    ):
        status = "REVIEW_GAPS"
    else:
        status = "READY_FOR_QE_REVIEW"

    public_files = [{
        key: item[key]
        for key in ("id", "path", "change_type", "diff_available")
    } for item in internal_files]
    return {
        "version": "1.0",
        "files": public_files,
        "mechanisms": mechanisms,
        "risks": risks,
        "tests": tests,
        "edges": edges,
        "coverage": {
            "status": status,
            "material_total": len(material_risks),
            "material_covered": material_covered,
            "material_percent": (
                round(material_covered * 100 / len(material_risks))
                if material_risks else None
            ),
            "all_risks_total": len(risks),
            "all_risks_covered": sum(
                1 for risk in risks if risk["id"] in linked_risk_ids
            ),
            "changed_files_total": len(public_files),
            "files_mapped": len(mapped_file_ids),
            "unmapped_file_ids": unmapped_file_ids,
            "unmapped_risk_ids": unmapped_risk_ids,
            "diff_gap_count": diff_gap_count,
        },
        "methodology": {
            "file_to_mechanism": "heuristic",
            "mechanism_to_risk": "heuristic",
            "risk_to_test": "exact",
        },
        "disclaimer": (
            "Graph đo độ bao phủ ở bước thiết kế; không chứng minh test đã chạy/pass "
            "hoặc sản phẩm đã sẵn sàng phát hành."
        ),
    }


def _validate_report(report: dict[str, Any]) -> None:
    repo_root = REPO_ROOT
    validator_path = repo_root / ".agents/skills/quality-time-machine/scripts/validate_report.py"
    if not validator_path.exists():
        raise QualityTimeMachineError("Không tìm thấy report validator của Quality Time Machine.")
    spec = importlib.util.spec_from_file_location("quality_time_machine_validator", validator_path)
    if spec is None or spec.loader is None:
        raise QualityTimeMachineError("Không load được report validator.")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    errors = module.validate(report)
    if errors:
        raise QualityTimeMachineError("Report không đạt quality gate: " + "; ".join(errors[:5]))


def regression_copy_text(report: dict[str, Any]) -> str:
    lines = [
        f"Quality Time Machine — {report['change']['title']}",
        f"Kết luận: {report['verdict']}",
        "",
    ]
    for test in report.get("tests", []):
        lines.append(f"{test['id']} [{test['priority']}] {test['title']}")
        lines.append("Điều kiện chuẩn bị: " + "; ".join(test["preconditions"]))
        lines.append("Các bước: " + "; ".join(test["steps"]))
        lines.append("Kết quả mong đợi: " + "; ".join(test["expected"]))
        lines.append("Tác động cần kiểm tra: " + "; ".join(test["side_effects"]))
        lines.append("Lỗi có thể phát hiện: " + test["mutation_caught"])
        lines.append("")
    return "\n".join(lines).strip()


def analyze(
    key: str,
    force_refresh: bool = False,
    change_context: str = "",
    issue: dict[str, Any] | None = None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    normalized_key = key.strip().upper()
    if issue is None:
        try:
            issue = jsvc.get_issue(normalized_key)
        except jsvc.JiraError as exc:
            raise QualityTimeMachineError(str(exc)) from None
    elif issue.get("key") != normalized_key:
        raise QualityTimeMachineError("Jira snapshot không khớp ticket cần phân tích.")

    catalog, searched, gaps = _collect_evidence(issue)
    change_context = (change_context or "").strip()
    gitlab_mr = gitsvc.context_summary(change_context)
    change_sources = [gitlab_mr["url"]] if gitlab_mr and gitlab_mr.get("url") else []
    if gitlab_mr:
        searched.insert(0, "GitLab MR (current change)")
    if not change_context:
        gaps.append("Chưa có thông tin kỹ thuật từ Merge Request hoặc code thay đổi.")
    catalog = _canonicalize_catalog(catalog)
    searched = list(dict.fromkeys(searched))
    gaps = sorted(set(gaps))
    fingerprint = _analysis_fingerprint(
        issue,
        catalog,
        searched,
        gaps,
        change_context=change_context,
    )

    with _analysis_lock(issue["key"]):
        if not force_refresh:
            cached = _cache_get(issue["key"], fingerprint)
            if cached:
                cached_report, version, created_at = cached
                if "impact_graph" not in cached_report:
                    cached_report["impact_graph"] = build_change_impact_graph(
                        cached_report,
                        change_context,
                    )
                _validate_report(cached_report)
                cached_report["regression_copy_text"] = regression_copy_text(cached_report)
                return issue, _attach_analysis_meta(
                    cached_report,
                    fingerprint=fingerprint,
                    version=version,
                    created_at=created_at,
                    cache_hit=True,
                    issue=issue,
                    source_count=len(catalog),
                    has_change_context=bool(change_context),
                )

        # LLM thỉnh thoảng trả JSON sai cú pháp (thiếu dấu phẩy, quote chưa escape) — thử lại 1 lần với
        # yêu cầu JSON chặt thay vì báo lỗi ngay.
        for attempt in range(2):
            raw_text = llm.generate_release_premortem(
                issue,
                catalog,
                gaps,
                change_context=change_context,
                **({"strict_json": True} if attempt else {}),
            )
            try:
                raw_report = _extract_json(raw_text)
                break
            except QualityTimeMachineError:
                if attempt:
                    raise
        if raw_report.get("timed_out"):
            # Không lưu cache và không hiện như "Chưa đủ dữ liệu": đây là lỗi chờ Claude, không phải thiếu evidence.
            raise QualityTimeMachineError(
                f"Claude Code chưa phân tích xong sau {llm.PREMORTEM_TIMEOUT_SECONDS + llm.PREMORTEM_RETRY_TIMEOUT_SECONDS} "
                "giây (đã thử 2 lần). Kết quả không được lưu — bấm phân tích lại sau ít phút.")
        report = _normalize_report(
            raw_report,
            issue,
            catalog,
            searched,
            gaps,
            change_sources=change_sources,
        )
        report["impact_graph"] = build_change_impact_graph(report, change_context)
        _validate_report(report)
        report["regression_copy_text"] = regression_copy_text(report)
        stored = _cache_put(issue["key"], fingerprint, report)
        version, created_at = stored or (
            None,
            datetime.now().astimezone().isoformat(timespec="seconds"),
        )
        return issue, _attach_analysis_meta(
            report,
            fingerprint=fingerprint,
            version=version,
            created_at=created_at,
            cache_hit=False,
            issue=issue,
            source_count=len(catalog),
            has_change_context=bool(change_context),
        )
