"""Đường dẫn dùng chung — mọi module cần path phải import từ đây, không tự suy Path(__file__)."""

from pathlib import Path

APP_DIR = Path(__file__).resolve().parent
REPO_ROOT = APP_DIR.parent.parent
