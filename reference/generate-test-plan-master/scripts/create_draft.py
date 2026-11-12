"""
Orchestrator: đọc content JSON (do Claude soạn) + template storage cache,
điền vào nhau, rồi tạo page DRAFT trên Confluence trong personal space.

Đây là script cuối cùng trong luồng, chạy sau khi:
  1. jira_client.py đã lấy dữ liệu ticket
  2. confluence_client.py (qua get_page_plaintext) đã lấy nội dung epic doc
  3. Claude đã đọc dữ liệu ở bước 1-2 và soạn ra content.json theo đúng
     schema ở references/content_schema.md
  4. fetch_and_cache_template.py đã chạy ít nhất 1 lần để có
     references/template_storage_cache.html

Usage:
    python3 create_draft.py --epic-key ABC-100 --epic-title "Thanh toán QR" \
        --content content.json
"""

import argparse
import json
import os
import sys

from env_config import load_config
from confluence_client import create_draft_page
from fill_template import fill_template

TEMPLATE_CACHE_PATH = os.path.join(
    os.path.dirname(__file__), "..", "references", "template_storage_cache.html"
)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--epic-key", required=True, help="Vd: ABC-100")
    parser.add_argument("--epic-title", required=True, help="Tên epic, dùng để đặt tiêu đề trang")
    parser.add_argument("--content", required=True, help="File JSON nội dung test plan")
    parser.add_argument(
        "--template",
        default=TEMPLATE_CACHE_PATH,
        help="File storage-format template (mặc định: cache đã fetch)",
    )
    args = parser.parse_args()

    if not os.path.exists(args.template):
        print(
            f"Không tìm thấy {args.template}.\n"
            "Chạy `python3 fetch_and_cache_template.py --page-url <url template>` trước.",
            file=sys.stderr,
        )
        sys.exit(1)

    with open(args.template, encoding="utf-8") as f:
        template_html = f.read()
    with open(args.content, encoding="utf-8") as f:
        content = json.load(f)

    # Không đưa epic_key vào title — chỉ dùng để log/tra cứu nội bộ.
    title = f"Test Plan - {args.epic_title}"
    filled_html = fill_template(template_html, content, title)

    cfg = load_config()
    result = create_draft_page(
        cfg["CONFLUENCE_BASE_URL"],
        cfg["CONFLUENCE_TOKEN"],
        cfg["CONFLUENCE_DRAFT_SPACE_KEY"],
        title,
        filled_html,
    )

    print(json.dumps(result, ensure_ascii=False, indent=2))
    if result.get("status") == "draft":
        print(f"\nĐã tạo DRAFT cho epic {args.epic_key}: {result['url']}", file=sys.stderr)
        print("Trang chỉ hiển thị cho bạn cho tới khi tự bấm Publish trên Confluence.", file=sys.stderr)
    else:
        print(f"\nĐã tạo page cho epic {args.epic_key} (không ở trạng thái draft — xem cảnh báo phía trên): {result['url']}", file=sys.stderr)


if __name__ == "__main__":
    main()
