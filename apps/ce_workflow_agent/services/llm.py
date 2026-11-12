"""Bọc Claude Code headless (`claude -p`) — sinh câu trả lời Q&A domain CE.

Dùng subprocess gọi CLI `claude -p` thay vì Anthropic API trực tiếp, để không cần
ANTHROPIC_API_KEY riêng — tận dụng auth có sẵn của Claude Code trên máy đang chạy
app này. Đánh đổi: mỗi câu hỏi mất ~10-20s (CLI khởi động lại mỗi lần), tính vào
quota Claude cá nhân, và chỉ chạy được trên máy có Claude Code đăng nhập.
"""

import json
import os
import re
import subprocess
import tempfile
import threading

SOURCES_MARKER = "===NGUỒN_ĐÃ_DÙNG==="

SYSTEM_PROMPT = (
    "Bạn là trợ lý tra cứu kiến thức domain Customer Experience (CE) của Zalopay, "
    "dùng cho team QC/CS nội bộ. Bạn CHỈ được trả lời dựa đúng trên nội dung tài liệu "
    "đã dán trong tin nhắn này (có thể gồm KB local và/hoặc trang Confluence) — bạn "
    "KHÔNG có khả năng truy cập internet, MCP, hay bất kỳ công cụ nào khác ngoài văn "
    "bản đã cho. Nếu tài liệu không đủ thông tin để trả lời, chỉ cần nói rõ là không "
    "tìm thấy trong tài liệu đã cung cấp — KHÔNG được nói rằng bạn 'đã thử truy cập' "
    "hay 'cần quyền truy cập' Confluence/Jira/công cụ nào khác, vì bạn không hề thực "
    "hiện thao tác đó. Đừng tự suy luận hay bịa thông tin. "
    "KHÔNG thêm bất kỳ dòng trích dẫn nguồn/link nào trong câu trả lời (không dùng "
    "'> Nguồn: ...', không dùng '(nguồn: ...)', không chèn link Confluence) — giao "
    "diện web đã tự hiển thị danh sách nguồn riêng bên dưới câu trả lời rồi. "
    "Trả lời bằng tiếng Việt, ngắn gọn, rõ ràng, chỉ tập trung vào nội dung trả lời.\n\n"
    f"Sau khi viết XONG câu trả lời, xuống dòng, viết đúng dòng '{SOURCES_MARKER}', rồi liệt kê "
    "mỗi dòng 1 label — COPY NGUYÊN VĂN label xuất hiện sau dấu ### trong phần 'Tài liệu liên "
    "quan' — của CHÍNH XÁC những tài liệu bạn thực sự dùng nội dung để trả lời. Tài liệu nào "
    "được cung cấp nhưng KHÔNG liên quan/KHÔNG dùng tới thì BỎ QUA, đừng liệt kê. Nếu không dùng "
    "tài liệu nào, viết đúng 1 dòng 'Không có'."
)

DISALLOWED_TOOLS = (
    "Bash,Read,Write,Edit,WebFetch,WebSearch,Agent,Grep,Glob,NotebookEdit,"
    "mcp__atlassian__confluence_search,mcp__atlassian__confluence_get_page,"
    "mcp__atlassian__jira_search,mcp__atlassian__jira_get_issue"
)
TIMEOUT_SECONDS = 60
CHECKLIST_TIMEOUT_SECONDS = 150  # checklist dài/phức tạp hơn câu trả lời KB thông thường
TEST_PLAN_TIMEOUT_SECONDS = int(os.getenv("TEST_PLAN_CLAUDE_TIMEOUT_SECONDS", "240"))
# Verify 2026-10-13: prompt ~14k ký tự (9 evidence) mất 100–150s (haiku 150s, sonnet 99s) — 90s cũ luôn timeout.
PREMORTEM_TIMEOUT_SECONDS = int(os.getenv("QTM_CLAUDE_TIMEOUT_SECONDS", "240"))
PREMORTEM_RETRY_TIMEOUT_SECONDS = int(os.getenv("QTM_CLAUDE_RETRY_TIMEOUT_SECONDS", "150"))
PREMORTEM_MODEL = os.getenv("QTM_CLAUDE_MODEL", "haiku")
PREMORTEM_EFFORT = os.getenv("QTM_CLAUDE_EFFORT", "low")
PREMORTEM_CURRENT_CHANGE_CHARS = 6000
PREMORTEM_RETRY_EVIDENCE_COUNT = 2
PREMORTEM_RETRY_BODY_CHARS = 800

