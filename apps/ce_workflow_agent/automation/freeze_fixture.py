"""Dữ liệu test của regression Phong toả số dư (TC-FB) — phần chung (tạo user, sinh file chứng
từ) đã tách sang test_fixture.py để Thu hồi tiền (TC-MR) dùng lại. File này giữ các tên cũ cho
regression_freeze.py và test, cùng instance `fixture` riêng của Phong toả (user dùng chung của
Phong toả không lẫn với Thu hồi)."""

from automation.test_fixture import (  # noqa: F401 — re-export tên cũ
    DOC_FORMATS, FILES_DIR, JPEG_SOURCE, PDF_SIZES, PIN, REGISTER_ATTEMPTS, FixtureError,
    UserFixture, doc_files, invalid_files, png_files, sized_pdf,
)

FreezeFixture = UserFixture

fixture = FreezeFixture()
