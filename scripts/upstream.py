"""Fetch the pinned win-locksmith crate and optional release binaries."""

import hashlib
import json
import re
import struct
import tarfile
import tomllib
from io import BytesIO
from pathlib import Path
from typing import NamedTuple
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[1]
CONFIG = ROOT / "wheel.json"
STABLE = re.compile(r"(?:0|[1-9][0-9]*)(?:\.(?:0|[1-9][0-9]*)){2}")


class Target(NamedTuple):
    triple: str
    machine: int
    asset: str


TARGETS = {
    "win_amd64": Target("x86_64-pc-windows-msvc", 0x8664, "locksmith_x64.exe"),
    "win_arm64": Target("aarch64-pc-windows-msvc", 0xAA64, "locksmith_arm64.exe"),
}


def fetch(url: str) -> bytes:
    with urlopen(url, timeout=60) as response:
        return response.read()


def verified(url: str, sha256: str) -> bytes:
    data = fetch(url)
    if hashlib.sha256(data).hexdigest() != sha256:
        raise ValueError(f"SHA-256 mismatch for {url}")
    return data


def release_url(config: dict, asset: str) -> str:
    return f"{config['homepage']}/releases/download/v{config['version']}/{asset}"


def check_machine(data: bytes, platform: str):
    # At offset 0x3C, e_lfanew points to the PE signature just before the machine ID.
    offset = struct.unpack_from("<I", data, 0x3C)[0]
    signature, machine = struct.unpack_from("<4sH", data, offset)
    if (
        data[:2] != b"MZ"
        or signature != b"PE\0\0"
        or machine != TARGETS[platform].machine
    ):
        raise ValueError(f"Expected a {platform} executable, got machine {machine:#x}")


def release_binary(config: dict, pin: dict) -> bytes:
    return verified(release_url(config, pin["asset"]), pin["sha256"])


def source(config: dict, dest: Path) -> Path:
    version = config["version"]
    if not STABLE.fullmatch(version):
        raise ValueError(f"Expected a stable crate version, got {version!r}")
    name = f"win-locksmith-{version}"
    data = verified(
        f"https://static.crates.io/crates/win-locksmith/{name}.crate", config["sha256"]
    )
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
    config = json.loads(CONFIG.read_text("utf-8"))
    if "release" in config:
        pins = config["release"]
        if not isinstance(pins, dict) or pins.keys() != TARGETS.keys():
            raise ValueError("Expected release assets for both Windows platforms")
        for platform, pin in pins.items():
            if pin["asset"] != TARGETS[platform].asset:
                raise ValueError(f"Unexpected release asset for {platform}")
    return config