TEST_DESIGN_SYSTEM_PROMPT = (
    "Bạn là Senior QA / Test Designer của team Customer Experience (CE) tại Zalopay. "
    "Nhiệm vụ: đọc 1 Jira ticket (summary + description, có thể ở dạng Jira wiki markup) và "
    "tài liệu domain liên quan (nếu có, dán kèm trong tin nhắn) để sinh checklist test. Bạn CHỈ "
    "được dựa trên nội dung đã cho trong tin nhắn này — không có khả năng truy cập internet, "
    "Jira, Confluence, MCP hay bất kỳ công cụ nào khác. Nếu ticket mô tả sơ sài, được phép suy "
    "luận hợp lý theo loại thay đổi (thêm tính năng / sửa lỗi / đổi giới hạn...) nhưng phải ghi "
    "rõ đây là case mang tính giả định.\n\n"
    "Trình bày ĐÚNG theo cấu trúc sau — dùng **bold** cho 2 nhãn (KHÔNG dùng heading '#'/'##', "
    "KHÔNG dùng dấu '---' phân cách), để đúng 1 dòng trống trước nhãn '**2/ Regression test**':\n\n"
    "**1/ Feature test**\n- ...\n\n**2/ Regression test**\n- ...\n\n"
    "Trong đó:\n"
    "- Feature test = case cho tính năng/thay đổi MỚI mà ticket này tạo ra (theo AC, giới hạn "
    "mới, hành vi mới).\n"
    "- Regression test = case cho luồng CŨ cần đảm bảo vẫn hoạt động đúng, kể cả luồng liên "
    "quan bị ảnh hưởng gián tiếp.\n\n"
    "Hướng viết case:\n"
    "- Nếu ticket liên quan 1 tính năng cụ thể trên CS Tool (màn hình, filter, nút, form, luồng "
    "thao tác của CS/OP): ưu tiên viết theo hướng E2E — mỗi case là 1 luồng ngắn từ thao tác "
    "trên màn hình đến kết quả nhìn thấy được (vd: 'Chọn Nguồn = Call, bấm Tìm kiếm → danh sách "
    "chỉ còn ticket nguồn Call').\n"
    "- Nếu ticket không có tính năng cụ thể trên CS Tool (BE/API/config/job...): viết case bình "
    "thường theo AC.\n\n"
    "Văn phong: mỗi case là 1 bullet, 1 câu ngắn, dễ hiểu, test được ngay — không viết chung "
    "chung, không giải thích dài dòng, không lặp ý (gộp các case trùng nhau). Trả lời bằng "
    "tiếng Việt.\n\n"
    f"Sau khi viết XONG checklist, xuống dòng, viết đúng dòng '{SOURCES_MARKER}', rồi liệt kê "
    "mỗi dòng 1 label — COPY NGUYÊN VĂN label xuất hiện sau dấu ### trong phần 'Tài liệu liên "
    "quan' — của CHÍNH XÁC những tài liệu bạn thực sự dùng để sinh checklist. Nếu không dùng "
    "tài liệu nào, viết đúng 1 dòng 'Không có'."
)

TEST_PLAN_SYSTEM_PROMPT = (
    "Bạn là Senior QA Lead của team Customer Experience (CE) tại Zalopay. "
    "Hãy tạo nội dung Test Plan CHỈ từ Jira tickets và Confluence pages được cung cấp. "
    "Không truy cập công cụ và không bịa scope, tiến độ, kết quả test, người phụ trách hay ngày tháng. "
    "Trả về DUY NHẤT một JSON object hợp lệ, không markdown và không code fence.\n\n"
    "Schema: {"
    '"project_overview":{"summary":["3-5 bullet ngắn"],"references":[{"label":"...","url":"URL đã cung cấp"}]},'
    '"features":[{"no":1,"feature":"...","sub_l1":"...","sub_l2":"","status":"TODO",'
    '"quality_summary":"","description":"1 câu 15-25 từ","docs":"Jira URL đã cung cấp"}],'
    '"regression_candidates":[{"no":1,"impacted_feature":"...","description":"..."}],'
    '"non_functional_tests":"...","other_scopes":"...",'
    '"not_to_be_tested":[{"feature":"...","reason":"..."}],"test_approach":"...",'
    '"test_design":[{"feature":"khớp feature trong features",'
    '"requirement_overview":["..."],"requirement_analysis":["..."],'
    '"happy_case":[{"test_case":"high-level, một ý kiểm tra","status":"TODO","note":""}],'
    '"unhappy_case":[{"test_case":"high-level, một ý kiểm tra","status":"TODO","note":""}]}],'
    '"entry_criteria":["..."],"exit_criteria":["..."],'
    '"risks":[{"risk":"...","mitigation":"...","contingency":"..."}],'
    '"assumptions":[{"assumption":"...","impact":"..."}],'
    '"dependencies":[{"dependency":"...","description":"...","tool":"..."}]'
    "}.\n\n"
    "Quy tắc: mỗi Jira ticket phải có ít nhất một dòng features; ưu tiên Requirement và Acceptance Criteria. "
    "Test Design nhóm theo feature lớn, gồm Happy/Unhappy và dùng tư duy EP, BVA, Decision Table, State "
    "Transition, Error Guessing nhưng không ghi tên kỹ thuật. Chỉ dùng link Jira/Confluence có trong input. "
    "Không tạo quality_evaluation; mọi status luôn là TODO. Nếu thông tin chưa rõ, ghi vào assumptions hoặc risks. "
    "Nội dung bằng tiếng Việt."
)

