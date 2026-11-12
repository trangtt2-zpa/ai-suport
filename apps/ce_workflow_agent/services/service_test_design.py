"""Đọc / sửa / lưu file test design (docs/features/test_design/<feature>.md) cho tab Test Design.

File được chia thành 3 loại block theo dòng: heading (dòng bắt đầu bằng #), table (các dòng liên
tiếp bắt đầu bằng |) và prose (mọi thứ còn lại, giữ nguyên văn kể cả dòng trống) — nên
serialize(parse(text)) trả lại đúng nguyên văn file. Khi lưu chỉ cho sửa nội dung ô bảng (kể cả
thêm/xoá dòng) và nội dung prose; heading, số lượng/thứ tự block và header của từng bảng phải giữ
nguyên để cấu trúc file luôn ổn định. Mỗi lần lưu: kiểm tra hash chống ghi đè, chép bản cũ vào
HISTORY_DIR, ghi file mới qua file tạm rồi replace.
"""

import hashlib
import os
import re
from datetime import datetime
from pathlib import Path
from app_paths import APP_DIR

HISTORY_DIR = Path(os.getenv(
    "CE_TEST_DESIGN_HISTORY_DIR",
    str(APP_DIR / ".data" / "test_design_history"),
))


class ConflictError(Exception):
    """File đã bị sửa (bởi người khác hoặc Claude) kể từ lúc mở chế độ chỉnh sửa."""


class InvalidEdit(Exception):
    """Dữ liệu gửi lên làm thay đổi cấu trúc file (heading, block, header bảng, số cột)."""


