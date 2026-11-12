import os
import re
import sys
import unittest
from pathlib import Path

APP_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(APP_DIR))
os.environ.setdefault("WEB_PASSWORD", "test-password")
os.environ.setdefault("WEB_SECRET_KEY", "test-secret-key")

import app as webapp  # noqa: E402


def _visible_nav():
    t = (APP_DIR / "templates" / "base.html").read_text(encoding="utf-8")
    nav = t[t.index('<nav class="sidenav">'):t.index("</nav>")]
    return nav[:nav.index("{% if false %}")]  # bỏ nhóm Reference đang ẩn


def _groups(nav):
    """[(nhãn nhóm, [href...])] theo đúng thứ tự trong sidebar."""
    out = []
    for block in nav.split('<div class="sidenav-group">')[1:]:
        m = re.search(r'<span class="sidenav-label">\s*([^<]+?)\s*(?:<|$)', block)
        out.append((m.group(1).strip() if m else None, re.findall(r'<a href="([^"]+)"', block)))
    return out


class SidebarMenuTest(unittest.TestCase):
    def test_groups_by_value_in_order(self):
        self.assertEqual(_groups(_visible_nav()), [
            ("🤖 Trợ lý AI", ["/kb", "/test-design", "/quality-time-machine"]),
            ("🔁 Regression CS Tool", ["/features/user-query", "/features/tpe-transaction",
                                      "/features/outapp-ticket", "/features/freeze-balance",
                                      "/features/money-recovery"]),
            ("📱 In-app", ["/features/submit-ticket", "/features/chatbot", "/features/livechat"]),
            ("🧰 Công cụ test", ["/data-test", "/tools/locator-canary", "/tc-requests"]),
            ("🔗 Tích hợp", ["/", "/jira"]),
            (None, ["/notes"]),
        ])

    def test_every_main_feature_linked_once(self):
        nav = _visible_nav()
        for slug in webapp.MAIN_FEATURES:
            self.assertEqual(nav.count(f'href="/features/{slug}"'), 1, slug)

    def test_outapp_ticket_single_name(self):
        feat = webapp.MAIN_FEATURES["outapp-ticket"]
        self.assertEqual((feat["title"], feat["alias"]), ("Quản lý chứng từ", "Out-App Ticket"))
        self.assertIn(">Quản lý chứng từ</a>", _visible_nav())
        for rel in ("docs/features/outapp_ticket.md", "docs/features/test_design/outapp_ticket.md"):
            first = (APP_DIR / rel).read_text(encoding="utf-8").split("\n", 1)[0]
            self.assertTrue(first.startswith("# Quản lý chứng từ (Out-App Ticket)"), rel)
        t = (APP_DIR / "templates" / "feature_detail.html").read_text(encoding="utf-8")
        self.assertIn("{% if feature.alias %}", t)


if __name__ == "__main__":
    unittest.main()