QUALITY_TIME_MACHINE_SYSTEM_PROMPT = (
    "Bạn là Senior QE thực hiện release pre-mortem. Chỉ dùng current Jira change và evidence "
    "được cung cấp trong prompt; không truy cập công cụ, không bịa lịch sử, citation hay test "
    "result. Historical evidence không chứng minh change hiện tại có bug: phải tách observed "
    "evidence, connection và failure hypothesis. Chỉ tạo risk khi có ít nhất một evidence ID "
    "hợp lệ. Trả về DUY NHẤT một JSON object, không markdown/fence.\n\n"
    "Schema bắt buộc:\n"
    "{"
    "\"summary\":\"...\","
    "\"change_fingerprint\":[\"...\"],"
    "\"risks\":[{"
    "\"id\":\"R1\",\"hypothesis\":\"...\",\"likelihood\":1,\"impact\":1,"
    "\"detectability\":1,\"confidence\":\"low|medium|high\","
    "\"coverage\":\"covered|partial|missing|unknown\",\"evidence_ids\":[\"E1\"],"
    "\"observed_evidence\":\"...\",\"change_connection\":\"...\","
    "\"mitigation\":\"...\",\"business_impact\":\"...\",\"open_questions\":[\"...\"]"
    "}],"
    "\"tests\":[{"
    "\"id\":\"T1\",\"risk_ids\":[\"R1\"],\"priority\":\"P0|P1|P2|P3\","
    "\"title\":\"...\",\"preconditions\":[\"...\"],\"steps\":[\"...\"],"
    "\"expected\":[\"...\"],\"side_effects\":[\"...\"],\"mutation_caught\":\"...\""
    "}],"
    "\"evidence\":[{"
    "\"id\":\"E1\",\"classification\":\"direct|analogous|contextual\",\"claim\":\"...\""
    "}],"
    "\"open_questions\":[\"...\"]"
    "}.\n\n"
    "Scoring: likelihood 1-5 theo mức lặp lại/cùng mechanism; impact 1-5; detectability 1-5 "
    "(5 là khó phát hiện). Đề xuất ít test nhưng risk-targeted; mỗi test phải nói rõ mutation "
    "nó bắt được. Viết nội dung bằng tiếng Việt."
)


class LLMError(Exception):
    pass


class LLMTimeoutError(LLMError):
    pass


def _context_blocks_to_text(context_blocks):
    if not context_blocks:
        return "(Không tìm thấy tài liệu nào liên quan.)"
    parts = []
    for b in context_blocks:
        header = f"### {b['label']}"
        if b.get("url"):
            header += f" ({b['url']})"
        parts.append(f"{header}\n{b['body']}")
    return "\n\n".join(parts)


