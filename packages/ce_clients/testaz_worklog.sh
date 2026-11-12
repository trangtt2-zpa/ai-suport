#!/bin/zsh
# Log work TestAZ tự động (launchd vn.zalopay.testaz-worklog, T2–T6 10:00 + 17:15).
# Chạy tay: packages/ce_clients/testaz_worklog.sh [--date YYYY-MM-DD | --catchup | --dry]
#   17:15 (không tham số, sau 12h) → log hôm nay.
#   10:00 (không tham số, trước 12h, hoặc --catchup) → log bù ngày làm việc trước (thứ 2 bù thứ 6 → CN).
#   --dry → chỉ in kế hoạch, không ghi. Script Python chỉ log phần thiếu nên chạy lại an toàn.
# Token TESTAZ_PAT / JIRA_API_TOKEN lấy từ .env ở gốc repo (cần Full Disk Access cho /bin/zsh vì repo nằm trong ~/Documents).
unset TESTAZ_PAT   # biến export cũ trong shell không được đè .env
export PATH="/usr/local/bin:/opt/homebrew/bin:/usr/bin:/bin:$PATH"
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
PY="$ROOT/.venv/bin/python"
LOG="$HOME/Library/Logs/testaz-worklog.log"
notify() { osascript -e "display notification \"$1\" with title \"TestAZ worklog\"" >/dev/null 2>&1; }

mode=(--run)
args=("$@")
if [[ "$1" == "--dry" ]]; then mode=(); args=("${@:2}"); fi
if [[ ${#args[@]} -eq 0 && $(date +%H) -lt 12 ]]; then args=(--catchup); fi

echo "=== $(date '+%F %T') start ${args[*]} ${mode[*]} ===" >> "$LOG"
out="$("$PY" "$ROOT/packages/ce_clients/testaz_worklog.py" "${args[@]}" "${mode[@]}" 2>&1)"; rc=$?
print -r -- "$out" >> "$LOG"

if [[ $rc -ne 0 ]]; then
  notify "Lỗi ${args[*]} — $(print -r -- "$out" | grep -m1 -E '❌|Error' | cut -c1-120) — xem $LOG"
  exit $rc
fi
total="$(print -r -- "$out" | grep -E '^Tổng' | tail -1)"
unmapped="$(print -r -- "$out" | grep -c 'chưa map')"
[[ ${#mode[@]} -gt 0 && -n "$total" && "$total" != "Tổng: 0 "* ]] && notify "$total${unmapped:+ · $unmapped issue chưa map}"
exit 0
