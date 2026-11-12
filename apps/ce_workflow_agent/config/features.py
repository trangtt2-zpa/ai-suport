"""Main Feature: thư mục tài liệu và danh sách tính năng (slug -> file .md)."""
from pathlib import Path
from app_paths import APP_DIR as BASE_DIR


FEATURE_DOCS_DIR = BASE_DIR / "docs" / "features"

MAIN_FEATURES = {
    "outapp-ticket": {
        "title": "Quản lý chứng từ",
        # Tên gọi khác trong code/tài liệu/regression — hiện cạnh tiêu đề trang để người xem nối được 2 tên.
        "alias": "Out-App Ticket",
        "query": "Out-App Ticket ticket ngoài ứng dụng owl-out-app-ticket xác minh danh tính",
        "doc_path": str(FEATURE_DOCS_DIR / "outapp_ticket.md"),
    },
    "freeze-balance": {
        "title": "Phong tỏa số dư",
        "query": "Phong tỏa số dư freeze balance owl-freeze-balance blockade",
        "doc_path": str(FEATURE_DOCS_DIR / "freeze_balance.md"),
    },
    "money-recovery": {
        "title": "Thu hồi tiền",
        "query": "Thu hồi tiền cxm-transaction regain money hoàn tiền",
        "doc_path": str(FEATURE_DOCS_DIR / "money_recovery.md"),
    },
    "user-query": {
        "title": "Thông tin tài khoản",
        "query": "Truy vấn thông tin user profile tài khoản owl-user-profile cxm-user-profile",
        "doc_path": str(FEATURE_DOCS_DIR / "user_query.md"),
    },
    "tpe-transaction": {
        "title": "Thông tin giao dịch",
        "query": "TPE Transaction Processing Engine lịch sử giao dịch thông tin giao dịch",
        "doc_path": str(FEATURE_DOCS_DIR / "tpe_transaction.md"),
    },
    "submit-ticket": {
        "title": "Submit ticket",
        "query": "In-App Ticket inapp-ticket inapp-support tạo ticket hỗ trợ trong app",
        "doc_path": str(FEATURE_DOCS_DIR / "submit_ticket.md"),
    },
    "chatbot": {
        "title": "Chatbot",
        "query": "Chatbot Toro chat-assistant key-response AI assistant",
        "doc_path": str(FEATURE_DOCS_DIR / "chatbot.md"),
    },
    "livechat": {
        "title": "Livechat",
        "query": "Live chat FreshChat hàng đợi agent live chat",
        "doc_path": str(FEATURE_DOCS_DIR / "livechat.md"),
    },
}
