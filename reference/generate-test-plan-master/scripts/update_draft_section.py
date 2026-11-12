"""
Cập nhật lại một phần nội dung của page đã tạo trước đó (vd. draft đã tạo
bằng create_draft.py nhưng cần sửa lại 1 mục sau khi content.json thay đổi),
thay vì tạo page mới.

Chỉ những key có trong `--content` mới bị ghi đè (giống fill_template.py) —
lấy nguyên storage-format hiện tại của page làm "template" nền, nên các phần
không được nhắc tới trong content.json giữ nguyên y hệt bản đang có trên
Confluence.

Usage:
    python3 update_draft_section.py --page-id 346536800 --content content.json
"""

import argparse
import json
import sys

from env_config import load_config
from confluence_client import get_page_storage, update_page_content
from fill_template import fill_template


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--page-id", required=True, help="ID page Confluence cần cập nhật")
    parser.add_argument("--content", required=True, help="File JSON chỉ chứa các key cần sửa")
    args = parser.parse_args()

    cfg = load_config()
    base_url = cfg["CONFLUENCE_BASE_URL"]
    token = cfg["CONFLUENCE_TOKEN"]

    current = get_page_storage(base_url, token, args.page_id, status="draft")

    with open(args.content, encoding="utf-8") as f:
        content = json.load(f)

    updated_html = fill_template(current["storage_value"], content, current["title"])

    result = update_page_content(
        base_url,
        token,
        args.page_id,
        current["title"],
        updated_html,
        current["version"],
        status="draft",
    )

    print(json.dumps(result, ensure_ascii=False, indent=2))
    if result.get("status") == "draft":
        print(f"\nĐã cập nhật DRAFT: {result['url']}", file=sys.stderr)
    else:
        print(f"\nĐã cập nhật page (không ở trạng thái draft — xem cảnh báo phía trên): {result['url']}", file=sys.stderr)


if __name__ == "__main__":
    main()
