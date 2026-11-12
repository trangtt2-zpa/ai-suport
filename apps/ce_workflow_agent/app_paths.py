"""Đường dẫn gốc dùng chung — module nào cũng lấy mốc từ đây thay vì Path(__file__).

Giữ APP_DIR = thư mục chứa app.py để dữ liệu chạy (.data/, .playwright_*_state.json,
_debug_*) vẫn nằm đúng chỗ cũ sau khi chia package.
"""
from pathlib import Path

APP_DIR = Path(__file__).resolve().parent
REPO_ROOT = APP_DIR.parent.parent
