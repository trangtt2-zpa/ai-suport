"""Read-only Microsoft Teams evidence adapter for CE Quality Time Machine.

The app cannot reuse the access token owned by the Codex Teams connector. At
runtime it reads Microsoft Graph with a dedicated token and stores only the
minimal, CE-scoped bug evidence needed by Quality Time Machine. Sender names and
raw conversation metadata are intentionally not persisted.
"""

from __future__ import annotations

import html
import json
import os
import re
import sqlite3
from datetime import datetime, timedelta, timezone
from html.parser import HTMLParser
from pathlib import Path
from app_paths import APP_DIR
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode
from urllib.request import Request, urlopen


GRAPH_URL = "https://graph.microsoft.com/v1.0"
ACCESS_TOKEN = os.getenv("TEAMS_GRAPH_ACCESS_TOKEN", "").strip()
TENANT_ID = os.getenv("TEAMS_TENANT_ID", "").strip()
CLIENT_ID = os.getenv("TEAMS_CLIENT_ID", "").strip()
CLIENT_SECRET = os.getenv("TEAMS_CLIENT_SECRET", "").strip()
CACHE_PATH = Path(os.getenv(
    "QTM_TEAMS_CACHE_PATH",
    str(APP_DIR / ".data" / "qtm_teams.sqlite3"),
))
SYNC_DAYS = max(1, int(os.getenv("QTM_TEAMS_SYNC_DAYS", "30")))
MAX_MESSAGES_PER_SOURCE = max(
    10,
    min(50, int(os.getenv("QTM_TEAMS_MAX_MESSAGES_PER_SOURCE", "50"))),
)

PRODUCTION_TEAM_ID = os.getenv(
    "QTM_TEAMS_PRODUCTION_TEAM_ID",
    "7227dc9a-2dc9-4f7c-89a0-64715f415d2a",
).strip()

# Explicit allowlist. This avoids silently widening the scope when a new channel
# is added to the production Team.
SOURCES = (
    {
        "kind": "channel",
        "container_id": "19:9HqhHEeLcymQWVSSBFCWal-5x01yxkk7eStGjOT6gEw1@thread.tacv2",
        "team_id": PRODUCTION_TEAM_ID,
        "name": "Zalopay Production Communication Channel / General",
        "domain_hint": "",
    },
    {
        "kind": "channel",
        "container_id": "19:491b8075a2774da584c2781a613582d6@thread.tacv2",
        "team_id": PRODUCTION_TEAM_ID,
        "name": "Zalopay Production Communication Channel / 🐞 Bug Report",
        "domain_hint": "",
    },
    {
        "kind": "channel",
        "container_id": "19:b5da8874135e411bb850f51030fa7de6@thread.tacv2",
        "team_id": PRODUCTION_TEAM_ID,
        "name": "Zalopay Production Communication Channel / 🚨 Emergency",
        "domain_hint": "",
    },
    {
        "kind": "channel",
        "container_id": "19:fbf3ab13b6df4fd18f181ee1a0ec75bc@thread.tacv2",
        "team_id": PRODUCTION_TEAM_ID,
        "name": "Zalopay Production Communication Channel / Issues",
        "domain_hint": "",
    },
    {
        "kind": "chat",
        "container_id": "19:01703f3141da4245b090acf3fb2c5cc6@thread.skype",
        "team_id": "",
        "name": "BUG_CSTOOL",
        "domain_hint": "cstool",
    },
    {
        "kind": "chat",
        "container_id": "19:c03e7d9d4c854edc951baac42c1e1d49@thread.v2",
        "team_id": "",
        "name": "Submit ticket - Urgent",
        "domain_hint": "submit ticket",
    },
)

CE_PATTERNS = tuple(re.compile(pattern, re.IGNORECASE) for pattern in (
    r"\bcustomer experience\b",
    r"\bcustomer service\b",
    r"\bcxm\b",
    r"\bcstool\b",
    r"\bcs[\s_-]?tool\b",
    r"\bsubmit[\s_-]?ticket\b",
    r"\bhelp[\s_-]?center\b",
    r"\bchat[\s_-]?bot\b",
    r"\blive[\s_-]?chat\b",
    r"\buser[\s_-]?operation\b",
    r"\boutapp\b",
    r"\bpcpop-\d+\b",
    r"\bfreeze balance\b",
    r"\bmoney recovery\b",
    r"\btpe\b",
))
BUG_PATTERNS = tuple(re.compile(pattern, re.IGNORECASE) for pattern in (
    r"\bbug\b",
    r"\bincident\b",
    r"\bissue\b",
    r"\berror\b",
    r"\bfail(?:ed|ure)?\b",
    r"\btimeout\b",
    r"\bstuck\b",
    r"\burgent\b",
    r"\bemergency\b",
    r"\bproduction\b",
    r"\bprod\b",
    r"\blỗi\b",
    r"\bsự cố\b",
    r"\bkhông thể\b",
    r"\bkhông được\b",
    r"\bsai\b",
    r"\btreo\b",
))


