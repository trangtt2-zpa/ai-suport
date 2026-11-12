"""
Điền nội dung test plan vào khung storage-format lấy từ template Confluence
thật (xem fetch_and_cache_template.py), giữ nguyên mọi macro/format khác.

Cách hoạt động: với mỗi mục trong SECTIONS, tìm heading tương ứng trong HTML,
lấy các phần tử nằm giữa heading đó và heading tiếp theo, rồi:
  - "paragraph": thay nội dung đoạn placeholder (TBD/TODO) bằng text thật.
  - "list":      xóa các <li> mẫu, chèn danh sách bullet thật.
  - "table":     nhân bản dòng dữ liệu mẫu (dòng không có <th>) theo số lượng
                 record thật, xóa dòng mẫu gốc, giữ nguyên header.

Chỉ những phần được liệt kê trong content dict mới bị sửa — phần nào không
có trong content (vd. A2 Summary status, B1 Timelines) được giữ nguyên
placeholder gốc, vì đó là dữ liệu tiến độ thực thi chưa tồn tại ở bước tạo
draft, không phải nội dung Claude nên tự bịa ra.
"""

import sys
from bs4 import BeautifulSoup

SECTIONS = {
    "project_overview": {"heading": "A1. Project overview", "kind": "overview_checklist"},
    "quality_evaluation": {"heading": "A3. Quality evaluation", "kind": "paragraph"},
    "features": {
        "heading": "C1. New features to be tested",
        "kind": "table",
        "columns": ["no", "feature", "sub_l1", "sub_l2", "status", "quality_summary", "description", "docs"],
        "empty_row": {"no": "", "feature": "(chưa có ticket)", "sub_l1": "", "sub_l2": "", "status": "", "quality_summary": "", "description": "", "docs": ""},
    },
    "regression_candidates": {
        "heading": "C2. Regression test on impacted features",
        "kind": "table",
        "columns": ["no", "impacted_feature", "description"],
        "empty_row": {"no": "", "impacted_feature": "None identified", "description": ""},
    },
    "non_functional_tests": {"heading": "C3. Non functional tests", "kind": "paragraph"},
    "other_scopes": {"heading": "C4. Other scopes", "kind": "paragraph"},
    "not_to_be_tested": {
        "heading": "C5. Features/functions NOT to be tested",
        "kind": "table",
        "columns": ["feature", "reason"],
        "empty_row": {"feature": "None", "reason": ""},
    },
    "test_approach": {"heading": "D1. Test approach", "kind": "paragraph"},
    "test_design": {"heading": "D2. Test design", "kind": "feature_checklist"},
    "entry_criteria": {"heading": "E1. Entry criteria", "kind": "list"},
    "exit_criteria": {"heading": "E2. Exit criteria", "kind": "list"},
    "risks": {
        "heading": "F1. Risk",
        "kind": "table",
        "columns": ["risk", "mitigation", "contingency"],
        "empty_row": {"risk": "None identified", "mitigation": "", "contingency": ""},
    },
    "assumptions": {
        "heading": "F2. Assumption",
        "kind": "table",
        "columns": ["assumption", "impact"],
        "empty_row": {"assumption": "None identified", "impact": ""},
    },
    "dependencies": {
        "heading": "F3. Dependencies",
        "kind": "table",
        "columns": ["dependency", "description", "tool"],
        "empty_row": {"dependency": "None identified", "description": "", "tool": ""},
    },
}


def find_heading(soup, text):
    for tag in soup.find_all(["h1", "h2", "h3", "h4"]):
        if tag.get_text(strip=True).startswith(text):
            return tag
    return None


def get_section_elements(heading_tag):
    """Chỉ lấy các sibling TRỰC TIẾP của heading (cùng ac:layout-cell), dừng
    ở heading tiếp theo (vd E1/E2 dùng chung 1 cell). Trước đây dùng
    find_all_next() nên khi cell tiếp theo (section sau) không có heading
    ngay đầu, các phần tử "vô hại" của nó (ac:layout-section/ac:layout-cell
    rỗng) bị lẫn vào — không phá gì vì các nhánh "table"/"list"/"paragraph"
    chỉ lọc theo tag cụ thể, nhưng nhánh "feature_checklist" cần xóa TOÀN BỘ
    nội dung cũ để rebuild lại cho idempotent, nên phải scope đúng bằng
    sibling, không lấn sang cell/section kế tiếp.
    """
    elements = []
    for el in heading_tag.find_next_siblings():
        if getattr(el, "name", None) in ("h1", "h2", "h3", "h4"):
            break
        elements.append(el)
    return elements


