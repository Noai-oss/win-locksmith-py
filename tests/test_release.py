import json
import subprocess
import tempfile
import unittest
from pathlib import Path

from scripts.release import preflight


class ReleaseTests(unittest.TestCase):
    def git(self, *args):
        return subprocess.check_output(
            [
                "git",
                "-c",
                "user.name=Test",
                "-c",
                "user.email=test@example.org",
                "-c",
                "commit.gpgsign=false",
                "-c",
                "tag.gpgsign=false",
                *args,
            ],
            cwd=self.root,
            text=True,
        ).strip()

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.git("init", "-q", "-b", "main")
        (self.root / "wheel.json").write_text(json.dumps({"version": "1.2.3"}))
        self.git("add", "wheel.json")
        self.git("commit", "-qm", ":white_check_mark: test: create fixture")
        self.git("update-ref", "refs/remotes/origin/main", "HEAD")
        self.git("tag", "-a", "v1.2.3", "-m", "release")

    def test_tag_push_resolves_annotated_tag(self):
        result = preflight("refs/tags/v1.2.3", "", True, self.root)
        self.assertEqual(result["source_commit"], self.git("rev-parse", "HEAD"))
        self.assertEqual(result["publish_requested"], "true")

    def test_manual_validation_uses_tagged_config(self):
        sha = self.git("rev-parse", "HEAD")
        (self.root / "wheel.json").write_text('{"version":"2.0.0"}')
        self.git("commit", "-qam", ":arrow_up: deps: bump fixture")
        result = preflight("refs/heads/main", "v1.2.3", False, self.root)
        self.assertEqual(
            result,
            {"source_commit": sha, "version": "1.2.3", "publish_requested": "false"},
        )
        with self.assertRaisesRegex(ValueError, "moved"):
            preflight("refs/tags/v1.2.3", "", True, self.root)

    def test_unmerged_tag_cannot_publish(self):
        self.git("commit", "--allow-empty", "-qm", ":white_check_mark: test: unmerged")
        self.git("tag", "-f", "v1.2.3")
        with self.assertRaises(subprocess.CalledProcessError):
            preflight("refs/heads/main", "v1.2.3", True, self.root)

    def test_mismatched_and_invalid_tags(self):
        self.git("tag", "v1.2.4")
        for tag in ["v1.2.4", "v1.2.3^", "v01.2.3", "main", ""]:
            with self.subTest(tag=tag), self.assertRaises(ValueError):
                preflight("refs/heads/main", tag, False, self.root)

    def test_other_branches_cannot_publish(self):
        with self.assertRaisesRegex(ValueError, "main"):
            preflight("refs/heads/feature", "v1.2.3", True, self.root)