def _run_claude(
    prompt,
    system_prompt,
    timeout=TIMEOUT_SECONDS,
    model=None,
    effort=None,
):
    command = [
        "claude", "-p", prompt,
        "--append-system-prompt", system_prompt,
        "--disallowed-tools", DISALLOWED_TOOLS,
        "--output-format", "text",
    ]
    if model:
        command.extend(["--model", model])
    if effort:
        command.extend(["--effort", effort])
    try:
        result = subprocess.run(
            command,
            capture_output=True,
            text=True,
            timeout=timeout,
        )
    except FileNotFoundError:
        raise LLMError("Không tìm thấy lệnh `claude` trên máy này — cần cài Claude Code CLI.") from None
    except subprocess.TimeoutExpired:
        raise LLMTimeoutError(f"Claude Code không phản hồi sau {timeout}s.") from None

    if result.returncode != 0:
        # CLI có thể in lỗi (vd hết hạn mức phiên/quota) ra stdout chứ không phải stderr; chỉ đọc
        # stderr từng làm thông báo rỗng "claude -p lỗi: " không biết nguyên nhân.
        detail = result.stderr.strip() or result.stdout.strip() or f"mã thoát {result.returncode}, không có output"
        raise LLMError(f"claude -p lỗi: {detail[:500]}")

    return result.stdout.strip()


def _iter_stream_json(lines):
    """Đọc output `--output-format stream-json --include-partial-messages` của `claude -p`
    (mỗi dòng 1 JSON). Trả về ("text", đoạn chữ) cho mỗi text_delta và ("result", event) cho
    event kết thúc. Dòng không phải JSON hoặc loại event khác (system, assistant,
    rate_limit_event...) bị bỏ qua. Verify thật 2026-10-04: chữ nằm ở
    event.type == "content_block_delta" với delta.type == "text_delta"."""
    for line in lines:
        line = line.strip()
        if not line:
            continue
        try:
            event = json.loads(line)
        except ValueError:
            continue
        if event.get("type") == "stream_event":
            inner = event.get("event") or {}
            delta = inner.get("delta") or {}
            if inner.get("type") == "content_block_delta" and delta.get("type") == "text_delta":
                if delta.get("text"):
                    yield "text", delta["text"]
        elif event.get("type") == "result":
            yield "result", event


def _stream_claude(prompt, system_prompt, timeout=TIMEOUT_SECONDS):
    """Như _run_claude() nhưng trả từng đoạn chữ ngay khi model sinh ra (generator), để trang
    CE Knowledge hiện câu trả lời dần thay vì chờ ~20s mới thấy chữ đầu tiên. Quá `timeout`
    giây thì kill tiến trình và ném LLMTimeoutError; đóng generator giữa chừng (người dùng
    huỷ) cũng kill tiến trình."""
    command = [
        "claude", "-p", prompt,
        "--append-system-prompt", system_prompt,
        "--disallowed-tools", DISALLOWED_TOOLS,
        "--output-format", "stream-json", "--verbose", "--include-partial-messages",
    ]
    stderr_file = tempfile.TemporaryFile(mode="w+")
    try:
        proc = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=stderr_file, text=True, bufsize=1)
    except FileNotFoundError:
        stderr_file.close()
        raise LLMError("Không tìm thấy lệnh `claude` trên máy này — cần cài Claude Code CLI.") from None

    timed_out = threading.Event()

    def _kill_on_timeout():
        timed_out.set()
        proc.kill()

    timer = threading.Timer(timeout, _kill_on_timeout)
    timer.start()
    got_text = False
    result = None
    try:
        for kind, value in _iter_stream_json(proc.stdout):
            if kind == "text":
                got_text = True
                yield value
            else:
                result = value
        proc.wait()
    finally:
        timer.cancel()
        if proc.poll() is None:
            proc.kill()
            proc.wait()

    try:
        if timed_out.is_set():
            raise LLMTimeoutError(f"Claude Code không phản hồi sau {timeout}s.")
        if result is None or result.get("is_error") or proc.returncode != 0:
            stderr_file.seek(0)
            detail = (result or {}).get("result") or stderr_file.read().strip()
            raise LLMError(f"claude -p lỗi: {str(detail)[:500]}")
        if not got_text and result.get("result"):
            # Phòng khi CLI không phát partial message: vẫn trả nguyên câu trả lời cuối cùng.
            yield result["result"]
    finally:
        stderr_file.close()


def answer_question(question, context_blocks):
    """context_blocks: list các dict {"label": str, "body": str, "url": str|None}."""
    raw = _run_claude(_question_prompt(question, context_blocks), SYSTEM_PROMPT)
    return _parse_answer(raw)


def answer_question_stream(question, context_blocks):
    """Bản streaming của answer_question(): yield từng đoạn chữ thô (gồm cả dòng
    SOURCES_MARKER ở cuối). Ghép lại rồi đưa qua parse_answer() để tách câu trả lời/nguồn."""
    return _stream_claude(_question_prompt(question, context_blocks), SYSTEM_PROMPT)


