import hashlib
import io
import json
import os
import struct
import tarfile
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError

from scripts import update_version, upstream


def http_error(code):
    return HTTPError("https://github.com/", code, "Release lookup", {}, None)


X64 = b"MZ" + bytes(58) + struct.pack("<I4sH", 64, b"PE\0\0", 0x8664)
ARM64 = b"MZ" + bytes(58) + struct.pack("<I4sH", 64, b"PE\0\0", 0xAA64)
SUMS = (
    f"{hashlib.sha256(ARM64).hexdigest()}  locksmith_arm64.exe\n"
    f"{hashlib.sha256(X64).hexdigest()}  locksmith_x64.exe\n"
).encode()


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
        self.original.pop("release", None)
        self.path.write_text(json.dumps(self.original))
        self.enterContext(patch.object(upstream, "CONFIG", self.path))
        self.enterContext(patch.dict(os.environ, GITHUB_OUTPUT=str(self.output)))

    def run_update(
        self, data, digest, *, version="1.0.0", sums=SUMS, x64=X64, arm64=ARM64
    ):
        row = {"vers": version, "yanked": False, "cksum": digest}
        release = f"https://github.com/wangfu91/locksmith/releases/download/v{version}"
        responses = {
            "https://index.crates.io/wi/n-/win-locksmith": json.dumps(row).encode(),
            f"https://static.crates.io/crates/win-locksmith/win-locksmith-{version}.crate": data,
            f"{release}/SHA256SUMS.txt": sums,
            f"{release}/locksmith_x64.exe": x64,
            f"{release}/locksmith_arm64.exe": arm64,
        }

        def fetch(url):
            response = responses[url]
            if isinstance(response, HTTPError):
                raise response
            return response

        with patch.object(upstream, "fetch", fetch):
            update_version.main()

    def test_verified_update(self):
        data = archive()
        digest = hashlib.sha256(data).hexdigest()
        self.run_update(data, digest)
        self.assertEqual(
            json.loads(self.path.read_text()),
            dict(
                self.original,
                version="1.0.0",
                sha256=digest,
                release={
                    "win_amd64": {
                        "asset": "locksmith_x64.exe",
                        "sha256": hashlib.sha256(X64).hexdigest(),
                    },
                    "win_arm64": {
                        "asset": "locksmith_arm64.exe",
                        "sha256": hashlib.sha256(ARM64).hexdigest(),
                    },
                },
            ),
        )
        self.assertEqual(self.output.read_text(), "version=1.0.0\n")

    def test_missing_or_incomplete_release_removes_previous_pins(self):
        data = archive()
        digest = hashlib.sha256(data).hexdigest()
        for assets in [
            {"sums": http_error(404)},
            {"sums": SUMS.splitlines()[0]},
            {"arm64": http_error(404)},
        ]:
            with self.subTest(assets=assets):
                previous = dict(
                    self.original,
                    release={
                        platform: {"asset": target.asset, "sha256": "0" * 64}
                        for platform, target in upstream.TARGETS.items()
                    },
                )
                self.path.write_text(json.dumps(previous))
                self.run_update(data, digest, **assets)
                self.assertEqual(
                    json.loads(self.path.read_text()),
                    dict(self.original, version="1.0.0", sha256=digest),
                )

    def test_release_verification_errors_do_not_fall_back(self):
        data = archive()
        digest = hashlib.sha256(data).hexdigest()
        wrong = SUMS.replace(
            hashlib.sha256(X64).hexdigest().encode(),
            hashlib.sha256(ARM64).hexdigest().encode(),
        )
        for assets, error in [
            ({"sums": http_error(503)}, HTTPError),
            ({"arm64": b"corrupt"}, ValueError),
            ({"sums": wrong, "x64": ARM64}, ValueError),
            ({"sums": b"bad  locksmith_x64.exe"}, ValueError),
        ]:
            with self.subTest(assets=assets):
                with self.assertRaises(error):
                    self.run_update(data, digest, **assets)
                self.assertEqual(json.loads(self.path.read_text()), self.original)
                self.assertFalse(self.output.exists())

    def test_integrity_failure_leaves_config_untouched(self):
        with self.assertRaisesRegex(ValueError, "SHA-256"):
            self.run_update(b"bad", "0" * 64)
        self.assertEqual(json.loads(self.path.read_text()), self.original)
        self.assertFalse(self.output.exists())

    def test_no_downgrade_or_pr(self):
        self.run_update(b"", "", version="0.8.0")
        self.assertEqual(json.loads(self.path.read_text()), self.original)
        self.assertFalse(self.output.exists())
