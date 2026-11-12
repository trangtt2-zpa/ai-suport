"""
Tải bản storage-format THẬT của trang "Test Plan - Template" trên Confluence
và lưu cache local, để fill_template.py dùng làm khung dựng test plan.

Vì sao cần bước riêng này: file .doc người dùng gửi kèm chỉ là bản export
xem-để-đọc (mất hết macro Confluence như status lozenge, table of contents).
Nếu build page mới từ bản mất-macro đó, page tạo ra sẽ nhìn "thô" hơn nhiều
so với các test plan khác trong Confluence. Cách đáng tin cậy hơn là lấy
đúng storage-format XHTML gốc rồi chỉ thay nội dung ô/bảng, giữ nguyên toàn
bộ macro và style.

Chạy 1 lần khi setup skill (hoặc mỗi khi template gốc trên Confluence đổi):

    python3 fetch_and_cache_template.py --page-url "https://confluence.zalopay.vn/display/~trinhltt2/Test+Plan+-+Template"

hoặc nếu đã biết page ID, set CONFLUENCE_TEMPLATE_PAGE_ID trong .env.local rồi
chạy không cần tham số.
"""

import argparse
import os

from env_config import load_config
from confluence_client import get_page_storage, resolve_page_id_from_url

CACHE_PATH = os.path.join(
    os.path.dirname(__file__), "..", "references", "template_storage_cache.html"
)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--page-url", help="URL đầy đủ của trang template trên Confluence"
    )
    args = parser.parse_args()

    cfg = load_config()

    if args.page_url:
        page_id = resolve_page_id_from_url(
            cfg["CONFLUENCE_BASE_URL"], cfg["CONFLUENCE_TOKEN"], args.page_url
        )
    elif cfg.get("CONFLUENCE_TEMPLATE_PAGE_ID"):
        page_id = cfg["CONFLUENCE_TEMPLATE_PAGE_ID"]
    else:
        raise SystemExit(
            "Cần truyền --page-url hoặc set CONFLUENCE_TEMPLATE_PAGE_ID trong .env.local"
        )

    page = get_page_storage(cfg["CONFLUENCE_BASE_URL"], cfg["CONFLUENCE_TOKEN"], page_id)

    with open(CACHE_PATH, "w", encoding="utf-8") as f:
        f.write(page["storage_value"])

    print(f"Đã cache template '{page['title']}' (page id {page['id']}, version {page['version']})")
    print(f"Lưu tại: {os.path.abspath(CACHE_PATH)}")


if __name__ == "__main__":
    main()
