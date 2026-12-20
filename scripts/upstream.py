"""Resolve and verify immutable win-locksmith source packages."""

import hashlib
import json
import re
import tarfile
import tomllib
from io import BytesIO
from pathlib import Path
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[1]
CONFIG = ROOT / "wheel.json"
STABLE = re.compile(r"(?:0|[1-9][0-9]*)(?:\.(?:0|[1-9][0-9]*)){2}")


def fetch(url: str) -> bytes:
    with urlopen(url, timeout=60) as response:
        return response.read()


def source(config: dict, dest: Path) -> Path:
    version = config["version"]
    if not STABLE.fullmatch(version):
        raise ValueError(f"Expected a stable crate version, got {version!r}")
    name = f"win-locksmith-{version}"
    data = fetch(f"https://static.crates.io/crates/win-locksmith/{name}.crate")
    if hashlib.sha256(data).hexdigest() != config["sha256"]:
        raise ValueError(f"SHA-256 mismatch for {name}")
    with tarfile.open(fileobj=BytesIO(data), mode="r:gz") as archive:
        if any(not (item.isfile() or item.isdir()) for item in archive):
            raise ValueError("Unexpected link or special file in crate")
        archive.extractall(dest, filter="data")
    root = dest / name
    package = tomllib.loads((root / "Cargo.toml").read_text("utf-8"))["package"]
    expected = {
        "name": "win-locksmith",
        "version": version,
        "repository": config["homepage"],
        "license": "MIT",
    }
    if any(package.get(k) != v for k, v in expected.items()):
        raise ValueError("Check upstream identity, version and license")
    for path in ("Cargo.lock", "LICENSE", "README.md"):
        if not (root / path).is_file():
            raise ValueError(f"Missing {path} in {name}")
    return root


def read_config() -> dict:
    return json.loads(CONFIG.read_text("utf-8"))
