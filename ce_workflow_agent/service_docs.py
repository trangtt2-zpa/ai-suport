"""Đọc & parse các file markdown tổng hợp thủ công (curated docs) — chia theo heading cấp 1 (# )."""

import re
from pathlib import Path


def load_curated_doc(path):
    """Trả về dict {tên section H1: nội dung markdown bên trong}. Rỗng nếu file không tồn tại."""
    p = Path(path)
    if not p.exists():
        return {}
    text = p.read_text(encoding="utf-8")

    sections = {}
    title, lines = None, []
    for line in text.splitlines():
        m = re.match(r"^#\s+(.*)", line)
        if m:
            if title is not None:
                sections[title] = "\n".join(lines).strip()
            title, lines = m.group(1).strip(), []
        else:
            lines.append(line)
    if title is not None:
        sections[title] = "\n".join(lines).strip()
    return sections
