import hashlib
import io
import json
import struct
import tarfile
import tempfile
import unittest
from email.parser import BytesParser
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError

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
        for platform, machine in [
            ("win_amd64", b"\x64\x86"),
            ("win_arm64", b"\x64\xaa"),
        ]:
            with self.subTest(platform=platform):
                binary = b"MZ" + bytes(58) + struct.pack("<I", 64) + b"PE\0\0" + machine
                path = build.package(
                    self.config, platform, binary, self.root, b"notices", self.root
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
            upstream.check_machine(x64, "win_arm64")

    def test_build_uses_only_the_pinned_input(self):
        binary = b"pinned executable"
        self.config["release"] = {
            platform: {
                "asset": target.asset,
                "sha256": hashlib.sha256(binary).hexdigest(),
            }
            for platform, target in upstream.TARGETS.items()
        }
        with (
            patch.object(upstream, "fetch", return_value=binary) as fetch,
            patch.object(build, "compile_cli", return_value=b"compiled") as compile_cli,
        ):
            self.assertEqual(
                build.executable(self.config, self.root, "win_amd64"), binary
            )
            compile_cli.assert_not_called()
            fetch.assert_called_once_with(
                f"https://github.com/wangfu91/locksmith/releases/download/v{self.config['version']}/locksmith_x64.exe"
            )
            fetch.return_value = b"changed"
            with self.assertRaisesRegex(ValueError, "SHA-256"):
                build.executable(self.config, self.root, "win_amd64")
            fetch.side_effect = HTTPError("https://github.com/", 404, "Gone", {}, None)
            with self.assertRaises(HTTPError):
                build.executable(self.config, self.root, "win_amd64")
            compile_cli.assert_not_called()

            fetch.reset_mock()
            del self.config["release"]
            self.assertEqual(
                build.executable(self.config, self.root, "win_amd64"), b"compiled"
            )
            compile_cli.assert_called_once_with(self.root, "x86_64-pc-windows-msvc")
            fetch.assert_not_called()

    def test_cargo_output_lives_with_the_extracted_manifest(self):
        target = "aarch64-pc-windows-msvc"
        crate = self.root / "crate"
        output = self.root / "target" / target / "release"
        output.mkdir(parents=True)
        (output / "locksmith.exe").write_bytes(b"compiled")
        with patch("build.subprocess.run") as run:
            self.assertEqual(build.compile_cli(crate, target), b"compiled")
        self.assertEqual(
            run.call_args.kwargs["env"]["CARGO_TARGET_DIR"], str(self.root / "target")
        )

    def test_partial_release_is_not_a_source_build(self):
        path = self.root / "wheel.json"
        path.write_text(json.dumps(dict(self.config, release={"win_amd64": {}})))
        with (
            patch.object(upstream, "CONFIG", path),
            self.assertRaisesRegex(ValueError, "both Windows platforms"),
        ):
            upstream.read_config()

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
