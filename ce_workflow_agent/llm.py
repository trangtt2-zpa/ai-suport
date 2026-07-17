"""Bọc Claude Code headless (`claude -p`) — sinh câu trả lời Q&A domain CE.

Dùng subprocess gọi CLI `claude -p` thay vì Anthropic API trực tiếp, để không cần
ANTHROPIC_API_KEY riêng — tận dụng auth có sẵn của Claude Code trên máy đang chạy
app này. Đánh đổi: mỗi câu hỏi mất ~10-20s (CLI khởi động lại mỗi lần), tính vào
quota Claude cá nhân, và chỉ chạy được trên máy có Claude Code đăng nhập.
"""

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


class LLMError(Exception):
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


def _run_claude(prompt, system_prompt, timeout=TIMEOUT_SECONDS):
    try:
        result = subprocess.run(
            [
                "claude", "-p", prompt,
                "--append-system-prompt", system_prompt,
                "--disallowed-tools", DISALLOWED_TOOLS,
                "--output-format", "text",
            ],
            capture_output=True,
            text=True,
            timeout=timeout,
        )
    except FileNotFoundError:
        raise LLMError("Không tìm thấy lệnh `claude` trên máy này — cần cài Claude Code CLI.") from None
    except subprocess.TimeoutExpired:
        raise LLMError(f"Claude Code không phản hồi sau {timeout}s.") from None

    if result.returncode != 0:
        raise LLMError(f"claude -p lỗi: {result.stderr.strip()[:500]}")

    return result.stdout.strip()


def answer_question(question, context_blocks):
    """context_blocks: list các dict {"label": str, "body": str, "url": str|None}."""
    context = _context_blocks_to_text(context_blocks)
    prompt = f"Tài liệu liên quan:\n\n{context}\n\n---\n\nCâu hỏi: {question}"
    raw = _run_claude(prompt, SYSTEM_PROMPT)
    return _parse_answer(raw)


def generate_test_checklist(ticket, context_blocks):
    """ticket: dict {"key","summary","description","issue_type"}."""
    context = _context_blocks_to_text(context_blocks)
    prompt = (
        f"Tài liệu liên quan:\n\n{context}\n\n---\n\n"
        f"Jira ticket: {ticket.get('key', '')} — loại: {ticket.get('issue_type', '')}\n"
        f"Summary: {ticket.get('summary', '')}\n\n"
        f"Description:\n{ticket.get('description') or '(không có mô tả)'}\n\n"
        "Hãy sinh checklist test cho ticket này."
    )
    raw = _run_claude(prompt, TEST_DESIGN_SYSTEM_PROMPT, timeout=CHECKLIST_TIMEOUT_SECONDS)
    return _parse_answer(raw)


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
