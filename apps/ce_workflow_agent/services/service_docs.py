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


def test_design_path(doc_path):
    """File test design của 1 feature: docs/features/test_design/<cùng tên file doc>. File này là
    nguồn chính của bộ use case/scenario/testcase (Claude Doc chỉ dùng để duyệt, chốt xong thì
    đồng bộ về đây) — tách khỏi file doc chính vì bảng testcase rất dài."""
    p = Path(doc_path)
    return p.parent / "test_design" / p.name


def load_test_design(doc_path):
    """Markdown test design đã escape HTML thô, hoặc None nếu feature chưa có file. Phải escape vì
    dữ liệu test cố ý chứa chuỗi như "<script>alert(1)</script>" và template render bằng |safe."""
    p = test_design_path(doc_path)
    if not p.exists():
        return None
    from services import service_test_design as tdsvc  # import muộn: service_test_design không phụ thuộc module này
    return tdsvc.web_markdown(p.read_text(encoding="utf-8")).replace("<", "&lt;")


def extract_confluence_page_ids(sources_md):
    """Trích pageId từ link Confluence dạng .../pages/viewpage.action?pageId=NNNN trong
    section "Nguồn tài liệu" — dùng để kiểm tra ngày sửa cuối, cảnh báo doc có thể lỗi
    thời. Link dạng /display/SPACE/Tiêu-đề (không có pageId) bị bỏ qua — cần thêm 1 lượt
    gọi API tra cứu theo tiêu đề mới resolve được id, không đáng công cho 1 tính năng
    cảnh báo nhẹ."""
    return list(dict.fromkeys(re.findall(r"pageId=(\d+)", sources_md)))
