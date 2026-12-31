"""Check a local Windows wheel in a clean environment."""

import argparse
import glob
import os
import subprocess
import tempfile
import venv
from email.parser import BytesParser
from pathlib import Path
from zipfile import ZipFile


def check_install(wheel: Path, exe: Path):
    with ZipFile(wheel) as archive:
        names = archive.namelist()
        [member] = [n for n in names if n.endswith(".data/scripts/locksmith.exe")]
        [metadata] = [n for n in names if n.endswith(".dist-info/METADATA")]
        if exe.read_bytes() != archive.read(member):
            raise RuntimeError("Installed locksmith.exe differs from the wheel")
        version = BytesParser().parsebytes(archive.read(metadata))["Version"]

    expected = f"locksmith {version}"
    actual = subprocess.check_output([exe, "--version"], text=True, timeout=20).strip()
    if actual != expected:
        raise RuntimeError(f"Expected {expected!r}, got {actual!r}")

    help_text = subprocess.check_output([exe, "--help"], timeout=20)
    if b"--help" not in help_text or b"<PATH>" not in help_text:
        raise RuntimeError(f"Unexpected help output: {help_text!r}")

    missing = exe.parent / "missing file.txt"
    result = subprocess.run(
        [exe, missing], check=False, capture_output=True, timeout=20
    )
    if result.returncode != 1 or b"missing file.txt" not in result.stderr:
        raise RuntimeError(f"Unexpected missing-path result: {result!r}")
    print(f"Installation and CLI checks passed for {wheel.name}", flush=True)


def check_scan(exe: Path, path: Path):
    # An unrelated handle can block the upstream scan even when installation succeeded.
    with path.open("wb"):
        output = subprocess.check_output([exe, path], timeout=60)
    if f"pid: {os.getpid()}".encode() not in output.splitlines():
        raise RuntimeError(f"Missing holder PID {os.getpid()} in {output!r}")
    print("Found the test process holding the file.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("wheel", help="Local path or glob matching exactly one wheel")
    parser.add_argument(
        "--scan", action="store_true", help="Also scan the host for an open test file"
    )
    args = parser.parse_args()
    paths = glob.glob(args.wheel)
    if len(paths) != 1:
        parser.error(f"Expected one wheel for {args.wheel!r}, found {len(paths)}")
    wheel = Path(paths[0]).resolve()
    with tempfile.TemporaryDirectory() as temp:
        root = Path(temp)
        venv.create(root, with_pip=True)
        scripts = root / "Scripts"
        pip = [scripts / "python.exe", "-m", "pip"]
        subprocess.run([*pip, "install", "--no-index", "--no-deps", wheel], check=True)
        exe = scripts / "locksmith.exe"
        check_install(wheel, exe)
        if args.scan:
            check_scan(exe, root / "held file.txt")


if __name__ == "__main__":
    main()
