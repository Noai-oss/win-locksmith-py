"""Build Windows CLI wheels from the verified crates.io source."""

import argparse
import json
import os
import struct
import subprocess
import tempfile
from pathlib import Path

from wheel.wheelfile import WheelFile

from scripts.upstream import ROOT, read_config, source

TARGETS = {
    "win_amd64": ("x86_64-pc-windows-msvc", 0x8664),
    "win_arm64": ("aarch64-pc-windows-msvc", 0xAA64),
}


def check_machine(data: bytes, platform: str):
    # At offset 0x3C, e_lfanew points to the PE signature just before the machine ID.
    offset = struct.unpack_from("<I", data, 0x3C)[0]
    signature, machine = struct.unpack_from("<4sH", data, offset)
    if data[:2] != b"MZ" or signature != b"PE\0\0" or machine != TARGETS[platform][1]:
        raise ValueError(f"Expected a {platform} executable, got machine {machine:#x}")


def notices(crate: Path, target: str) -> bytes:
    metadata = subprocess.check_output(
        [
            "cargo",
            "metadata",
            "--locked",
            "--format-version",
            "1",
            "--filter-platform",
            target,
        ],
        cwd=crate,
    )
    parts = []
    for package in json.loads(metadata)["packages"]:
        if package["source"] is None:
            continue
        name, version = package["name"], package["version"]
        directory = Path(package["manifest_path"]).parent
        files = sorted(
            p
            for p in directory.iterdir()
            if p.name.lower().startswith(("license", "notice"))
        )
        if not files:
            raise ValueError(f"Review missing notices for {name}")
        parts.append(
            f"{name} {version} ({package['license']})\nhttps://crates.io/crates/{name}/{version}\n"
        )
        parts.extend(p.read_text("utf-8") for p in files)
    return "\n".join(parts).encode()


def package(
    config: dict, platform: str, exe: Path, crate: Path, third_party: bytes, out: Path
) -> Path:
    binary = exe.read_bytes()
    check_machine(binary, platform)
    base = f"{config['name'].replace('-', '_')}-{config['version']}"
    tag = f"py3-none-{platform}"
    licenses = {
        "LICENSE": (crate / "LICENSE").read_bytes(),
        "PACKAGING-LICENSE": (ROOT / "LICENSE").read_bytes(),
        "THIRD_PARTY_NOTICES": third_party,
    }
    headers = [
        "Metadata-Version: 2.4",
        f"Name: {config['name']}",
        f"Version: {config['version']}",
        f"Summary: {config['description']}",
        f"Home-page: {config['homepage']}",
        f"License-Expression: {config['license']}",
        *(f"License-File: {name}" for name in licenses),
        "Description-Content-Type: text/markdown",
    ]
    metadata = "\n".join(headers) + "\n\n" + (ROOT / "README.md").read_text("utf-8")
    out.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=out) as temp:
        path = Path(temp) / f"{base}-{tag}.whl"
        with WheelFile(path, "w") as wheel:
            info = wheel.dist_info_path
            # Installers copy .data/scripts entries to Scripts, so the CLI needs no wrapper.
            wheel.writestr(f"{base}.data/scripts/locksmith.exe", binary)
            wheel.writestr(
                f"{info}/WHEEL",
                f"Wheel-Version: 1.0\nGenerator: {config['name']}\nRoot-Is-Purelib: false\nTag: {tag}\n",
            )
            wheel.writestr(f"{info}/METADATA", metadata)
            wheel.write(crate / "README.md", f"{info}/upstream/README.md")
            for name, data in licenses.items():
                wheel.writestr(f"{info}/licenses/{name}", data)
        return path.replace(out / path.name)


def compile_cli(crate: Path, target: str) -> Path:
    target_dir = ROOT / "build" / "target"
    subprocess.run(
        ["cargo", "build", "--locked", "--release", "--target", target],
        cwd=crate,
        check=True,
        env={
            **os.environ,
            "CARGO_TARGET_DIR": str(target_dir),
            "RUSTFLAGS": "-C target-feature=+crt-static",
        },
    )
    return target_dir / target / "release" / "locksmith.exe"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--target", choices=TARGETS)
    parser.add_argument("--output-dir", type=Path, default=ROOT / "dist")
    args = parser.parse_args()
    config = read_config()
    with tempfile.TemporaryDirectory() as temp:
        crate = source(config, Path(temp))
        for platform in [args.target] if args.target else TARGETS:
            target, _ = TARGETS[platform]
            exe = compile_cli(crate, target)
            licenses = notices(crate, target)
            wheel = package(config, platform, exe, crate, licenses, args.output_dir)
            print(wheel)


if __name__ == "__main__":
    main()
