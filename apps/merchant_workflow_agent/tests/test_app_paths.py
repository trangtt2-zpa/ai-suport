import unittest
from pathlib import Path

from app_paths import APP_DIR, REPO_ROOT


class TestAppPaths(unittest.TestCase):
    def test_app_dir_contains_app_py(self):
        self.assertTrue((APP_DIR / "app_paths.py").exists())

    def test_repo_root_contains_packages_dir(self):
        self.assertTrue((REPO_ROOT / "packages" / "ce_clients").is_dir())

    def test_repo_root_is_two_levels_up(self):
        self.assertEqual(REPO_ROOT, APP_DIR.parent.parent)


if __name__ == "__main__":
    unittest.main()
