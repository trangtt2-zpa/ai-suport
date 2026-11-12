#!/bin/zsh
# Sao lưu .data/ của CE Agent hằng ngày (launchd vn.zalopay.ce-agent-backup). Chạy tay: packages/ce_clients/backup_data.sh
export PATH="/usr/local/bin:/opt/homebrew/bin:/usr/bin:/bin:$PATH"
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
LOG="$HOME/Library/Logs/ce-agent-backup.log"
echo "=== $(date '+%F %T') ===" >> "$LOG"
"$ROOT/.venv/bin/python" "$ROOT/packages/ce_clients/backup_data.py" "$@" >> "$LOG" 2>&1; rc=$?
[[ $rc -ne 0 ]] && osascript -e 'display notification "Sao lưu .data lỗi — xem ~/Library/Logs/ce-agent-backup.log" with title "CE Agent"' >/dev/null 2>&1
exit $rc