def find_placeholder_paragraph(elements):
    paragraphs = [el for el in elements if el.name == "p"]
    for p in paragraphs:
        if p.get_text(strip=True).upper() in ("TBD", "TODO", ""):
            return p
    return paragraphs[-1] if paragraphs else None


def set_paragraph_text(p_tag, text):
    p_tag.clear()
    p_tag.append(text)


def set_list_items(soup, list_tag, items):
    list_tag.clear()
    for item in items:
        li = soup.new_tag("li")
        li.append(item)
        list_tag.append(li)


def build_project_overview_elements(soup, data):
    """Dựng khối HTML cho A1. Project overview: bullet list tóm tắt (thay vì
    đoạn văn dài), sau đó bullet list link tham khảo (dev tech spec, PO
    requirement doc...) để user dễ trace ngược tài liệu gốc.

    `data` là content["project_overview"] — dict {summary: [str, ...],
    references: [{label, url}, ...]}.
    """
    elements = []

    summary = data.get("summary") or []
    if summary:
        ul = soup.new_tag("ul")
        for point in summary:
            li = soup.new_tag("li")
            li.append(point)
            ul.append(li)
        elements.append(ul)

    references = data.get("references") or []
    if references:
        p = soup.new_tag("p")
        strong = soup.new_tag("strong")
        strong.append("References:")
        p.append(strong)
        elements.append(p)

        ul = soup.new_tag("ul")
        for ref in references:
            li = soup.new_tag("li")
            a = soup.new_tag("a", href=ref.get("url", ""))
            a.append(ref.get("label", ref.get("url", "")))
            li.append(a)
            ul.append(li)
        elements.append(ul)

    return elements


def build_test_case_table(soup, rows):
    """Bảng test case: cột No | Test Case | Status | Note. `rows` là list
    dict {test_case, status?, note?} — no được đánh số tự động theo thứ tự."""
    table = soup.new_tag("table")
    thead = soup.new_tag("thead")
    header_tr = soup.new_tag("tr")
    for col in ("No", "Test Case", "Status", "Note"):
        th = soup.new_tag("th")
        th.append(col)
        header_tr.append(th)
    thead.append(header_tr)
    table.append(thead)

    tbody = soup.new_tag("tbody")
    for i, row in enumerate(rows, start=1):
        tr = soup.new_tag("tr")
        for value in (str(i), row.get("test_case", ""), row.get("status") or "TODO", row.get("note", "")):
            td = soup.new_tag("td")
            td.append(value)
            tr.append(td)
        tbody.append(tr)
    table.append(tbody)
    return table


def build_requirement_checklist(soup, label, items):
    """Label in đậm + bullet list — dùng cho Requirement overview/analysis ở
    D2 (checklist thay vì đoạn văn). `items` là list string; 1 bullet có thể
    dùng "-->" để diễn tả flow (vd "A --> B --> C") nếu nội dung mô tả 1
    luồng xử lý tuần tự, câu chữ khác giữ nguyên bình thường."""
    elements = []
    if not items:
        return elements

    label_p = soup.new_tag("p")
    strong = soup.new_tag("strong")
    strong.append(label)
    label_p.append(strong)
    elements.append(label_p)

    ul = soup.new_tag("ul")
    for item in items:
        li = soup.new_tag("li")
        li.append(item)
        ul.append(li)
    elements.append(ul)

    return elements


def build_test_design_elements(soup, entries):
    """Dựng khối HTML cho D2. Test design: mỗi feature trong danh sách thành
    1 mục đánh số D2.1, D2.2, ... gồm overview + phân tích yêu cầu (dạng
    checklist), rồi 2 bảng test case (Happy case / Unhappy case).

    `entries` là content["test_design"] — list dict {feature,
    requirement_overview: [str, ...], requirement_analysis: [str, ...],
    happy_case: [{test_case, status, note}], unhappy_case: [...]}. Test case
    bên trong 2 bảng này được thiết kế dựa trên các kỹ thuật black-box ISTQB
    (Equivalence Partitioning, Boundary Value Analysis, Decision Table,
    State Transition, Error Guessing) nhưng khi trình bày trên Confluence
    chỉ gom theo 2 nhóm Happy/Unhappy case, không hiển thị lại tên kỹ thuật.
    """
    elements = []
    for idx, entry in enumerate(entries, start=1):
        # h5, KHÔNG phải h4: find_heading()/get_section_elements() coi mọi
        # h1-h4 là ranh giới section. Nếu dùng h4 ở đây, phần tử D2.x đầu
        # tiên sẽ bị hiểu nhầm là "heading kế tiếp" và cắt đứt toàn bộ nội
        # dung phía sau ngay từ lần re-render thứ 2 trở đi.
        sub_heading = soup.new_tag("h5")
        sub_heading.append(f"D2.{idx}. {entry.get('feature', '')}")
        elements.append(sub_heading)

        elements.extend(build_requirement_checklist(soup, "Requirement overview:", entry.get("requirement_overview")))
        elements.extend(build_requirement_checklist(soup, "Requirement analysis:", entry.get("requirement_analysis")))

        for label, key in (("Happy case", "happy_case"), ("Unhappy case", "unhappy_case")):
            rows = entry.get(key) or []
            if not rows:
                continue
            label_p = soup.new_tag("p")
            strong = soup.new_tag("strong")
            strong.append(label)
            label_p.append(strong)
            elements.append(label_p)
            elements.append(build_test_case_table(soup, rows))

    return elements


