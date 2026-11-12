#!/bin/zsh
# Smoke CS Tool theo lịch (launchd vn.zalopay.ce-agent-smoke, T2–T6 09:00): locator canary headless, chỉ đọc.
# Chạy tay: packages/ce_clients/smoke_canary.sh [--notify]    Exit: 0 ok · 1 UI đổi · 2 phiên hết hạn
export PATH="/usr/local/bin:/opt/homebrew/bin:/usr/bin:/bin:$PATH"
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
LOG="$HOME/Library/Logs/ce-agent-smoke.log"
echo "=== $(date '+%F %T') ===" >> "$LOG"
"$ROOT/.venv/bin/python" "$ROOT/apps/ce_workflow_agent/smoke_canary.py" --notify >> "$LOG" 2>&1
exit $?
