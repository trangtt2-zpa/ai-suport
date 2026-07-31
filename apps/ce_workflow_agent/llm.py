"""Bọc Claude Code headless (`claude -p`) — sinh câu trả lời Q&A domain CE.

Dùng subprocess gọi CLI `claude -p` thay vì Anthropic API trực tiếp, để không cần
ANTHROPIC_API_KEY riêng — tận dụng auth có sẵn của Claude Code trên máy đang chạy
app này. Đánh đổi: mỗi câu hỏi mất ~10-20s (CLI khởi động lại mỗi lần), tính vào
quota Claude cá nhân, và chỉ chạy được trên máy có Claude Code đăng nhập.
"""

import os
import subprocess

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
PREMORTEM_TIMEOUT_SECONDS = int(os.getenv("QTM_CLAUDE_TIMEOUT_SECONDS", "90"))
PREMORTEM_RETRY_TIMEOUT_SECONDS = int(os.getenv("QTM_CLAUDE_RETRY_TIMEOUT_SECONDS", "60"))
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
    "Mỗi case là 1 bullet ngắn gọn, cụ thể, test được ngay — không viết chung chung. Trả lời "
    "bằng tiếng Việt.\n\n"
    f"Sau khi viết XONG checklist, xuống dòng, viết đúng dòng '{SOURCES_MARKER}', rồi liệt kê "
    "mỗi dòng 1 label — COPY NGUYÊN VĂN label xuất hiện sau dấu ### trong phần 'Tài liệu liên "
    "quan' — của CHÍNH XÁC những tài liệu bạn thực sự dùng để sinh checklist. Nếu không dùng "
    "tài liệu nào, viết đúng 1 dòng 'Không có'."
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
        raise LLMError(f"claude -p lỗi: {result.stderr.strip()[:500]}")

    return result.stdout.strip()


def answer_question(question, context_blocks):
    """context_blocks: list các dict {"label": str, "body": str, "url": str|None}."""
    context = _context_blocks_to_text(context_blocks)
    prompt = f"Tài liệu liên quan:\n\n{context}\n\n---\n\nCâu hỏi: {question}"
    raw = _run_claude(prompt, SYSTEM_PROMPT)
    return _parse_answer(raw)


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


def _premortem_prompt(ticket, evidence_catalog, source_gaps, compact=False, change_context=""):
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


def generate_release_premortem(ticket, evidence_catalog, source_gaps, change_context=""):
    """Generate a structured pre-mortem with one bounded compact retry."""
    try:
        return _run_claude(
            _premortem_prompt(
                ticket,
                evidence_catalog,
                source_gaps,
                change_context=change_context,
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
