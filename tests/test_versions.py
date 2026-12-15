"""The version is written in three places; they must agree."""

import json
import os
import re
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def read(*parts):
    with open(os.path.join(ROOT, *parts), encoding="utf-8") as handle:
        return handle.read()


class Versions(unittest.TestCase):
    def setUp(self):
        self.meta = json.loads(read("version.json"))
        self.shortcut = read("src", "UMDL.cherri")
        self.helper = read("src", "umdl.py")

    def test_shortcut_version(self):
        found = re.search(r'^@umdlVersion = "([^"]+)"', self.shortcut, flags=re.M).group(1)
        self.assertEqual(found, self.meta["shortcut"])

    def test_the_shortcut_carries_the_stamp_of_this_helper(self):
        # Run "make stamp" after changing src/umdl.py.
        import hashlib
        stamp = hashlib.sha256(self.helper.encode("utf-8")).hexdigest()[:8]
        self.assertEqual(re.search(r'^@helperStamp = "([^"]*)"', self.shortcut, flags=re.M).group(1), stamp)

    def test_helper_version(self):
        found = re.search(r'^HELPER_VERSION = "([^"]+)"', self.helper, flags=re.M).group(1)
        self.assertEqual(found, self.meta["helper"])

    def test_protocol(self):
        shortcut = re.search(r'^@protocol = "(\d+)"', self.shortcut, flags=re.M).group(1)
        helper = re.search(r"^PROTOCOL = (\d+)", self.helper, flags=re.M).group(1)
        self.assertEqual(int(shortcut), self.meta["protocol"])
        self.assertEqual(int(helper), self.meta["protocol"])

    def test_repository_is_named_consistently(self):
        repo = re.search(r'^REPO = "([^"]+)"', self.helper, flags=re.M).group(1)
        # Shortcut and helper fetch from one branch: the one version.json names.
        branch = self.meta.get("branch", "main")
        self.assertEqual(re.search(r'^BRANCH = "([^"]+)"', self.helper, flags=re.M).group(1), branch)
        self.assertIn("raw.githubusercontent.com/%s/%s/src/umdl.py" % (repo, branch), self.shortcut)
        self.assertIn("raw.githubusercontent.com/%s/%s/version.json" % (repo, branch), self.shortcut)
        other = "v2" if branch == "main" else "main"
        self.assertNotIn("%s/%s/" % (repo, other), self.shortcut)
        self.assertIn(repo, self.meta["url"])


class PlaygroundCopy(unittest.TestCase):
    def test_single_file_source_is_current(self):
        import sys
        sys.path.insert(0, os.path.join(ROOT, "tools"))
        import make_playground
        expected, count = make_playground.render()
        self.assertGreater(count, 0)
        self.assertEqual(read("playground", "UMDL.cherri"), expected,
                         "run `make playground` and commit the result")


if __name__ == "__main__":
    unittest.main()
