"""Safe web wrapper for the bundled qc-report CLI workflow."""

from __future__ import annotations

import json
import os
import re
import shlex
import shutil
import subprocess
from datetime import datetime
from pathlib import Path
from app_paths import REPO_ROOT

from services import service_jira as jsvc


PROJECT_ROOT = REPO_ROOT
CLI_ROOT = PROJECT_ROOT / "reference" / "qc-report-cli-master"
CLI_ENTRYPOINT = CLI_ROOT / "src" / "commands" / "run-testlink-qc.ts"
DEFAULT_CHROME_PATHS = (
    Path("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"),
    Path("/Applications/Google Chrome for Testing.app/Contents/MacOS/Google Chrome for Testing"),
)
VALID_ENVIRONMENTS = {"QC", "STG", "PRD"}
_TICKET_RE = re.compile(r"^[A-Z][A-Z0-9]+-\d+$", re.I)
_TEST_CASE_RE = re.compile(r"^(?:TEST-)?([1-9]\d*)$", re.I)


class QcReportError(Exception):
    pass


def normalize_sprint(value: str, year: int | None = None) -> str:
    text = (value or "").strip().upper()
    if not text:
        return ""
    year = year or datetime.now().year
    match = re.fullmatch(r"(\d{1,2})\.?([A-Z])", text)
    if match:
        return f"{year}.{int(match.group(1)):02d}.{match.group(2)}"
    match = re.fullmatch(r"(\d{4})\.(\d{1,2})\.([A-Z])", text)
    if match:
        return f"{match.group(1)}.{int(match.group(2)):02d}.{match.group(3)}"
    match = re.search(r"(?:SPRINT\s+)?(\d{2})\.(\d{1,2})\.([A-Z])", text)
    if match:
        return f"20{match.group(1)}.{int(match.group(2)):02d}.{match.group(3)}"
    raise QcReportError('Sprint không hợp lệ. Dùng dạng "8B", "08.B" hoặc "2026.08.B".')


def normalize_inputs(ticket: str, environment: str, sprint: str = "", test_case_ids: str = "") -> dict:
    ticket = (ticket or "").strip().upper()
    environment = (environment or "").strip().upper()
    if not _TICKET_RE.fullmatch(ticket):
        raise QcReportError("Jira key không hợp lệ, ví dụ: PC-1234.")
    if environment not in VALID_ENVIRONMENTS:
        raise QcReportError("Môi trường phải là QC, STG hoặc PRD.")
    normalized_ids = []
    for raw in re.split(r"[\s,;]+", test_case_ids or ""):
        if not raw:
            continue
        match = _TEST_CASE_RE.fullmatch(raw)
        if not match:
            raise QcReportError(f'Test case ID "{raw}" không hợp lệ; dùng TEST-134000 hoặc 134000.')
        value = f"TEST-{match.group(1)}"
        if value not in normalized_ids:
            normalized_ids.append(value)
    if environment == "QC" and normalized_ids:
        raise QcReportError("Chỉ STG/PRD hỗ trợ chọn TestLink test case ID thủ công.")
    return {
        "ticket": ticket,
        "environment": environment,
        "sprint": normalize_sprint(sprint),
        "test_case_ids": normalized_ids,
    }


def _chrome_path() -> Path:
    configured = os.getenv("TESTLINK_CHROME_EXECUTABLE", "").strip()
    if configured:
        return Path(configured).expanduser()
    return next((path for path in DEFAULT_CHROME_PATHS if path.is_file()), DEFAULT_CHROME_PATHS[0])


def _runner() -> tuple[list[str] | None, str]:
    configured = os.getenv("QC_REPORT_COMMAND", "").strip()
    if configured:
        return shlex.split(configured), "configured"
    installed = shutil.which("qc-report")
    if installed:
        return [installed], "installed"
    bun = shutil.which("bun")
    if bun:
        return [bun, "run", str(CLI_ENTRYPOINT)], "source"
    return None, "missing"


def configuration_status() -> dict:
    runner, runner_kind = _runner()
    missing = []
    if not runner:
        missing.append("Bun 1.3+ hoặc lệnh qc-report")
    elif runner_kind == "source" and not (CLI_ROOT / "node_modules" / "playwright").is_dir():
        missing.append("Playwright dependencies (npm ci)")
    credential_sources = {
        "QC_USER": os.getenv("QC_USER"),
        "QC_PASS": os.getenv("QC_PASS"),
        "QC_OTP_SECRET": os.getenv("QC_OTP_SECRET"),
        "QC_JIRA_TOKEN": os.getenv("QC_JIRA_TOKEN") or os.getenv("JIRA_API_TOKEN"),
    }
    missing.extend(key for key, value in credential_sources.items() if not (value or "").strip())
    chrome = _chrome_path()
    if not chrome.is_file():
        missing.append("Chrome executable")
    return {
        "ready": not missing,
        "missing": missing,
        "runner": runner_kind,
        "cli_root": str(CLI_ROOT),
        "chrome": str(chrome),
    }