def fill_table(soup, table_tag, rows, columns):
    tbody = table_tag.find("tbody") or table_tag
    trs = tbody.find_all("tr", recursive=False)
    data_trs = [tr for tr in trs if not tr.find("th")]
    if not data_trs:
        print("[fill_template] Bảng không có dòng mẫu để nhân bản, bỏ qua.", file=sys.stderr)
        return
    for tr in data_trs:
        tr.decompose()
    for row in rows:
        tr = soup.new_tag("tr")
        for col in columns:
            td = soup.new_tag("td")
            td.append(str(row.get(col, "")))
            tr.append(td)
        tbody.append(tr)


def fill_template(template_html: str, content: dict, page_title: str) -> str:
    soup = BeautifulSoup(template_html, "html.parser")

    h1 = soup.find("h1")
    if h1 and "test plan" in h1.get_text(strip=True).lower():
        h1.clear()
        h1.append(page_title)

    for key, spec in SECTIONS.items():
        if key not in content:
            continue

        heading_tag = find_heading(soup, spec["heading"])
        if not heading_tag:
            print(f"[fill_template] Không tìm thấy heading '{spec['heading']}', bỏ qua mục '{key}'.", file=sys.stderr)
            continue

        elements = get_section_elements(heading_tag)

        if spec["kind"] == "paragraph":
            p = find_placeholder_paragraph(elements)
            if p is not None:
                set_paragraph_text(p, content[key])
            else:
                print(f"[fill_template] Không tìm thấy đoạn văn để điền cho '{key}'.", file=sys.stderr)

        elif spec["kind"] == "overview_checklist":
            # Xóa sạch nội dung cũ rồi build lại (idempotent), giống
            # "feature_checklist" — xem lý do ở get_section_elements().
            for el in elements:
                el.extract()
            new_elements = build_project_overview_elements(soup, content[key])
            for el in reversed(new_elements):
                heading_tag.insert_after(el)

        elif spec["kind"] == "list":
            lst = next((e for e in elements if e.name in ("ul", "ol")), None)
            if lst is not None:
                set_list_items(soup, lst, content[key])
            else:
                print(f"[fill_template] Không tìm thấy bullet list để điền cho '{key}'.", file=sys.stderr)

        elif spec["kind"] == "table":
            table = next((e for e in elements if e.name == "table"), None)
            if table is not None:
                rows = content[key] or [spec["empty_row"]]
                fill_table(soup, table, rows, spec["columns"])
            else:
                print(f"[fill_template] Không tìm thấy bảng để điền cho '{key}'.", file=sys.stderr)

        elif spec["kind"] == "feature_checklist":
            # Xóa sạch nội dung cũ (placeholder lần đầu, hoặc bản render cũ
            # nếu chạy lại) rồi build lại từ đầu — bắt buộc để idempotent,
            # khác các "kind" khác vốn chỉ thay/nhân bản 1 phần tử có sẵn.
            for el in elements:
                el.extract()
            new_elements = build_test_design_elements(soup, content[key])
            for el in reversed(new_elements):
                heading_tag.insert_after(el)

    return str(soup)


if __name__ == "__main__":
    import argparse
    import json

    parser = argparse.ArgumentParser(description="Test fill_template.py độc lập, không gọi Confluence")
    parser.add_argument("--template", required=True, help="File HTML storage-format template")
    parser.add_argument("--content", required=True, help="File JSON nội dung (xem references/content_schema.md)")
    parser.add_argument("--title", required=True, help="Tiêu đề test plan")
    parser.add_argument("--out", required=True, help="File HTML kết quả để kiểm tra")
    args = parser.parse_args()

    with open(args.template, encoding="utf-8") as f:
        template_html = f.read()
    with open(args.content, encoding="utf-8") as f:
        content = json.load(f)

    result = fill_template(template_html, content, args.title)
    with open(args.out, "w", encoding="utf-8") as f:
        f.write(result)
    print(f"Đã ghi kết quả vào {args.out}")