def _question_prompt(question, context_blocks):
    context = _context_blocks_to_text(context_blocks)
    return f"Tài liệu liên quan:\n\n{context}\n\n---\n\nCâu hỏi: {question}"


def parse_answer(raw):
    return _parse_answer(raw.strip())


_LIST_ITEM_RE = re.compile(r"^ {0,3}(?:[-*+]|\d+[.)]) +\S")


def normalize_markdown_lists(text):
    """Chèn dòng trống trước dòng đầu tiên của 1 danh sách nếu ngay trên nó là đoạn văn.
    Python-Markdown (khác GFM) chỉ nhận list khi có dòng trống phía trước; LLM hay viết
    "Về xác thực:\\n- a\\n- b" liền nhau nên list bị hiển thị thành chữ thường. Bỏ qua nội dung
    trong khối ``` và dòng thụt lề (phần tiếp của 1 mục list)."""
    out = []
    in_fence = False
    for line in text.split("\n"):
        if line.lstrip().startswith("```"):
            in_fence = not in_fence
        elif not in_fence and out and _LIST_ITEM_RE.match(line):
            prev = out[-1]
            if prev.strip() and not _LIST_ITEM_RE.match(prev) and not prev[:1].isspace():
                out.append("")
        out.append(line)
    return "\n".join(out)


def generate_test_checklist(ticket, context_blocks, risk_context=""):
    """ticket: dict {"key","summary","description","issue_type"}."""
    context = _context_blocks_to_text(context_blocks)
    prompt = (
        f"Tài liệu liên quan:\n\n{context}\n\n---\n\n"
        f"Jira ticket: {ticket.get('key', '')} — loại: {ticket.get('issue_type', '')}\n"
        f"Summary: {ticket.get('summary', '')}\n\n"
        f"Description:\n{ticket.get('description') or '(không có mô tả)'}\n\n"
        + (
            "Quality Time Machine risk context:\n\n"
            f"{risk_context}\n\n"
            "Yêu cầu risk-aware:\n"
            "- Mỗi risk P0/P1 phải có ít nhất một regression test cụ thể.\n"
            "- Đặt risk ID ở đầu bullet liên quan, ví dụ [R1].\n"
            "- Kết hợp acceptance criteria từ Jira với domain rule từ Confluence; "
            "không tự bịa expected behavior còn đang là open question.\n\n"
            if risk_context else ""
        )
        + "Hãy sinh checklist test cho ticket này."
    )
    raw = _run_claude(prompt, TEST_DESIGN_SYSTEM_PROMPT, timeout=CHECKLIST_TIMEOUT_SECONDS)
    return _parse_answer(raw)


def generate_test_plan_content(epic_key, epic_title, issues, pages):
    issue_blocks = []
    for issue in issues:
        if issue.get("parsed"):
            body = (
                f"Context:\n{issue.get('context') or '(không có)'}\n\n"
                f"Requirement:\n{issue.get('requirement') or '(không có)'}\n\n"
                f"Acceptance Criteria:\n{issue.get('acceptance_criteria') or '(không có)'}"
            )
        else:
            body = issue.get("description") or "(không có description)"
        issue_blocks.append(
            f"### Jira {issue.get('key')}\n"
            f"URL: {issue.get('url')}\n"
            f"Type: {issue.get('issue_type')}\n"
            f"Summary: {issue.get('summary')}\n"
            f"Content:\n{body[:9000]}"
        )
    page_blocks = [
        f"### Confluence {page.get('title')}\nURL: {page.get('url')}\nSpace: {page.get('space')}\nContent:\n{(page.get('text') or '')[:14000]}"
        for page in pages
    ]
    prompt = (
        f"Epic: {epic_key} — {epic_title}\n\n"
        "Jira tickets thuộc scope:\n\n" + "\n\n".join(issue_blocks) +
        "\n\nConfluence documents do QE cung cấp:\n\n" + "\n\n".join(page_blocks) +
        "\n\nHãy tạo JSON Test Plan theo schema."
    )
    return _run_claude(
        prompt,
        TEST_PLAN_SYSTEM_PROMPT,
        timeout=TEST_PLAN_TIMEOUT_SECONDS,
    )


