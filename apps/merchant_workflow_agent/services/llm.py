"""Bọc Claude Code headless (`claude -p`) — sinh câu trả lời Q&A domain Merchant Operation.

Giống hệt cơ chế của ce_workflow_agent/services/llm.py (subprocess claude -p,
không cần ANTHROPIC_API_KEY riêng) — chỉ khác SYSTEM_PROMPT cho domain Merchant
Operation. Chỉ port phần streaming (_stream_claude/answer_question_stream),
không port _run_claude/answer_question không-stream vì /kb/stream là nơi
duy nhất UI dùng tới.
"""

import json
import re
import subprocess
import tempfile
import threading

SOURCES_MARKER = "===NGUỒN_ĐÃ_DÙNG==="

SYSTEM_PROMPT = (
    "Bạn là trợ lý tra cứu kiến thức domain Merchant Operation của Zalopay (onboarding, "
    "quản lý merchant, thanh toán/hoàn tiền, đối soát/settlement/ví merchant, hợp đồng/billing, "
    "ứng dụng/website merchant, công cụ nội bộ, vận hành & hỗ trợ merchant), dùng cho team vận "
    "hành nội bộ. Bạn CHỈ được trả lời dựa đúng trên nội dung tài liệu Confluence đã dán trong "
    "tin nhắn này — bạn KHÔNG có khả năng truy cập internet, MCP, hay bất kỳ công cụ nào khác "
    "ngoài văn bản đã cho. Nếu tài liệu không đủ thông tin để trả lời, chỉ cần nói rõ là không "
    "tìm thấy trong tài liệu đã cung cấp — KHÔNG được nói rằng bạn 'đã thử truy cập' hay 'cần "
    "quyền truy cập' Confluence/công cụ nào khác, vì bạn không hề thực hiện thao tác đó. Đừng "
    "tự suy luận hay bịa thông tin. "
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


class LLMError(Exception):
    pass


class LLMTimeoutError(LLMError):
    pass


def _context_blocks_to_text(context_blocks: list[dict]) -> str:
    if not context_blocks:
        return "(Không tìm thấy tài liệu nào liên quan.)"
    parts = []
    for block in context_blocks:
        parts.append(f"### {block['label']} ({block['url']})\n{block['body']}")
    return "\n\n".join(parts)


def _question_prompt(question: str, context_blocks: list[dict]) -> str:
    context = _context_blocks_to_text(context_blocks)
    return f"Tài liệu liên quan:\n\n{context}\n\n---\n\nCâu hỏi: {question}"


def _iter_stream_json(lines):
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


def _stream_claude(prompt: str, system_prompt: str, timeout: int = TIMEOUT_SECONDS):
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
            raise LLMTimeoutError(f"claude -p timeout sau {timeout}s")
        if result is None or result.get("is_error") or proc.returncode != 0:
            stderr_file.seek(0)
            detail = (result or {}).get("result") or stderr_file.read().strip()
            raise LLMError(f"claude -p lỗi: {str(detail)[:500]}")
        if not got_text and result.get("result"):
            yield result["result"]
    finally:
        stderr_file.close()


def answer_question_stream(question: str, context_blocks: list[dict]):
    prompt = _question_prompt(question, context_blocks)
    yield from _stream_claude(prompt, SYSTEM_PROMPT)


_LIST_ITEM_RE = re.compile(r"^\s*([-*+]|\d+[.)])\s+")


def normalize_markdown_lists(text: str) -> str:
    lines = text.split("\n")
    out = []
    in_code_block = False
    for i, line in enumerate(lines):
        if line.strip().startswith("```"):
            in_code_block = not in_code_block
            out.append(line)
            continue
        if not in_code_block and _LIST_ITEM_RE.match(line):
            prev = out[-1] if out else ""
            if prev.strip() and not _LIST_ITEM_RE.match(prev):
                out.append("")
        out.append(line)
    return "\n".join(out)


def _parse_answer(raw: str):
    if SOURCES_MARKER not in raw:
        return raw, None
    answer_part, _, sources_part = raw.partition(SOURCES_MARKER)
    labels = []
    for line in sources_part.strip().split("\n"):
        line = line.strip().lstrip("-•").strip()
        if not line or line.lower() == "không có":
            continue
        labels.append(line)
    return answer_part.strip(), labels


def parse_answer(raw: str):
    return _parse_answer(raw)