class TeamsEvidenceError(Exception):
    pass


class _TextExtractor(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.parts: list[str] = []

    def handle_data(self, data: str) -> None:
        if data.strip():
            self.parts.append(data.strip())


def _plain_text(value: str) -> str:
    parser = _TextExtractor()
    parser.feed(html.unescape(value or ""))
    return re.sub(r"\s+", " ", " ".join(parser.parts)).strip()


def _connection() -> sqlite3.Connection:
    CACHE_PATH.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(str(CACHE_PATH), timeout=10)
    connection.execute("""
        CREATE TABLE IF NOT EXISTS teams_ce_evidence (
            source_kind TEXT NOT NULL,
            container_id TEXT NOT NULL,
            message_id TEXT NOT NULL,
            source_name TEXT NOT NULL,
            created_at TEXT NOT NULL,
            synced_at TEXT NOT NULL,
            web_url TEXT NOT NULL,
            body TEXT NOT NULL,
            PRIMARY KEY (source_kind, container_id, message_id)
        )
    """)
    connection.execute("""
        CREATE INDEX IF NOT EXISTS idx_teams_ce_created
        ON teams_ce_evidence(created_at DESC)
    """)
    return connection


def _oauth_token() -> str:
    if ACCESS_TOKEN:
        return ACCESS_TOKEN
    if not (TENANT_ID and CLIENT_ID and CLIENT_SECRET):
        raise TeamsEvidenceError(
            "Chưa cấu hình TEAMS_GRAPH_ACCESS_TOKEN hoặc bộ "
            "TEAMS_TENANT_ID/TEAMS_CLIENT_ID/TEAMS_CLIENT_SECRET."
        )
    payload = urlencode({
        "client_id": CLIENT_ID,
        "client_secret": CLIENT_SECRET,
        "scope": "https://graph.microsoft.com/.default",
        "grant_type": "client_credentials",
    }).encode("utf-8")
    request = Request(
        f"https://login.microsoftonline.com/{quote(TENANT_ID)}/oauth2/v2.0/token",
        data=payload,
        headers={"Content-Type": "application/x-www-form-urlencoded"},
        method="POST",
    )
    try:
        with urlopen(request, timeout=30) as response:
            result = json.loads(response.read().decode("utf-8"))
    except (HTTPError, URLError, TimeoutError, json.JSONDecodeError) as exc:
        raise TeamsEvidenceError(f"Không lấy được Microsoft Graph token: {exc}") from None
    token = str(result.get("access_token") or "")
    if not token:
        raise TeamsEvidenceError("Microsoft Graph không trả về access token.")
    return token


def _graph_get(path: str, token: str) -> list[dict[str, Any]]:
    url = f"{GRAPH_URL}{path}"
    rows: list[dict[str, Any]] = []
    while url:
        request = Request(
            url,
            headers={
                "Authorization": f"Bearer {token}",
                "Accept": "application/json",
            },
        )
        try:
            with urlopen(request, timeout=45) as response:
                payload = json.loads(response.read().decode("utf-8"))
        except HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")[:500]
            raise TeamsEvidenceError(
                f"Microsoft Graph từ chối đọc Teams ({exc.code}): {detail}"
            ) from None
        except (URLError, TimeoutError, json.JSONDecodeError) as exc:
            raise TeamsEvidenceError(f"Không đọc được Microsoft Teams: {exc}") from None
        rows.extend(item for item in payload.get("value", []) if isinstance(item, dict))
        url = str(payload.get("@odata.nextLink") or "")
        if len(rows) >= MAX_MESSAGES_PER_SOURCE:
            break
    return rows[:MAX_MESSAGES_PER_SOURCE]


def _source_messages(source: dict[str, str], token: str) -> list[dict[str, Any]]:
    top = MAX_MESSAGES_PER_SOURCE
    if source["kind"] == "chat":
        path = f"/chats/{quote(source['container_id'])}/messages?$top={top}"
    else:
        path = (
            f"/teams/{quote(source['team_id'])}/channels/"
            f"{quote(source['container_id'])}/messages?$top={top}&$expand=replies"
        )
    messages = _graph_get(path, token)
    if source["kind"] == "channel":
        replies = [
            reply
            for message in messages
            for reply in message.get("replies", [])
            if isinstance(reply, dict)
        ]
        messages.extend(replies)
    return messages


def _is_ce_bug(text: str, source: dict[str, str]) -> bool:
    has_bug_signal = any(pattern.search(text) for pattern in BUG_PATTERNS)
    if not has_bug_signal:
        return False
    if source.get("domain_hint"):
        return True
    return any(pattern.search(text) for pattern in CE_PATTERNS)


def sync_sources() -> dict[str, Any]:
    """Pull the allowlisted sources and persist only CE bug candidates."""
    token = _oauth_token()
    cutoff = datetime.now(timezone.utc) - timedelta(days=SYNC_DAYS)
    synced_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
    saved = 0
    scanned = 0
    source_results: list[dict[str, Any]] = []

    with _connection() as connection:
        for source in SOURCES:
            messages = _source_messages(source, token)
            source_saved = 0
            for message in messages:
                scanned += 1
                created_at = str(message.get("createdDateTime") or "")
                try:
                    created_dt = datetime.fromisoformat(created_at.replace("Z", "+00:00"))
                except ValueError:
                    continue
                if created_dt < cutoff:
                    continue
                body = _plain_text(str((message.get("body") or {}).get("content") or ""))
                if not body or not _is_ce_bug(body, source):
                    continue
                message_id = str(message.get("id") or "")
                if not message_id:
                    continue
                connection.execute(
                    """
                    INSERT INTO teams_ce_evidence (
                        source_kind, container_id, message_id, source_name,
                        created_at, synced_at, web_url, body
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(source_kind, container_id, message_id) DO UPDATE SET
                        created_at=excluded.created_at,
                        synced_at=excluded.synced_at,
                        web_url=excluded.web_url,
                        body=excluded.body
                    """,
                    (
                        source["kind"],
                        source["container_id"],
                        message_id,
                        source["name"],
                        created_at,
                        synced_at,
                        str(message.get("webUrl") or ""),
                        body[:4000],
                    ),
                )
                saved += 1
                source_saved += 1
            source_results.append({
                "name": source["name"],
                "scanned": len(messages),
                "saved": source_saved,
            })

    return {
        "saved": saved,
        "scanned": scanned,
        "sources": source_results,
        "synced_at": synced_at,
    }


def search_evidence(
    issue: dict[str, Any],
    terms: list[str],
    limit: int = 4,
) -> tuple[list[dict[str, Any]], bool, str]:
    """Return locally synced Teams evidence ranked for the current Jira change."""
    try:
        with _connection() as connection:
            rows = connection.execute(
                """
                SELECT source_name, created_at, web_url, body
                FROM teams_ce_evidence
                ORDER BY created_at DESC
                LIMIT 300
                """
            ).fetchall()
    except (OSError, sqlite3.Error) as exc:
        return [], False, f"Không đọc được Teams evidence cache: {exc}"

    if not rows:
        return [], False, (
            "Microsoft Teams đã được giới hạn cho CE nhưng chưa có dữ liệu đồng bộ."
        )

    issue_key = str(issue.get("key") or "").lower()
    summary = str(issue.get("summary") or "").lower()
    normalized_terms = [
        term.lower() for term in terms
        if len(term.strip()) >= 3
    ]
    candidates: list[tuple[int, tuple[str, str, str, str]]] = []
    for row in rows:
        source_name, created_at, web_url, body = row
        haystack = f"{source_name} {body}".lower()
        score = sum(3 for term in normalized_terms if term in haystack)
        score += sum(
            1 for word in re.findall(r"[a-z0-9_-]{4,}", summary)
            if word in haystack
        )
        if issue_key and issue_key in haystack:
            score += 10
        if not score:
            continue
        candidates.append((score, row))

    candidates.sort(key=lambda item: item[1][1], reverse=True)
    candidates.sort(key=lambda item: item[0], reverse=True)
    evidence = []
    for _, (source_name, created_at, web_url, body) in candidates[:limit]:
        evidence.append({
            "id": "",
            "kind": "Microsoft Teams",
            "title": f"CE bug signal — {source_name}",
            "source": web_url or "https://teams.microsoft.com/",
            "date": created_at,
            "body": body[:1600],
        })
    return evidence, True, ""


def status() -> dict[str, Any]:
    configured = bool(ACCESS_TOKEN or (TENANT_ID and CLIENT_ID and CLIENT_SECRET))
    try:
        with _connection() as connection:
            row = connection.execute(
                "SELECT COUNT(*), MAX(synced_at) FROM teams_ce_evidence"
            ).fetchone()
    except (OSError, sqlite3.Error):
        row = (0, None)
    return {
        "configured": configured,
        "evidence_count": int(row[0] or 0),
        "last_sync": str(row[1] or ""),
        "source_count": len(SOURCES),
        "sources": [source["name"] for source in SOURCES],
    }
