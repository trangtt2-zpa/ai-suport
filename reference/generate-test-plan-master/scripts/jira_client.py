"""
Client gọi Jira REST API (Server/Data Center, Personal Access Token).

Chỉ có script này được phép đọc JIRA_TOKEN và gọi thẳng lên Jira — mọi script
khác trong skill phải đi qua đây để lấy dữ liệu ticket, không tự implement
HTTP call riêng. Điều này giúp nếu sau này đổi cách xác thực (vd. chuyển sang
OAuth hoặc Atlassian Cloud), chỉ cần sửa một file.
"""

import sys
import requests

from ticket_sections import split_description_sections


def _headers(token: str) -> dict:
    return {
        "Authorization": f"Bearer {token}",
        "Accept": "application/json",
    }


def get_issue(base_url: str, token: str, issue_key: str, ac_field: str | None = None) -> dict:
    """Lấy thông tin một Jira issue.

    Trả về dict rút gọn, dễ đưa cho Claude đọc, thay vì nguyên payload Jira
    (rất dài và có nhiều field không liên quan tới việc viết test plan).
    """
    url = f"{base_url.rstrip('/')}/rest/api/2/issue/{issue_key}"
    resp = requests.get(url, headers=_headers(token), timeout=20)

    if resp.status_code == 404:
        raise ValueError(f"Không tìm thấy ticket {issue_key} (404). Kiểm tra lại issue key.")
    if resp.status_code == 401:
        raise PermissionError(
            f"JIRA_TOKEN không hợp lệ hoặc hết hạn khi lấy {issue_key} (401)."
        )
    resp.raise_for_status()

    data = resp.json()
    fields = data.get("fields", {})
    description = fields.get("description")

    # Mọi ticket trong team này bắt buộc có 3 phần: Context, Requirement,
    # Acceptance Criteria — thường viết chung trong field description. Tách
    # ra ngay ở đây để phần "viết content.json" (việc của Claude, không phải
    # script) đọc được từng phần rõ ràng, thay vì phải tự mò trong một khối
    # text lớn mỗi lần.
    sections = split_description_sections(description)

    # Nếu Jira instance dùng custom field riêng cho Acceptance Criteria
    # (JIRA_ACCEPTANCE_CRITERIA_FIELD), field đó đáng tin hơn kết quả tách từ
    # description — ưu tiên nó khi có.
    acceptance_criteria = sections["acceptance_criteria"]
    if ac_field and fields.get(ac_field):
        acceptance_criteria = fields[ac_field]

    return {
        "key": data.get("key"),
        "summary": fields.get("summary"),
        "description": description,
        "context": sections["context"],
        "requirement": sections["requirement"],
        "acceptance_criteria": acceptance_criteria,
        "sections_parsed": sections["parsed"],
        "issue_type": (fields.get("issuetype") or {}).get("name"),
        "status": (fields.get("status") or {}).get("name"),
        "priority": (fields.get("priority") or {}).get("name"),
        "components": [c.get("name") for c in fields.get("components", [])],
        "labels": fields.get("labels", []),
        "fix_versions": [v.get("name") for v in fields.get("fixVersions", [])],
        "parent_epic": (fields.get("parent") or {}).get("key"),
        "url": f"{base_url.rstrip('/')}/browse/{data.get('key')}",
    }


def get_issues(base_url: str, token: str, issue_keys: list[str], ac_field: str | None = None) -> list[dict]:
    """Lấy nhiều ticket, bỏ qua và cảnh báo ticket nào lỗi thay vì chết cả loạt
    — một ticket key gõ sai không nên làm hỏng toàn bộ quá trình build test plan."""
    results = []
    for key in issue_keys:
        try:
            issue = get_issue(base_url, token, key, ac_field)
            if not issue["sections_parsed"]:
                print(
                    f"[jira_client] Cảnh báo: {key} không nhận diện được cấu trúc "
                    "Context/Requirement/Acceptance Criteria trong description "
                    "(ticket này lẽ ra phải có đủ 3 phần). Đọc field 'description' "
                    "thô thay vì dựa vào context/requirement/acceptance_criteria "
                    "khi soạn content.json cho ticket này.",
                    file=sys.stderr,
                )
            results.append(issue)
        except Exception as exc:  # noqa: BLE001
            print(f"[jira_client] Bỏ qua {key}: {exc}", file=sys.stderr)
    return results


if __name__ == "__main__":
    import argparse
    import json
    from env_config import load_config

    parser = argparse.ArgumentParser(description="Fetch Jira issues cho test plan generator")
    parser.add_argument("issue_keys", nargs="+", help="Danh sách issue key, vd: ABC-101 ABC-102")
    parser.add_argument("--out", help="Ghi kết quả JSON ra file thay vì stdout")
    args = parser.parse_args()

    cfg = load_config()
    issues = get_issues(
        cfg["JIRA_BASE_URL"], cfg["JIRA_TOKEN"], args.issue_keys,
        ac_field=cfg.get("JIRA_ACCEPTANCE_CRITERIA_FIELD"),
    )
    output = json.dumps(issues, ensure_ascii=False, indent=2)
    if args.out:
        with open(args.out, "w", encoding="utf-8") as f:
            f.write(output)
        print(f"Đã ghi {len(issues)} ticket vào {args.out}")
    else:
        print(output)
