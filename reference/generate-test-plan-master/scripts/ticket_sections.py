"""
Tách description của một Jira ticket thành 3 phần bắt buộc của team:
Context, Requirement, Acceptance Criteria.

Vì sao tách riêng thành module này: cách trình bày 3 phần này không thống
nhất giữa các ticket (heading kiểu Jira wiki `h2. Context`, markdown `##
Context`, hay chỉ in đậm `*Context*` rồi xuống dòng). Thay vì bắt người dùng
chuẩn hóa lại từng ticket, parser ở đây thử nhận diện vài kiểu phổ biến nhất
và báo rõ khi không nhận diện được, thay vì âm thầm trả về rỗng hoặc lẫn lộn
nội dung.

Nguyên tắc: CHỈ coi một dòng là ranh giới section khi có tín hiệu rõ ràng
(heading marker, hoặc label đứng một mình trên dòng kèm dấu `:`/bold) — một
câu văn tình cờ bắt đầu bằng chữ "Context" hay "Requirement" không nên bị
hiểu nhầm thành tiêu đề section.
"""

import re

SECTION_ALIASES = {
    "context": "context",
    "background": "context",
    "requirement": "requirement",
    "requirements": "requirement",
    "acceptance criteria": "acceptance_criteria",
    "acceptance criterias": "acceptance_criteria",
    "acceptance criterion": "acceptance_criteria",
    "ac": "acceptance_criteria",
}

_LABEL_ALT = r"(context|background|requirements?|acceptance criterias?|acceptance criterion|ac)"

# 1) Heading rõ ràng: "h1. Context" .. "h6. Context", hoặc markdown "## Context"
_HEADING_RE = re.compile(rf"^\s*(?:h[1-6]\.|#{{1,6}})\s*{_LABEL_ALT}\s*$", re.IGNORECASE)

# 2) Label in đậm đứng một mình trên dòng: "*Context*" hoặc "**Context**", có thể kèm ":"
_BOLD_ALONE_RE = re.compile(rf"^\s*\*{{1,2}}\s*{_LABEL_ALT}\s*\*{{1,2}}\s*:?\s*$", re.IGNORECASE)

# 3) Label thường kèm dấu hai chấm, có thể có nội dung ngay sau đó trên cùng dòng
_COLON_RE = re.compile(rf"^\s*\*{{0,2}}{_LABEL_ALT}\*{{0,2}}\s*:\s*(.*)$", re.IGNORECASE)


def _normalize(label: str) -> str:
    return re.sub(r"\s+", " ", label.strip().lower())


def _match_label(line: str):
    """Trả về (section_key, trailing_content_trên_cùng_dòng) nếu dòng này là
    ranh giới section, ngược lại trả (None, None)."""
    for pattern in (_HEADING_RE, _BOLD_ALONE_RE):
        m = pattern.match(line)
        if m:
            key = SECTION_ALIASES.get(_normalize(m.group(1)))
            if key:
                return key, ""

    m = _COLON_RE.match(line)
    if m:
        key = SECTION_ALIASES.get(_normalize(m.group(1)))
        if key:
            return key, m.group(2).strip()

    return None, None


def split_description_sections(description: str | None) -> dict:
    """Tách description thành context / requirement / acceptance_criteria.

    Luôn trả kèm `raw` (description gốc, không sửa) và `parsed` (bool) để nơi
    gọi biết chắc là đã tách được hay chưa — nếu `parsed` là False, các field
    context/requirement/acceptance_criteria sẽ là None và nên đọc `raw` thay
    vì coi ticket đó là "thiếu 3 phần bắt buộc".
    """
    result = {
        "context": None,
        "requirement": None,
        "acceptance_criteria": None,
        "raw": description or "",
        "parsed": False,
    }
    if not description:
        return result

    buffers = {"context": [], "requirement": [], "acceptance_criteria": []}
    current_key = None
    matched_any = False

    for line in description.splitlines():
        key, trailing = _match_label(line)
        if key:
            matched_any = True
            current_key = key
            if trailing:
                buffers[key].append(trailing)
            continue
        if current_key:
            buffers[current_key].append(line)

    if matched_any:
        result["parsed"] = True
        for key in ("context", "requirement", "acceptance_criteria"):
            text = "\n".join(buffers[key]).strip()
            result[key] = text or None

    return result


if __name__ == "__main__":
    import json
    import sys

    text = sys.stdin.read()
    print(json.dumps(split_description_sections(text), ensure_ascii=False, indent=2))
