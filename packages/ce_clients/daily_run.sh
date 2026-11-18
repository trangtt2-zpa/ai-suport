#!/bin/zsh
# Luồng đầu ngày (launchd vn.zalopay.ce-agent-daily, T2–T6 10:00): chạy skill ce-daily bằng Claude Code headless.
# Chạy tay: packages/ce_clients/daily_run.sh      Log: ~/Library/Logs/ce-agent-daily.log
# Chỉ cấp các công cụ cần cho luồng (không có xoá Jira/TestAZ, không close bug); việc nhạy cảm vào mục "Chờ bạn duyệt".
export PATH="/usr/local/bin:/opt/homebrew/bin:/usr/bin:/bin:$PATH"
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
LOG="$HOME/Library/Logs/ce-agent-daily.log"
OUT="$(mktemp -t ce-daily)"
cd "$ROOT" || exit 1
echo "=== $(date '+%F %T') ===" >> "$LOG"

ALLOWED=(
  Read Write Edit Glob Grep Skill
  "Bash(python3 packages/ce_clients/*)" "Bash(.venv/bin/python*)" "Bash(curl*)" "Bash(date*)" "Bash(ls*)" "Bash(mkdir*)"
  mcp__atlassian__jira_search mcp__atlassian__jira_get_issue mcp__atlassian__jira_get_transitions
  mcp__atlassian__jira_transition_issue mcp__atlassian__jira_update_issue mcp__atlassian__jira_add_comment
  mcp__atlassian__jira_edit_comment mcp__atlassian__jira_create_issue mcp__atlassian__jira_create_issue_link
  mcp__atlassian__jira_get_issue_development_info mcp__atlassian__confluence_search mcp__atlassian__confluence_get_page
  mcp__testaz__get_test_case_by_number mcp__testaz__search_test_cases mcp__testaz__list_executions
  mcp__testaz__get_execution_target_report mcp__testaz__list_execution_targets mcp__testaz__create_execution
)

claude -p "Dùng skill ce-daily để chạy luồng đầu ngày theo đúng skill. Hôm nay là $(date '+%F')." \
  --allowedTools "${ALLOWED[@]}" > "$OUT" 2>> "$LOG" &
PID=$!
( sleep 5400; kill "$PID" 2>/dev/null ) &   # tối đa 90 phút
WATCH=$!
wait "$PID"; RC=$?
kill "$WATCH" 2>/dev/null

cat "$OUT" >> "$LOG"
SUMMARY="$(tail -n 3 "$OUT" | tr '\n' ' ' | cut -c1-220)"
[ -z "$SUMMARY" ] && SUMMARY="ce-daily kết thúc (mã $RC), xem $LOG"
osascript -e "display notification \"$SUMMARY\" with title \"CE daily $(date '+%d/%m')\"" 2>/dev/null
rm -f "$OUT"
exit $RC
