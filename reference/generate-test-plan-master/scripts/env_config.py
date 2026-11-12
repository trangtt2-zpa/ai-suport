"""
Đọc cấu hình kết nối Jira/Confluence từ file .env.local.

Dùng chung cho mọi script khác trong skill này. Tách riêng ra một file để
không script nào phải tự viết lại logic đọc/validate env — nếu sau này đổi
tên biến hay thêm biến mới, chỉ cần sửa một chỗ.
"""

import os
import sys
from pathlib import Path
from dotenv import load_dotenv

DEFAULT_ENV_FILENAME = ".env.local"

REQUIRED_VARS = [
    "JIRA_BASE_URL",
    "JIRA_TOKEN",
    "CONFLUENCE_BASE_URL",
    "CONFLUENCE_TOKEN",
]

OPTIONAL_VARS = {
    # Custom field ID chứa Acceptance Criteria trên Jira, nếu instance của
    # bạn dùng field riêng cho AC (khác field description mặc định).
    "JIRA_ACCEPTANCE_CRITERIA_FIELD": None,
    # Personal space nơi tạo draft, mặc định lấy theo ví dụ đã cho:
    # https://confluence.zalopay.vn/display/~trinhltt2/...
    "CONFLUENCE_DRAFT_SPACE_KEY": "~trinhltt2",
    # Page ID của chính trang "Test Plan - Template" trên Confluence, dùng để
    # fetch_and_cache_template.py biết tải bản storage-format thật ở đâu.
    "CONFLUENCE_TEMPLATE_PAGE_ID": None,
}


def load_config(env_path: str | None = None) -> dict:
    """Load và validate biến môi trường. Thoát chương trình với thông báo rõ
    ràng nếu thiếu biến bắt buộc, thay vì để requests ném lỗi 401 khó hiểu.

    Mặc định tìm `.env.local` ở thư mục gốc của skill (cùng cấp `scripts/` và
    `references/`), không phải cwd — để chạy script từ bất kỳ đâu vẫn tìm
    đúng file, không lệ thuộc người dùng đang đứng ở thư mục nào.
    """
    if env_path is None:
        default_path = Path(__file__).resolve().parent.parent / DEFAULT_ENV_FILENAME
        env_path = str(default_path) if default_path.exists() else DEFAULT_ENV_FILENAME

    load_dotenv(dotenv_path=env_path)

    config = {}
    missing = []
    for key in REQUIRED_VARS:
        value = os.environ.get(key)
        if not value:
            missing.append(key)
        config[key] = value

    if missing:
        print(
            f"Thiếu biến môi trường bắt buộc trong {DEFAULT_ENV_FILENAME}: " + ", ".join(missing) +
            f"\nTạo file {DEFAULT_ENV_FILENAME} (xem references/env.example) với Personal Access "
            "Token của Jira và Confluence trước khi chạy script này.",
            file=sys.stderr,
        )
        sys.exit(1)

    for key, default in OPTIONAL_VARS.items():
        config[key] = os.environ.get(key, default)

    return config
