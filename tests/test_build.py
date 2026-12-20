import hashlib
import io
import struct
import tarfile
import tempfile
import unittest
from email.parser import BytesParser
from pathlib import Path
from unittest.mock import patch

from wheel.wheelfile import WheelFile

import build
from scripts import upstream


class BuildTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.config = upstream.read_config()

    def test_both_wheels_install_the_matching_executable_and_licenses(self):
        (self.root / "LICENSE").write_bytes(b"MIT notice")
        (self.root / "README.md").write_bytes(b"upstream")
        exe = self.root / "locksmith.exe"
        for platform, machine in [
            ("win_amd64", b"\x64\x86"),
            ("win_arm64", b"\x64\xaa"),
        ]:
            with self.subTest(platform=platform):
                binary = b"MZ" + bytes(58) + struct.pack("<I", 64) + b"PE\0\0" + machine
                exe.write_bytes(binary)
                path = build.package(
                    self.config, platform, exe, self.root, b"notices", self.root
                )
                base = f"win_locksmith_py-{self.config['version']}"
                self.assertEqual(path.name, f"{base}-py3-none-{platform}.whl")
                with WheelFile(path) as wheel:
                    self.assertIsNone(wheel.testzip())
                    self.assertEqual(
                        wheel.read(f"{base}.data/scripts/locksmith.exe"), binary
                    )
                    info = f"{base}.dist-info"
                    self.assertIn(
                        f"Tag: py3-none-{platform}",
                        wheel.read(f"{info}/WHEEL").decode(),
                    )
                    meta = BytesParser().parsebytes(wheel.read(f"{info}/METADATA"))
                    self.assertEqual(meta["Name"], "win-locksmith-py")
                    self.assertEqual(meta["Version"], self.config["version"])
                    self.assertEqual(
                        meta.get_all("License-File"),
                        ["LICENSE", "PACKAGING-LICENSE", "THIRD_PARTY_NOTICES"],
                    )
                    self.assertEqual(
                        wheel.read(f"{info}/licenses/LICENSE"), b"MIT notice"
                    )
                    self.assertEqual(
                        wheel.read(f"{info}/licenses/THIRD_PARTY_NOTICES"), b"notices"
                    )
                    self.assertIn("# win-locksmith-py", meta.get_payload())

    def test_cross_label_is_rejected(self):
        x64 = b"MZ" + bytes(58) + struct.pack("<I", 64) + b"PE\0\0\x64\x86"
        with self.assertRaisesRegex(ValueError, "win_arm64"):
            build.check_machine(x64, "win_arm64")

    def test_bad_digest_is_rejected_before_extraction(self):
        with (
            patch.object(upstream, "fetch", return_value=b"corrupt"),
            self.assertRaisesRegex(ValueError, "SHA-256"),
        ):
            upstream.source(self.config, self.root)

    def test_parent_path_is_rejected(self):
        stream = io.BytesIO()
        with tarfile.open(fileobj=stream, mode="w:gz") as tar:
            tar.addfile(tarfile.TarInfo("../outside"))
        data = stream.getvalue()
        with (
            patch.object(upstream, "fetch", return_value=data),
            self.assertRaises(tarfile.OutsideDestinationError),
        ):
            upstream.source(
                dict(self.config, sha256=hashlib.sha256(data).hexdigest()), self.root
            )
