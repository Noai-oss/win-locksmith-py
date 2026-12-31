"""Package pinned upstream binaries or compile Locksmith from the pinned crate."""

import argparse
import json
import os
import subprocess
import tempfile
from pathlib import Path

from wheel.wheelfile import WheelFile

from scripts import upstream
from scripts.upstream import ROOT, TARGETS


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
    config: dict,
    platform: str,
    binary: bytes,
    crate: Path,
    third_party: bytes,
    out: Path,
) -> Path:
    upstream.check_machine(binary, platform)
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


def compile_cli(crate: Path, target: str) -> bytes:
    # Upstream build.rs caches an absolute path to this extraction's Windows manifest.
    target_dir = crate.parent / "target"
    subprocess.run(
        [
            "cargo",
            "build",
            "--locked",
            "--release",
            "--target",
            target,
            "--bin",
            "locksmith",
        ],
        cwd=crate,
        check=True,
        env={
            **os.environ,
            "CARGO_TARGET_DIR": str(target_dir),
            "RUSTFLAGS": "-C target-feature=+crt-static",
        },
    )
    return (target_dir / target / "release" / "locksmith.exe").read_bytes()


def executable(config: dict, crate: Path, platform: str) -> bytes:
    if "release" not in config:
        return compile_cli(crate, TARGETS[platform].triple)
    pin = config["release"][platform]
    print(f"Using pinned release asset {pin['asset']}")
    return upstream.release_binary(config, pin)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--target", choices=TARGETS)
    parser.add_argument("--output-dir", type=Path, default=ROOT / "dist")
    args = parser.parse_args()
    config = upstream.read_config()
    with tempfile.TemporaryDirectory() as temp:
        crate = upstream.source(config, Path(temp))
        for platform in [args.target] if args.target else TARGETS:
            binary = executable(config, crate, platform)
            licenses = notices(crate, TARGETS[platform].triple)
            wheel = package(config, platform, binary, crate, licenses, args.output_dir)
            print(wheel)


if __name__ == "__main__":
    main()
