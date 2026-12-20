import os
import re
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


class VersionTests(unittest.TestCase):
    def test_version_matches_the_changelog(self):
        with open(os.path.join(ROOT, "VERSION")) as f:
            version = f.read().strip()
        self.assertRegex(version, r"^\d+\.\d+\.\d+$")
        with open(os.path.join(ROOT, "CHANGELOG.md"), encoding="utf-8") as f:
            top = re.search(r"^## (\d+\.\d+\.\d+)", f.read(), re.M)
        self.assertEqual(top.group(1), version, "VERSION and the newest CHANGELOG entry differ")

    def test_label(self):
        import tars_start
        self.assertEqual(tars_start.version_label("abcdef123456", ROOT), f"{tars_start.version_name(ROOT)} (abcdef1)")
