#!/usr/bin/env python3
"""Log work TestAZ cho 1 ngày từ HOẠT ĐỘNG THẬT trên Jira (project PCPOP) + git — Zalopay CE team, workstream User Operation.

Port từ qa-platform `apps/qa-toolkit/scripts/testaz_worklog.mjs` (stdlib only, cấu hình ở testaz_worklog.config.json).

    python3 packages/ce_clients/testaz_worklog.py [--date 2026-11-03] [--max 420] [--run]
    python3 packages/ce_clients/testaz_worklog.py --catchup [--run]   # bù ngày làm việc trước (thứ 2 bù thứ 6→CN)

Mặc định dry-run (chỉ in kế hoạch); --run mới ghi lên TestAZ.

1. Hoạt động trong ngày = (story/task, work type, trọng số):
   Jira (issue PCPOP mình cập nhật — changelog + comment của mình):
     tạo Bug → feature_testing x2 · bug link tới story/task (tạo / đổi trạng thái / comment) → verify_bug
     comment (mới, hoặc sửa đáng kể >= comment_edit_min_chars ký tự so với bản đã lưu) nêu lý do (khớp troubleshooting_regex: chờ dev, nguyên nhân...) → troubleshooting (workNature unplanned)
     chuyển story tới trạng thái staging/production/done/live → regression_testing x1, trạng thái khác → feature_testing x1
     comment → test_analysis x1 · sửa field/link khác → test_analysis x0.2 (story chỉ có loại này → không log)
   Git (commit của mình trong repo này) → test_case_development, 3 điểm / commit.
2. Quy về story/task: Story/Task → chính nó · sub-task → parent · Bug → story/task được link
   · Bug không link / commit → rule trong config · còn lại → automationTask.
3. Quỹ phút mỗi ngày cố định = daily_minutes trong config (420 = 7 tiếng; --max để đặt tay), gồm meeting cố định
   daily_meeting_minutes (30) ghi vào meetingTask + phần còn lại chia cho task theo điểm, bội 30 phút, tổng luôn đúng quỹ.
   Task đủ suất thì log đủ 5 work type (test_analysis, test_design, test_case_development, feature_testing, regression_testing);
   ít suất hơn thì loại có hoạt động trước, rồi test_design, feature_testing...
   Story < 30 phút → gom: chủ yếu viết automation → automationTask, còn lại → releaseTask.
4. TestAZ: task tiêu đề bắt đầu bằng `PCPOP-xxxxx` của mình trong node `node_id`; thiếu thì tạo. Task đã có worklog trong ngày →
   chỉ log phần thiếu theo từng work type (chạy lại an toàn). Cuối cùng estimate[loại] >= tổng phút đã log loại đó.
"""

import argparse
import difflib
import json
import os
import re
import subprocess
import sys
import urllib.request
import urllib.error
from collections import OrderedDict
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import jira_api  # noqa: E402  (load_env() chạy khi import → .env ở gốc repo)

HERE = Path(__file__).resolve().parent
REPO = HERE.parent.parent
CONFIG = json.loads((HERE / "testaz_worklog.config.json").read_text(encoding="utf-8"))
TESTAZ = os.getenv("TESTAZ_BASE_URL", "https://testaz.zalopay.vn").rstrip("/").removesuffix("/api/v1/mcp") + "/api/v1/mcp"
TZ = timezone(timedelta(hours=7))
UNIT = 30
ESTIMATE_OF = {"verify_bug": "feature_testing", "troubleshooting": "feature_testing", "meeting": "test_analysis"}
PROJECT = CONFIG["jira_project"]
# bản gốc comment của mình để so sánh khi comment bị sửa (Jira không trả lịch sử sửa); nằm trong thư mục .data đã gitignore
SNAP_FILE = REPO / "apps" / "ce_workflow_agent" / ".data" / "testaz_worklog_comments.json"
EDIT_MIN_CHARS = CONFIG.get("comment_edit_min_chars", 80)
AUTO = CONFIG["automationTask"]
RELEASE = CONFIG["releaseTask"]
MEETING = CONFIG["meetingTask"]
TROUBLE = re.compile(CONFIG["troubleshooting_regex"], re.I)
SPECIAL_TYPES = ("verify_bug", "troubleshooting")  # ngoài 5 loại chuẩn: chỉ log khi có bằng chứng


