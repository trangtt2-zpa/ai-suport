#!/usr/bin/env python3
"""Sao lưu dữ liệu chạy của CE Agent (apps/ce_workflow_agent/.data/) ra ngoài repo.

- SQLite: dùng sqlite3 backup API (an toàn khi web app đang ghi), file khác: copy nguyên.
- KHÔNG sao lưu file phiên đăng nhập (.playwright_*_state.json) — chứa cookie/token.
- Mỗi lần chạy tạo 1 thư mục data-YYYYMMDD-HHMMSS, giữ KEEP bản mới nhất.

Chạy tay:   python3 packages/ce_clients/backup_data.py [--dest DIR] [--keep N]
Khôi phục:  tắt web app, chép nội dung thư mục sao lưu về apps/ce_workflow_agent/.data/
"""
import argparse
import shutil
import sqlite3
import sys
from datetime import datetime
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent.parent
SRC = REPO / "apps" / "ce_workflow_agent" / ".data"
DEFAULT_DEST = Path.home() / "Documents" / "ai-suport-backups"
SQLITE_SUFFIXES = {".sqlite3", ".sqlite", ".db"}


def _backup_sqlite(src: Path, dst: Path) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(f"file:{src}?mode=ro", uri=True) as s, sqlite3.connect(dst) as d:
        s.backup(d)
    d.close()
    s.close()


def backup(dest_root: Path, keep: int) -> Path:
    if not SRC.is_dir():
        sys.exit(f"Không thấy thư mục dữ liệu: {SRC}")
    out = dest_root / f"data-{datetime.now():%Y%m%d-%H%M%S}"
    n_files = 0
    for p in sorted(SRC.rglob("*")):
        if p.is_dir() or p.name.startswith(".playwright_"):
            continue
        rel = p.relative_to(SRC)
        target = out / rel
        if p.suffix in SQLITE_SUFFIXES:
            _backup_sqlite(p, target)
        else:
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(p, target)
        n_files += 1
    # giữ KEEP bản mới nhất
    old = sorted(d for d in dest_root.glob("data-*") if d.is_dir())
    for d in old[:-keep] if keep > 0 else []:
        shutil.rmtree(d, ignore_errors=True)
    size = sum(f.stat().st_size for f in out.rglob("*") if f.is_file())
    print(f"✅ {n_files} file, {size/1024:.0f} KB → {out} (giữ {min(len(old), keep)} bản)")
    return out


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dest", type=Path, default=DEFAULT_DEST)
    ap.add_argument("--keep", type=int, default=14)
    a = ap.parse_args()
    backup(a.dest.expanduser(), a.keep)