def preview(ticket: str, environment: str, sprint: str = "", test_case_ids: str = "") -> dict:
    values = normalize_inputs(ticket, environment, sprint, test_case_ids)
    issue = jsvc.get_issue(values["ticket"])
    actions = []
    if values["environment"] == "QC":
        actions = [
            "Yêu cầu Story đang ở trạng thái In Test.",
            "Tạo hoặc dùng lại QC build và test case trong plan của sprint.",
            "Gắn test case vào plan và đánh kết quả Passed.",
            "Đặt SBQC Status = PASSED và sync report sang Jira.",
            "Chuyển Test Run liên kết sang Ready For Testing QC.",
        ]
    else:
        selection = (
            "Dùng đúng các test case ID đã chọn."
            if values["test_case_ids"]
            else "Xác minh test case tương ứng đã Passed ở QC trước khi tiếp tục."
        )
        actions = [
            selection,
            f"Tạo hoặc dùng lại {values['environment']} build trong plan của sprint.",
            f"Đánh Passed trên {values['environment']} và sync report sang Jira.",
            "Không thay đổi trạng thái Test Run liên kết.",
        ]
    blockers = []
    if issue.get("issue_type") and issue["issue_type"].strip().lower() != "story":
        blockers.append(
            f"QC Report CLI chỉ hỗ trợ Jira Story; {values['ticket']} hiện là {issue['issue_type']}."
        )
    if values["environment"] == "QC" and issue.get("status", "").strip().lower() != "in test":
        blockers.append(f"QC chỉ chạy khi Story ở In Test; hiện tại là {issue.get('status') or 'không xác định'}.")
    config = configuration_status()
    if not config["ready"]:
        blockers.append("Môi trường chạy CLI chưa sẵn sàng: " + ", ".join(config["missing"]) + ".")
    return {
        **values,
        "issue": issue,
        "actions": actions,
        "config": config,
        "blockers": blockers,
        "can_execute": not blockers,
    }


def _runtime_env() -> dict[str, str]:
    env = os.environ.copy()
    mappings = {
        "QC_JIRA_TOKEN": os.getenv("QC_JIRA_TOKEN") or os.getenv("JIRA_API_TOKEN"),
        "JIRA_BASE_URL": os.getenv("JIRA_BASE_URL") or os.getenv("JIRA_URL"),
        "TESTLINK_BASE_URL": os.getenv("TESTLINK_BASE_URL") or os.getenv("TESTLINK_URL"),
        "TESTLINK_CHROME_EXECUTABLE": str(_chrome_path()),
    }
    for key, value in mappings.items():
        if value:
            env[key] = value
    return env


def _redact(text: str, env: dict[str, str]) -> str:
    safe = text or ""
    for key in ("QC_PASS", "QC_OTP_SECRET", "QC_JIRA_TOKEN", "JIRA_API_TOKEN"):
        value = env.get(key, "")
        if value:
            safe = safe.replace(value, "[REDACTED]")
    return safe


def execute(ticket: str, environment: str, sprint: str = "", test_case_ids: str = "") -> dict:
    values = normalize_inputs(ticket, environment, sprint, test_case_ids)
    config = configuration_status()
    if not config["ready"]:
        raise QcReportError("Chưa thể chạy QC Report: " + ", ".join(config["missing"]) + ".")
    runner, _ = _runner()
    command = [*runner, f"--environment={values['environment']}", values["ticket"]]
    if values["sprint"]:
        command.append(values["sprint"])
    command.extend(f"--test-case={case_id}" for case_id in values["test_case_ids"])
    env = _runtime_env()
    try:
        completed = subprocess.run(
            command,
            cwd=CLI_ROOT,
            env=env,
            capture_output=True,
            text=True,
            timeout=int(os.getenv("QC_REPORT_TIMEOUT_SECONDS", "900")),
        )
    except subprocess.TimeoutExpired:
        raise QcReportError("QC Report quá thời gian chờ; kiểm tra Chrome/TestLink trước khi chạy lại.") from None
    except OSError as exc:
        raise QcReportError(f"Không khởi động được QC Report CLI: {exc}") from None
    stdout = _redact(completed.stdout, env).strip()
    stderr = _redact(completed.stderr, env).strip()
    if completed.returncode != 0:
        detail = stderr or stdout or f"exit code {completed.returncode}"
        raise QcReportError(detail[-3000:])
    try:
        result = json.loads(stdout)
    except json.JSONDecodeError:
        raise QcReportError("CLI chạy xong nhưng không trả về JSON hợp lệ.") from None
    return {"result": result, "log": stderr[-5000:]}