def _premortem_prompt(ticket, evidence_catalog, source_gaps, compact=False, change_context="", strict_json=False):
    evidence_text = []
    for item in evidence_catalog:
        body = item.get("body") or "(không có nội dung chi tiết)"
        if compact:
            body = body[:PREMORTEM_RETRY_BODY_CHARS]
        evidence_text.append(
            f"### {item['id']} | {item['kind']} | {item['title']}\n"
            f"Source: {item['source']}\n"
            f"Date: {item.get('date') or 'unknown'}\n"
            f"Content:\n{body}"
        )
    description = (ticket.get("description") or "")[:PREMORTEM_CURRENT_CHANGE_CHARS]
    change_context = (change_context or "")[:PREMORTEM_CURRENT_CHANGE_CHARS]
    compact_instruction = (
        "\nChế độ retry tối giản: tối đa 2 risks và 3 tests; câu ngắn, JSON compact."
        if compact else ""
    )
    if strict_json:
        compact_instruction += (
            "\nLần trả lời trước có JSON sai cú pháp. Trả ĐÚNG 1 JSON object hợp lệ: escape mọi dấu \" "
            "và xuống dòng bên trong chuỗi, không dấu phẩy thừa/thiếu, không giải thích hay markdown."
        )
    return (
        f"Current Jira change:\n"
        f"Key: {ticket.get('key', '')}\n"
        f"Type: {ticket.get('issue_type', '')}\n"
        f"Summary: {ticket.get('summary', '')}\n"
        f"Description:\n{description or '(không có mô tả)'}\n\n"
        f"Merge request / diff context from GitLab or supplied by QE:\n"
        f"{change_context or '(không được cung cấp)'}\n\n"
        f"Historical evidence catalog:\n\n"
        f"{chr(10).join(evidence_text) if evidence_text else '(không tìm thấy evidence)'}\n\n"
        f"Known source gaps:\n- " + "\n- ".join(source_gaps or ["Không có"]) + "\n\n"
        f"Hãy tạo release pre-mortem JSON theo schema.{compact_instruction}"
    )


def _timeout_fallback_report(total_timeout):
    return """{
      "timed_out": true,
      "summary": "Claude Code chưa hoàn tất phân tích trong thời gian cho phép.",
      "change_fingerprint": [],
      "risks": [],
      "tests": [],
      "evidence": [],
      "open_questions": [
        "Quá trình phân tích đã quá thời gian %s giây; hãy thử lại hoặc giảm phạm vi dữ liệu.",
        "Kiểm tra Claude Code đã đăng nhập bằng đúng tài khoản đang chạy web server."
      ]
    }""" % total_timeout


def generate_release_premortem(ticket, evidence_catalog, source_gaps, change_context="", strict_json=False):
    """Generate a structured pre-mortem with one bounded compact retry."""
    try:
        return _run_claude(
            _premortem_prompt(
                ticket,
                evidence_catalog,
                source_gaps,
                change_context=change_context,
                strict_json=strict_json,
            ),
            QUALITY_TIME_MACHINE_SYSTEM_PROMPT,
            timeout=PREMORTEM_TIMEOUT_SECONDS,
            model=PREMORTEM_MODEL,
            effort=PREMORTEM_EFFORT,
        )
    except LLMTimeoutError:
        retry_catalog = evidence_catalog[:PREMORTEM_RETRY_EVIDENCE_COUNT]
        try:
            return _run_claude(
                _premortem_prompt(
                    ticket,
                    retry_catalog,
                    source_gaps,
                    compact=True,
                    change_context=change_context,
                    strict_json=strict_json,
                ),
                QUALITY_TIME_MACHINE_SYSTEM_PROMPT,
                timeout=PREMORTEM_RETRY_TIMEOUT_SECONDS,
                model=PREMORTEM_MODEL,
                effort=PREMORTEM_EFFORT,
            )
        except LLMTimeoutError:
            return _timeout_fallback_report(
                PREMORTEM_TIMEOUT_SECONDS + PREMORTEM_RETRY_TIMEOUT_SECONDS
            )


def _parse_answer(raw):
    """Tách câu trả lời và danh sách label nguồn đã thực sự dùng (nếu model tuân thủ format)."""
    if SOURCES_MARKER not in raw:
        return raw, None  # None = không parse được, caller nên fallback hiển thị hết

    answer_part, _, sources_part = raw.partition(SOURCES_MARKER)
    labels = []
    for line in sources_part.strip().splitlines():
        line = line.strip().lstrip("-•").strip()
        if line and line.lower() not in ("không có", "khong co"):
            labels.append(line)
    return answer_part.strip(), labels
