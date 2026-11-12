import unittest
from pathlib import Path

APP_DIR = Path(__file__).resolve().parent.parent


class DataTestLinkBankTemplateTest(unittest.TestCase):
    def test_link_bank_form_present_with_required_fields(self):
        template = (APP_DIR / "templates" / "data_test.html").read_text(encoding="utf-8")
        self.assertIn('action="/data-test/link-bank"', template)
        self.assertIn('name="user_id"', template)
        self.assertIn('name="phone_number"', template)
        self.assertIn('name="identity_number"', template)
        self.assertIn('name="bank"', template)
        self.assertIn('value="VIETIN_CARD"', template)
        self.assertIn('value="TCB_VISA_INTERNATIONAL_CARD"', template)


if __name__ == "__main__":
    unittest.main()