def load_snaps():
    try:
        return json.loads(SNAP_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def save_snaps(snaps):
    SNAP_FILE.parent.mkdir(parents=True, exist_ok=True)
    SNAP_FILE.write_text(json.dumps(snaps, ensure_ascii=False), encoding="utf-8")


def changed_chars(old, new):
    """Số ký tự thêm/xoá/đổi giữa 2 bản comment."""
    sm = difflib.SequenceMatcher(None, old, new, autojunk=False)
    return sum(max(i2 - i1, j2 - j1) for tag, i1, i2, j1, j2 in sm.get_opcodes() if tag != "equal")


class WorklogError(Exception):
    pass


# ── TestAZ MCP (JSON-RPC over HTTP) ─────────────────────────────────────────────────────────────────
class TestAZ:
    def __init__(self):
        # .env có thể ghi kèm dấu nháy hoặc tiền tố "Bearer " (copy nguyên header) → chuẩn hoá về token trần
        self.pat = re.sub(r"^Bearer\s+", "", os.getenv("TESTAZ_PAT", "").strip().strip("\"'").strip(), flags=re.I)
        if not self.pat:
            raise WorklogError("Thiếu TESTAZ_PAT trong .env (TestAZ → Profile → Personal Access Token)")
        self.sid = None
        self.rid = 0

    def _post(self, payload):
        headers = {"Authorization": f"Bearer {self.pat}", "Content-Type": "application/json",
                   "Accept": "application/json, text/event-stream"}
        if self.sid:
            headers["Mcp-Session-Id"] = self.sid
        req = urllib.request.Request(TESTAZ, data=json.dumps(payload).encode(), headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                self.sid = r.headers.get("mcp-session-id") or self.sid
                raw = r.read().decode()
        except urllib.error.HTTPError as e:
            raise WorklogError(f"TestAZ HTTP {e.code}: {e.read().decode()[:200]}")
        data = [l[5:] for l in raw.splitlines() if l.startswith("data:")]
        text = (data[-1] if data else raw).strip()
        return json.loads(text) if text else {}

    def rpc(self, method, params):
        self.rid += 1
        return self._post({"jsonrpc": "2.0", "id": self.rid, "method": method, "params": params})

    def start(self):
        self.rpc("initialize", {"protocolVersion": "2025-03-26", "capabilities": {},
                                "clientInfo": {"name": "ce-agent", "version": "1"}})
        self._post({"jsonrpc": "2.0", "method": "notifications/initialized"})

    def call(self, name, args):
        r = self.rpc("tools/call", {"name": name, "arguments": args})
        text = "".join(c.get("text", "") for c in (r.get("result") or {}).get("content", []))
        if r.get("error") or (r.get("result") or {}).get("isError"):
            msg = (r.get("error") or {}).get("message") or text[:200] or json.dumps(r)[:200]
            raise WorklogError(f"TestAZ {name}: {msg}")
        try:
            return json.loads(text)
        except ValueError:
            raise WorklogError(f"TestAZ {name}: {text[:200]}")


# ── Thời gian ───────────────────────────────────────────────────────────────────────────────────────
def parse_ts(iso):
    return datetime.strptime(iso, "%Y-%m-%dT%H:%M:%S.%f%z").astimezone(TZ)


class Collector:
    def __init__(self, day):
        self.day = day  # YYYY-MM-DD
        self.acts = []      # dict(story, summary, type, w, frm)
        self.unmapped = []
        self.notes = []      # comment sửa bị bỏ qua (sửa nhỏ / chưa có bản gốc)
        self.snaps = load_snaps()
        self.new_snaps = {}
        self.stamps = []    # mọi hoạt động của mình trong ngày → khung giờ làm việc

    def in_day(self, iso):
        return bool(iso) and parse_ts(iso).strftime("%Y-%m-%d") == self.day

    def stamp(self, iso):
        if iso and self.in_day(iso):
            self.stamps.append(parse_ts(iso))

    def act(self, story, summary, type_, w, frm):
        self.acts.append({"story": story, "summary": summary, "type": type_, "w": w, "frm": frm})

    # ── Jira ──
    def jira_activities(self, me):
        nxt = (datetime.strptime(self.day, "%Y-%m-%d") + timedelta(days=1)).strftime("%Y-%m-%d")
        jql = f'project = {PROJECT} AND issuekey in updatedBy("{me}", "{self.day}", "{nxt}")'
        res = jira_api._call("GET", "/rest/api/2/search", params={
            "jql": jql, "maxResults": 200, "expand": "changelog",
            "fields": "summary,issuetype,parent,issuelinks,creator,created,comment"})
        regression = re.compile(CONFIG["regression_status_regex"], re.I)
        for i in res.get("issues", []):
            f = i["fields"]
            type_ = f["issuetype"]["name"]
            if type_ == "Epic":
                continue  # gắn Epic Link cho bug — không phải công việc test
            story, summary = None, ""
            if type_ in ("Story", "Task"):
                story, summary = i["key"], f["summary"]
            elif f.get("parent"):
                story, summary = f["parent"]["key"], f["parent"]["fields"]["summary"]
            else:
                linked = None
                for l in f.get("issuelinks") or []:
                    x = l.get("outwardIssue") or l.get("inwardIssue")
                    if x and x["key"].startswith(PROJECT + "-") and x["fields"]["issuetype"]["name"] in ("Story", "Task"):
                        linked = x
                        break
                rule = None if linked else self.rule_for("rules", f["summary"], i["key"])
                if linked:
                    story, summary = linked["key"], linked["fields"]["summary"]
                elif rule:
                    story, summary = rule["story"], rule.get("summary", "")
            histories = (i.get("changelog") or {}).get("histories", [])
            for h in histories:
                if h["author"].get("name") == me:
                    self.stamp(h["created"])
            if (f.get("creator") or {}).get("name") == me:
                self.stamp(f["created"])
            comments = [c for c in (f.get("comment") or {}).get("comments", []) if c["author"].get("name") == me]
            for c in comments:
                self.stamp(c["created"])
                self.stamp(c["updated"])
            if not story:
                self.unmapped.append(f'{i["key"]} {type_} {f["summary"][:70]}')
                continue
            mine = [h for h in histories if h["author"].get("name") == me and self.in_day(h["created"])]
            if type_ == "Bug" and (f.get("creator") or {}).get("name") == me and self.in_day(f["created"]):
                self.act(story, summary, "feature_testing", 2, f'{i["key"]} tạo bug')
            for h in mine:
                st = next((x for x in h["items"] if x["field"] == "status"), None)
                if st and type_ == "Bug":
                    self.act(story, summary, "verify_bug", 2, f'{i["key"]} {st["fromString"]}→{st["toString"]}')
                elif st:
                    t = "regression_testing" if regression.search(st["toString"]) else "feature_testing"
                    self.act(story, summary, t, 1, f'{i["key"]} → {st["toString"]}')
                else:
                    self.act(story, summary, "test_analysis", 0.2, f'{i["key"]} sửa {",".join(x["field"] for x in h["items"])}')
            # comment mới trong ngày + comment cũ sửa ĐÁNG KỂ (>= EDIT_MIN_CHARS ký tự so với bản gốc đã lưu)
            today, edited = [], 0
            for c in comments:
                self.new_snaps[c["id"]] = {"body": c.get("body") or "", "day": self.day}
                if self.in_day(c["created"]):
                    today.append(c)
                elif self.in_day(c["updated"]):
                    old = self.snaps.get(c["id"])
                    if old is None:
                        self.notes.append(f'{i["key"]} sửa comment {c["id"]}: chưa có bản gốc để so sánh → bỏ qua')
                    elif changed_chars(old["body"], c.get("body") or "") >= EDIT_MIN_CHARS:
                        today.append(c)
                        edited += 1
                    else:
                        self.notes.append(f'{i["key"]} sửa comment {c["id"]}: thay đổi nhỏ (< {EDIT_MIN_CHARS} ký tự) → bỏ qua')
            note = f" (gồm {edited} sửa đáng kể)" if edited else ""
            created_today = type_ == "Bug" and (f.get("creator") or {}).get("name") == me and self.in_day(f["created"])
            if type_ == "Bug":
                # bug link tới story/task → công việc verify bug (comment trên bug cũng tính)
                if today:
                    self.act(story, summary, "verify_bug", len(today), f'{i["key"]} {len(today)} comment trên bug{note}')
                if mine or today or created_today:
                    self.act(story, summary, "verify_bug", 1, f'{i["key"]} bug link {story}')
                continue
            trouble = [c for c in today if TROUBLE.search(c.get("body") or "")]
            if trouble:  # comment nêu lý do (chờ dev, nguyên nhân, lỗi môi trường...) → troubleshooting
                self.act(story, summary, "troubleshooting", len(trouble), f'{i["key"]} {len(trouble)} comment lý do{note}')
            if len(today) > len(trouble):
                self.act(story, summary, "test_analysis", len(today) - len(trouble), f'{i["key"]} {len(today) - len(trouble)} comment{note}')

    # ── Git ──
    def git_activities(self):
        cmd = ["git", "-C", str(REPO), "log", "--no-merges", f"--since={self.day} 00:00", f"--until={self.day} 23:59",
               "--format=%cI %h %s"] + [f"--author={a}" for a in CONFIG["git_authors"]]
        try:
            out = subprocess.run(cmd, capture_output=True, text=True, check=True).stdout.strip().splitlines()
        except (OSError, subprocess.CalledProcessError):
            return
        for line in out:
            at, _, rest = line.partition(" ")
            self.stamps.append(datetime.fromisoformat(at).astimezone(TZ))
            rule = self.rule_for("git", rest)
            self.act(rule["story"] if rule else AUTO["key"], rule.get("summary", "") if rule else AUTO["summary"],
                     "test_case_development", 3, f"commit {rest[:60]}")

    @staticmethod
    def rule_for(lst, text, key=None):
        for r in CONFIG.get(lst, []):
            if (r["key"] == key) if r.get("key") else re.search(r["match"], text, re.I):
                return r
        return None

    def day_budget(self):
        """Quỹ phút mỗi ngày cố định theo config (daily_minutes, mặc định 420 = 7 tiếng); khung giờ hoạt động chỉ để tham khảo."""
        budget = CONFIG.get("daily_minutes", 420)
        if self.stamps:
            t = sorted(self.stamps)
            print(f"  Khung giờ hoạt động {t[0]:%H:%M}–{t[-1]:%H:%M} → quỹ cố định {budget} phút")
        return budget


# ── Phân bổ theo trọng số ───────────────────────────────────────────────────────────────────────────
def apportion(items, n, minimum=0):
    """Chia n suất theo trọng số (phương pháp phần dư lớn nhất); minimum = suất tối thiểu mỗi mục khi đủ suất."""
    if minimum and n >= minimum * len(items):
        extra = apportion(items, n - minimum * len(items))
        return [{**x, "units": x["units"] + minimum} for x in extra]
    total = sum(x["w"] for x in items)
    base = [{"x": x, "q": n * x["w"] / total} for x in items]
    for b in base:
        b["u"] = int(b["q"])
    left = n - sum(b["u"] for b in base)
    for b in sorted(base, key=lambda b: (-(b["q"] - b["u"]), -b["x"]["w"])):
        if left > 0:
            b["u"] += 1
            left -= 1
    return [{**b["x"], "units": b["u"]} for b in base]


WORK_TYPES = ["test_analysis", "test_design", "test_case_development", "feature_testing", "regression_testing"]
FILL_ORDER = ["test_analysis", "test_design", "feature_testing", "test_case_development", "regression_testing"]


def spread_types(types, units):
    """Chia `units` suất của 1 task cho work type. Loại đặc biệt (verify_bug / troubleshooting) có bằng chứng được giữ trước
    mỗi loại 1 suất; phần còn lại: đủ 5 loại khi >= 5 suất (suất dư theo trọng số hoạt động), ít hơn → loại có hoạt động
    trước, rồi theo FILL_ORDER."""
    special = [t for t in sorted(types.values(), key=lambda t: -t["w"]) if t["type"] in SPECIAL_TYPES]
    special = special[:max(0, units - 1)] if units <= len(special) else special
    rows = [{"type": t["type"], "w": 0, "frm": t["frm"], "units": 1} for t in special]
    units -= len(special)
    active = sorted((t for t in types.values() if t["type"] not in SPECIAL_TYPES), key=lambda t: -t["w"])
    if units >= len(WORK_TYPES):
        base = {wt: {"type": wt, "w": 0, "frm": [], "units": 1} for wt in WORK_TYPES}
        for t in active:
            base[t["type"]]["frm"] = t["frm"]
        if units > len(WORK_TYPES):
            pool = [t for t in active if t["type"] in base] or [{"type": "test_case_development", "w": 1, "frm": []}]
            for p in apportion(pool, units - len(WORK_TYPES)):
                base[p["type"]]["units"] += p["units"]
        return rows + list(base.values())
    order = [t["type"] for t in active if t["type"] in WORK_TYPES]
    order += [wt for wt in FILL_ORDER if wt not in order]
    by_type = {t["type"]: t for t in active}
    return rows + [{"type": wt, "w": 0, "frm": by_type.get(wt, {"frm": []})["frm"], "units": 1} for wt in order[:units]]


def allocate(acts, budget):
    """Quỹ `budget` phút/ngày gồm meeting cố định (meetingTask) + phần còn lại chia cho task theo điểm."""
    meeting_min = CONFIG.get("daily_meeting_minutes", 30)
    task_units = max(1, (budget - meeting_min) // UNIT)
    stories = OrderedDict()
    for x in acts:
        st = stories.setdefault(x["story"], {"story": x["story"], "summary": x["summary"], "w": 0, "types": OrderedDict()})
        st["w"] += x["w"]
        st["summary"] = st["summary"] or x["summary"]
        t = st["types"].setdefault(x["type"], {"type": x["type"], "w": 0, "frm": []})
        t["w"] += x["w"]
        t["frm"].append(x["frm"])
    lst = [st for st in stories.values() if st["w"] >= 1]  # chỉ sửa field → không tính
    total = sum(st["w"] for st in lst)
    share = lambda st: (task_units * UNIT) * st["w"] / total
    print(f"  Quỹ {budget} phút = meeting {meeting_min} + task {task_units * UNIT}; tổng {total:.1f} điểm (1 điểm ≈ {task_units * UNIT / total:.1f} phút)")
    for st in sorted(lst, key=lambda s: -s["w"]):
        print(f'    {st["story"]:<17} {st["w"]:5.1f} điểm ≈ {round(share(st)):3d} phút')
    # phần < 30 phút: chủ yếu viết automation → task automation; còn lại → task release
    main_type = lambda st: max(st["types"].values(), key=lambda t: t["w"])["type"]
    big = [st for st in lst if share(st) >= UNIT and st["story"] != AUTO["key"]]
    small = [st for st in lst if share(st) < UNIT and st["story"] != AUTO["key"]]
    auto_st = next((st for st in lst if st["story"] == AUTO["key"]), None)
    groups = [
        (AUTO, ([auto_st] if auto_st else []) + [st for st in small if main_type(st) == "test_case_development"]),
        (RELEASE, [st for st in small if main_type(st) != "test_case_development"]),
    ]
    tasks = [{**st, "group": None} for st in big]
    for target, members in groups:
        if not members:
            continue
        types = OrderedDict()
        for st in members:
            for t in st["types"].values():
                g = types.setdefault(t["type"], {"type": t["type"], "w": 0, "frm": []})
                g["w"] += t["w"]
                g["frm"].extend(t["frm"])
        others = [st["story"] for st in members if st["story"] != target["key"]]
        tasks.append({"story": target["key"], "summary": target["summary"], "types": types,
                      "w": sum(st["w"] for st in members), "group": others or None})
    if task_units < len(tasks):
        dropped = sorted(tasks, key=lambda t: -t["w"])[task_units:]
        print(f'  ⚠️  quỹ chỉ đủ {task_units} suất cho {len(tasks)} task — bỏ: {", ".join(t["story"] for t in dropped)}')
        tasks = sorted(tasks, key=lambda t: -t["w"])[:task_units]
    out = []
    for t in apportion(tasks, task_units, minimum=1):
        for p in spread_types(t["types"], t["units"]):
            out.append({"story": t["story"], "summary": t["summary"], "type": p["type"],
                        "min": p["units"] * UNIT, "frm": p["frm"], "group": t["group"]})
    if meeting_min:
        out.append({"story": MEETING["key"], "summary": MEETING["summary"], "type": "meeting", "min": meeting_min,
                    "frm": ["họp daily cố định"], "group": None})
    return out


def daily_lines(acts, plan):
    """Khối daily: story log riêng → Đang test / Go live; automation / release theo task gom."""
    sums = {x["story"]: x["summary"] for x in acts if x["summary"]}
    g = {"test": "🧪 Đang test", "live": "🚀 Go live / regression", "auto": "🤖 Automation", "release": "📦 Release"}
    groups = {v: [] for v in g.values()}
    for k in OrderedDict.fromkeys(b["story"] for b in plan):
        logs = [b for b in plan if b["story"] == k]
        if k == AUTO["key"]:
            groups[g["auto"]].extend(logs[0]["group"] or [AUTO["key"]])
        elif k == RELEASE["key"]:
            groups[g["release"]].extend(logs[0]["group"] or [])
        elif k == MEETING["key"]:
            continue
        else:
            groups[g["live"] if any(b["type"] == "regression_testing" for b in logs) else g["test"]].append(k)
    out = []
    for name, keys in groups.items():
        if keys:
            out.append(name)
            for k in keys:
                d = (AUTO["summary"] if k == AUTO["key"] else sums.get(k, "")).strip()
                out.append(f'• {k} — {d[:99] + "…" if len(d) > 100 else d}')
    return out


def sync_estimate(az, task_id, me_id):
    """estimate[loại] >= tổng phút mình đã log loại đó trên task (mọi ngày); không giảm estimate cũ."""
    logs, cur = [], None
    while True:
        d = az.call("search_worklogs", {"resourceType": "task", "resourceId": task_id, "userId": me_id, "limit": 100,
                                        **({"cursor": cur} if cur else {})})
        logs.extend(d.get("data", d) if isinstance(d, dict) else d)
        cur = d.get("nextCursor") if isinstance(d, dict) else None
        if not cur:
            break
    spent = {}
    for w in logs:
        t = ESTIMATE_OF.get(w["workType"], w["workType"])
        spent[t] = spent.get(t, 0) + (w.get("effort") or 0)
    current = ((az.call("list_task_fields", {"taskId": task_id, "keys": ["estimate"]}) or {}).get("estimate") or {}).get("value") or {}
    nxt = dict(current)
    changed = False
    for t, m in spent.items():
        if ((current.get(t) or {}).get("effort") or 0) < m:
            nxt[t] = {"effort": m}
            changed = True
    if changed:
        az.call("upsert_task_field", {"taskId": task_id, "fieldKey": "estimate", "value": nxt})
        print("    estimate: " + ", ".join(f'{t} {v["effort"]}' for t, v in nxt.items()))


def run_day(day, budget_arg, do_run):
    me = jira_api._call("GET", "/rest/api/2/myself")["name"]
    col = Collector(day)
    col.jira_activities(me)
    col.git_activities()
    for n in col.notes:
        print(f"  ℹ️  {n}")
    print(f"Ngày {day} ({me}): {len(col.acts)} hoạt động" + (f", {len(col.unmapped)} issue chưa map" if col.unmapped else ""))
    for u in col.unmapped:
        print(f"  ? chưa map: {u}  → thêm rule vào testaz_worklog.config.json")
    if not col.acts:
        return 0
    budget = budget_arg or col.day_budget()
    plan = allocate(col.acts, budget)
    for k in OrderedDict.fromkeys(b["story"] for b in plan if b["group"]):
        print(f'  {k} gom: {", ".join(next(b for b in plan if b["story"] == k)["group"])}')
    print("\n".join(["--- daily ---", *daily_lines(col.acts, plan), "--- /daily ---"]))
    node_id = CONFIG["node_id"]
    if do_run and not node_id:
        raise WorklogError("Chưa điền node_id (node TestAZ workstream User Operation) trong testaz_worklog.config.json")

    by_story = OrderedDict()
    for b in plan:
        by_story.setdefault(b["story"], {"summary": b["summary"], "logs": []})["logs"].append(b)
    az = TestAZ()
    az.start()
    me_id = (lambda u: u.get("id") or u.get("_id"))(az.call("get_current_user", {}))
    tasks, cur = [], None
    while node_id:
        d = az.call("search_tasks", {"nodeId": node_id, "assigneeId": me_id, "limit": 100, **({"cursor": cur} if cur else {})})
        tasks.extend(d.get("data", []))
        cur = d.get("nextCursor")
        if not cur:
            break
    logged_at = datetime.fromisoformat(f"{day}T17:00:00+07:00").astimezone(timezone.utc).isoformat().replace("+00:00", "Z")
    day_range = {"fromDate": datetime.fromisoformat(f"{day}T00:00:00+07:00").astimezone(timezone.utc).isoformat().replace("+00:00", "Z"),
                 "toDate": datetime.fromisoformat(f"{day}T23:59:59+07:00").astimezone(timezone.utc).isoformat().replace("+00:00", "Z")}
    total, report, tag = 0, [], "" if do_run else "[dry-run] "
    for key, s in by_story.items():
        special = {RELEASE["key"]: RELEASE, MEETING["key"]: MEETING}.get(key, AUTO)
        prefix = key if key.startswith(PROJECT + "-") else special["title"].split("\n")[0]
        mapped = CONFIG.get("task_map", {}).get(key)  # story đã có task đặt tên tự do → khai báo taskNumber trong config
        task = next((t for t in tasks if t.get("taskNumber") == mapped), None) if mapped else next(
            (t for t in tasks if re.sub(r"\s+", " ", t.get("title") or "").startswith((prefix + " ", prefix + "-"))
             or (t.get("title") or "").startswith(prefix + "\n")), None)
        if mapped and not task:
            raise WorklogError(f"task_map: {key} → TASK-{mapped} không có trong node {node_id} (đã xoá/chuyển node?)")
        created = False
        if not task:
            summary = s["summary"]
            if not summary and key.startswith(PROJECT + "-"):
                summary = jira_api._call("GET", f"/rest/api/2/issue/{key}", params={"fields": "summary"})["fields"]["summary"]
            title = (f"{key}\n{summary}" if key.startswith(PROJECT + "-") else special["title"])[:128]
            print(f'  {tag}tạo task TestAZ: {title.replace(chr(10), " | ")}')
            if do_run:
                task = az.call("create_task", {"nodeId": node_id, "type": "task", "status": "in_progress", "title": title, "assigneeId": me_id})
            created = True
        had = {}
        if task and task.get("id"):
            exist = az.call("search_worklogs", {"resourceType": "task", "resourceId": task["id"], "userId": me_id, **day_range})
            for w in (exist.get("data", exist) if isinstance(exist, dict) else exist):
                had[w["workType"]] = had.get(w["workType"], 0) + (w.get("effort") or 0)
        done = []
        for b in s["logs"]:
            mins = max(0, b["min"] - had.get(b["type"], 0)) // UNIT * UNIT
            if not mins:
                print(f'  {key} {b["type"]}: đã log đủ {had.get(b["type"])} phút (bỏ qua)')
                continue
            work_type = b["type"]

            def log(wt):
                return az.call("create_worklog", {"resourceType": "task", "resourceId": task["id"], "nodeId": node_id, "effort": mins,
                                                  "loggedAt": logged_at, "workType": wt, "workNature": "unplanned" if wt == "troubleshooting" else "planned",
                                                  **({"metadata": {"stories": b["group"]}} if b["group"] else {})})
            if do_run:
                try:
                    log(work_type)
                except WorklogError as e:
                    work_type = "feature_testing"
                    print(f'    ⚠️  {b["type"]} bị từ chối ({str(e)[:80]}) → ghi feature_testing')
                    log(work_type)
            total += mins
            done.append(f"{work_type} {mins}")
            extra = f' (thêm, đã có {had[b["type"]]})' if had.get(b["type"]) else ""
            print(f'  {tag}{key} (TASK-{(task or {}).get("taskNumber", "mới")}) {work_type}: {mins} phút{extra} — {"; ".join(b["frm"][:4])}'
                  + (f' … (+{len(b["frm"]) - 4})' if len(b["frm"]) > 4 else ""))
        if done:
            report.append(f'• TASK-{(task or {}).get("taskNumber", "mới")}{" (tạo mới)" if created else ""} {key}: {", ".join(done)}'
                          + (f' — gom {", ".join(s["logs"][0]["group"])}' if s["logs"][0]["group"] else ""))
        if do_run and task and task.get("id"):
            sync_estimate(az, task["id"], me_id)
    if do_run:
        save_snaps({**col.snaps, **col.new_snaps})
    print(f'Tổng: {total} phút ngày {day}' + ("" if do_run else " — DRY-RUN, thêm --run để ghi thật"))
    print("\n".join(report))
    return total


def _day_bounds(iso, end):
    """Ngày (giờ VN) của mốc Jira → ISO UTC như TestAZ lưu: đầu ngày cho startDate, cuối ngày cho dueDate."""
    d = parse_ts(iso).astimezone(TZ).strftime("%Y-%m-%d")
    t = datetime.fromisoformat(f"{d}T23:59:59.999+07:00" if end else f"{d}T00:00:00+07:00")
    return t.astimezone(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def sync_done(do_run):
    """Task TestAZ gắn story Jira: Planned Dates = ngày story vào In Test → ngày Done; story Done/Closed → task done."""
    node_id = CONFIG["node_id"]
    if not node_id:
        return
    az = TestAZ()
    az.start()
    me_id = (lambda u: u.get("id") or u.get("_id"))(az.call("get_current_user", {}))
    tasks, cur = [], None
    while True:
        d = az.call("search_tasks", {"nodeId": node_id, "assigneeId": me_id, "limit": 100, **({"cursor": cur} if cur else {})})
        tasks.extend(d.get("data", []))
        cur = d.get("nextCursor")
        if not cur:
            break
    by_num = {v: k for k, v in CONFIG.get("task_map", {}).items()}
    done_names = {n.lower() for n in CONFIG.get("done_statuses", ["Done", "Closed"])}
    intest = re.compile(CONFIG.get("in_test_regex", r"^in test$"), re.I)
    tag = "" if do_run else "[dry-run] "
    for t in tasks:
        m = re.match(rf"\s*({PROJECT}-\d+)", t.get("title") or "")
        key = m.group(1) if m else by_num.get(t.get("taskNumber"))
        if not key:
            continue
        issue = jira_api._call("GET", f"/rest/api/2/issue/{key}", params={"fields": "status", "expand": "changelog"})
        st = issue["fields"]["status"]
        is_done = st["statusCategory"]["key"] == "done" or st["name"].lower() in done_names
        start = end = None
        histories = sorted(issue.get("changelog", {}).get("histories", []), key=lambda h: h["created"])
        for h in histories:
            for it in h["items"]:
                if it["field"] != "status":
                    continue
                if start is None and intest.match(it.get("toString") or ""):
                    start = h["created"]
                if (it.get("toString") or "").lower() in done_names:
                    end = h["created"]
        upd = {}
        if start and (t.get("startDate") or "") != _day_bounds(start, False):
            upd["startDate"] = _day_bounds(start, False)
        if is_done and end and (t.get("dueDate") or "") != _day_bounds(end, True):
            upd["dueDate"] = _day_bounds(end, True)
        if is_done and t.get("status") != "done":
            upd["status"] = "done"
        if not upd:
            continue
        print(f'  {tag}{key} ({st["name"]}) → TASK-{t["taskNumber"]}: ' + ", ".join(f"{k} {v if k == 'status' else parse_ts(v).astimezone(TZ).strftime('%d/%m/%Y')}" for k, v in upd.items()))
        if do_run:
            az.call("update_task", {"taskId": t["id"], **upd})


def main():
    ap = argparse.ArgumentParser(description="Log work TestAZ từ hoạt động Jira PCPOP + git")
    ap.add_argument("--date", help="YYYY-MM-DD (mặc định hôm nay)")
    ap.add_argument("--max", type=int, help="quỹ phút đặt tay (mặc định daily_minutes trong config = 420)")
    ap.add_argument("--catchup", action="store_true", help="bù ngày làm việc trước (thứ 2 bù thứ 6→CN)")
    ap.add_argument("--run", action="store_true", help="ghi thật lên TestAZ (mặc định dry-run)")
    a = ap.parse_args()
    today = datetime.now(TZ)
    if a.catchup:
        days = [(today - timedelta(days=i)).strftime("%Y-%m-%d") for i in range(3 if today.isoweekday() == 1 else 1, 0, -1)]
    else:
        days = [a.date or today.strftime("%Y-%m-%d")]
    try:
        for d in days:
            run_day(d, a.max, a.run)
        sync_done(a.run)
    except (WorklogError, jira_api.JiraError) as e:
        print(f"❌ {e}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
