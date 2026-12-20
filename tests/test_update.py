import hashlib
import io
import json
import os
import tarfile
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts import update_version, upstream


def archive():
    files = {
        "Cargo.toml": b'[package]\nname="win-locksmith"\nversion="1.0.0"\nlicense="MIT"\nrepository="https://github.com/wangfu91/locksmith"',
        "README.md": b"docs",
        "Cargo.lock": b"lock",
        "LICENSE": b"license",
    }
    stream = io.BytesIO()
    with tarfile.open(fileobj=stream, mode="w:gz") as tar:
        for name, data in files.items():
            item = tarfile.TarInfo(f"win-locksmith-1.0.0/{name}")
            item.size = len(data)
            tar.addfile(item, io.BytesIO(data))
    return stream.getvalue()


class UpdateTests(unittest.TestCase):
    def test_latest_stable_ignores_yanked_and_prerelease(self):
        rows = [
            {"vers": v, "yanked": y}
            for v, y in [
                ("1.10.0", False),
                ("1.9.0", False),
                ("2.0.0", True),
                ("3.0.0-beta.1", False),
            ]
        ]
        index = "\n".join(map(json.dumps, rows)).encode()
        self.assertEqual(update_version.latest(index)["vers"], "1.10.0")

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "wheel.json"
        self.output = self.path.with_suffix(".out")
        self.original = dict(upstream.read_config(), version="0.9.0")
        self.path.write_text(json.dumps(self.original))
        self.enterContext(patch.object(upstream, "CONFIG", self.path))
        self.enterContext(patch.dict(os.environ, GITHUB_OUTPUT=str(self.output)))

    def run_update(self, data, digest, version="1.0.0"):
        row = {"vers": version, "yanked": False, "cksum": digest}
        with patch.object(
            upstream, "fetch", side_effect=[json.dumps(row).encode(), data]
        ):
            update_version.main()

    def test_verified_update(self):
        data = archive()
        digest = hashlib.sha256(data).hexdigest()
        self.run_update(data, digest)
        self.assertEqual(
            json.loads(self.path.read_text()),
            dict(self.original, version="1.0.0", sha256=digest),
        )
        self.assertEqual(self.output.read_text(), "version=1.0.0\n")

    def test_integrity_failure_leaves_config_untouched(self):
        with self.assertRaisesRegex(ValueError, "SHA-256"):
            self.run_update(b"bad", "0" * 64)
        self.assertEqual(json.loads(self.path.read_text()), self.original)
        self.assertFalse(self.output.exists())

    def test_no_downgrade_or_pr(self):
        self.run_update(b"", "", "0.8.0")
        self.assertEqual(json.loads(self.path.read_text()), self.original)
        self.assertFalse(self.output.exists())