def content_hash(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _cells(line):
    return [c.strip() for c in line.strip()[1:-1].split("|")]


def _clean_cell(value):
    return re.sub(r"\s*\r?\n\s*", " ", str(value)).replace("|", "/").strip()


def parse(text):
    """Trả về danh sách block: {"type": "heading", "text"}, {"type": "prose", "text"},
    {"type": "table", "header", "sep", "rows"}."""
    blocks = []
    for line in text.split("\n"):
        last = blocks[-1] if blocks else None
        if re.match(r"^#{1,6}\s", line):
            blocks.append({"type": "heading", "text": line})
        elif line.startswith("|"):
            # Dòng "|" ngay sau 1 block table (không xen dòng khác) là dòng tiếp của bảng đó.
            if last and last["type"] == "table":
                if last["sep"] is None:
                    last["sep"] = line
                else:
                    last["rows"].append(_cells(line))
            else:
                blocks.append({"type": "table", "header": _cells(line), "sep": None, "rows": []})
        elif last and last["type"] == "prose":
            last["text"] += "\n" + line
        else:
            blocks.append({"type": "prose", "text": line})
    return blocks


def _row(cells):
    return "| " + " | ".join(cells) + " |"


def serialize(blocks):
    lines = []
    for b in blocks:
        if b["type"] == "heading":
            lines.append(b["text"])
        elif b["type"] == "prose":
            lines.extend(str(b["text"]).replace("\r\n", "\n").split("\n"))
        else:
            lines.append(_row([_clean_cell(c) for c in b["header"]]))
            lines.append(b.get("sep") or "|" + "---|" * len(b["header"]))
            lines.extend(_row([_clean_cell(c) for c in r]) for r in b["rows"])
    return "\n".join(lines)


# Tab Test Design trên web chỉ hiện từ mục "Nghi lỗi phát hiện khi khảo sát" trở đi và bỏ mục
# "Phân tích nghiệp vụ" (người vận hành thấy rườm rà, 2026-10-06). File vẫn giữ nguyên các phần này
# (nguồn duy nhất) — chỉ ẩn khi hiển thị/sửa trên web; editor gửi lại block ẩn nguyên vẹn khi lưu.
WEB_START_HEADING = "Nghi lỗi phát hiện khi khảo sát"
WEB_HIDDEN_SECTIONS = ("Phân tích nghiệp vụ",)


def _heading_level_title(block):
    m = re.match(r"^(#{1,6})\s+(.*)$", block["text"])
    return len(m.group(1)), m.group(2).strip()


def web_hidden_indexes(blocks):
    """Chỉ số các block ẩn trên web: mọi block trước heading WEB_START_HEADING (nếu có heading đó)
    và mỗi mục trong WEB_HIDDEN_SECTIONS (heading tới trước heading cùng cấp hoặc cao hơn kế tiếp)."""
    hidden = set()
    titles = [(_heading_level_title(b) if b["type"] == "heading" else None) for b in blocks]
    start = next((i for i, h in enumerate(titles) if h and h[1] == WEB_START_HEADING), None)
    if start is not None:
        hidden.update(range(start))
    i = 0
    while i < len(blocks):
        h = titles[i]
        if h and h[1] in WEB_HIDDEN_SECTIONS:
            level = h[0]
            j = i + 1
            while j < len(blocks) and not (titles[j] and titles[j][0] <= level):
                j += 1
            hidden.update(range(i, j))
            i = j
        else:
            i += 1
    return hidden


def web_markdown(text):
    """Markdown của file test design sau khi bỏ các phần ẩn trên web."""
    blocks = parse(text)
    hidden = web_hidden_indexes(blocks)
    return serialize([b for i, b in enumerate(blocks) if i not in hidden]).lstrip("\n")


def load(path):
    text = Path(path).read_text(encoding="utf-8")
    blocks = parse(text)
    hidden = web_hidden_indexes(blocks)
    public = [{**{k: v for k, v in b.items() if k != "sep"}, **({"web_hidden": True} if i in hidden else {})}
              for i, b in enumerate(blocks)]
    return {"hash": content_hash(text), "blocks": public}


def _merge(current, edited):
    """Áp nội dung sửa lên cấu trúc hiện tại; ném InvalidEdit nếu cấu trúc bị đổi."""
    if not isinstance(edited, list) or len(edited) != len(current):
        raise InvalidEdit("Số mục trong file không khớp — tải lại trang rồi sửa lại.")
    merged = []
    for cur, new in zip(current, edited):
        if not isinstance(new, dict) or new.get("type") != cur["type"]:
            raise InvalidEdit("Thứ tự các mục trong file bị thay đổi.")
        if cur["type"] == "heading":
            if new.get("text") != cur["text"]:
                raise InvalidEdit("Không được đổi tiêu đề mục.")
            merged.append(cur)
        elif cur["type"] == "prose":
            merged.append({"type": "prose", "text": str(new.get("text", ""))})
        else:
            if [str(h) for h in new.get("header", [])] != cur["header"]:
                raise InvalidEdit("Không được đổi tiêu đề cột của bảng.")
            rows = new.get("rows")
            if not isinstance(rows, list):
                raise InvalidEdit("Dữ liệu bảng không hợp lệ.")
            width = len(cur["header"])
            for r in rows:
                if not isinstance(r, list) or len(r) != width:
                    raise InvalidEdit(f"Mỗi dòng của bảng phải có đúng {width} cột.")
            merged.append({"type": "table", "header": cur["header"], "sep": cur["sep"],
                           "rows": [[str(c) for c in r] for r in rows]})
    return merged


def save(path, blocks, base_hash, user):
    """Ghi nội dung đã sửa; trả về hash mới. Ném ConflictError / InvalidEdit."""
    path = Path(path)
    text = path.read_text(encoding="utf-8")
    if content_hash(text) != base_hash:
        raise ConflictError("File đã được sửa ở nơi khác kể từ lúc bạn mở chế độ chỉnh sửa.")
    new_text = serialize(_merge(parse(text), blocks))
    if new_text == text:
        return base_hash
    safe_user = re.sub(r"[^A-Za-z0-9_.-]", "_", user or "unknown")[:40]
    hist = HISTORY_DIR / path.stem
    hist.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    (hist / f"{stamp}-{safe_user}.md").write_text(text, encoding="utf-8")
    tmp = path.with_suffix(".md.tmp")
    tmp.write_text(new_text, encoding="utf-8")
    os.replace(tmp, path)
    return content_hash(new_text)

def _tables(path):
    """Trả về danh sách bảng từ file test design."""
    return [b for b in parse(Path(path).read_text(encoding="utf-8")) if b["type"] == "table"]


def _plain_title(title):
    """Tiêu đề case có thể được in đậm (**...**) trong file test design để đánh dấu case regression
    cần review — bỏ dấu in đậm khi đưa tên case sang tab Automation Test."""
    if len(title) > 4 and title.startswith("**") and title.endswith("**"):
        return title[2:-2].strip()
    return title


def approved_testcases(path):
    """Các dòng bảng Testcase có cột Duyệt = "Đã duyệt", kèm tên scenario lấy từ bảng Scenario.
    Đây là nguồn duy nhất của nội dung case trên tab Regression (không chép text vào code)."""
    tables = _tables(path)
    scenarios = next((t for t in tables if t["header"][:3] == ["Mã", "Use case", "Scenario"]), None)
    names = {r[0]: r[2] for r in scenarios["rows"]} if scenarios else {}
    table = next((t for t in tables if t["header"][:3] == ["Mã", "Scenario", "Tiêu đề"]), None)
    if table is None:
        return []
    col = {h: i for i, h in enumerate(table["header"])}
    cases = []
    for r in table["rows"]:
        if r[col["Duyệt"]] != "Đã duyệt":
            continue
        cases.append({
            "id": r[col["Mã"]],
            "scenario": r[col["Scenario"]],
            "scenario_name": names.get(r[col["Scenario"]], ""),
            "title": _plain_title(r[col["Tiêu đề"]]),
            "data": r[col["Dữ liệu & tiền điều kiện"]],
            "steps": r[col["Các bước"]],
            "expected": r[col["Kết quả mong đợi"]],
            "priority": r[col["Ưu tiên"]],
        })
    return cases


_CODE_SUFFIX = re.compile(r"\s*\(\d+\)\s*$")


def category_tree(path):
    """Bảng mã danh mục (Loại yêu cầu → Nguồn tiếp nhận → Lý do) dạng dict lồng nhau, bỏ phần
    "(mã)" ở cuối mỗi tên — dùng để kiểm tra cascade 3 dropdown trên form tạo phong toả."""
    table = next(t for t in _tables(path) if t["header"] and t["header"][0].startswith("Loại yêu cầu"))
    tree = {}
    for r in table["rows"]:
        reasons = [_CODE_SUFFIX.sub("", x.strip()) for x in r[2].split(";") if x.strip()]
        tree.setdefault(_CODE_SUFFIX.sub("", r[0]), {})[_CODE_SUFFIX.sub("", r[1])] = reasons
    return tree


def _section_tables(blocks):
    """{tiêu đề mục "## ...": [bảng...]} — tìm bảng theo mục vì mỗi file đặt tên cột hơi khác nhau."""
    out, current = {}, None
    for b in blocks:
        if b["type"] == "heading":
            level, title = _heading_level_title(b)
            if level <= 2:
                current = title
        elif b["type"] == "table" and current:
            out.setdefault(current, []).append(b)
    return out


def design_stats(path):
    """Số liệu đầu tab Test Design, tính trực tiếp từ các bảng của file (không gõ cứng)."""
    sections = _section_tables(parse(Path(path).read_text(encoding="utf-8")))

    def rows(title):
        return sum(len(t["rows"]) for t in sections.get(title, []))

    tc = next((t for t in sections.get("Testcase", []) if t["header"][:3] == ["Mã", "Scenario", "Tiêu đề"]), None)
    tc_rows = tc["rows"] if tc else []
    col = {h: i for i, h in enumerate(tc["header"])} if tc else {}

    def column(name, normalize):
        return [normalize(r[col[name]]) for r in tc_rows] if name in col else []

    questions = [r for t in sections.get("Câu hỏi chặn bản final", []) for r in t["rows"]]
    q_tables = sections.get("Câu hỏi chặn bản final", [])
    answer_col = next((t["header"].index("Trả lời") for t in q_tables if "Trả lời" in t["header"]), None)
    answered = sum(1 for r in questions
                   if answer_col is not None and len(r) > answer_col and r[answer_col].strip() not in ("", "—", "-"))
    review = column("Duyệt", lambda v: v.split(" (")[0].strip())
    return {
        "use_cases": rows("Use case"),
        "scenarios": rows("Scenario"),
        "testcases": len(tc_rows),
        "bugs": rows("Nghi lỗi phát hiện khi khảo sát"),
        "questions": len(questions),
        "questions_open": len(questions) - answered,
        "approved": review.count("Đã duyệt"),
    }
