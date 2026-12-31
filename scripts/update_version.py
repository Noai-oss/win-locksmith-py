"""Pin a stable crate and, when available, both verified release binaries."""

import json
import os
import re
import tempfile
from pathlib import Path
from urllib.error import HTTPError

from packaging.version import Version

from scripts import upstream

INDEX = "https://index.crates.io/wi/n-/win-locksmith"


def latest(index: bytes) -> dict:
    rows = (json.loads(line) for line in index.splitlines())
    stable = (
        row
        for row in rows
        if not row["yanked"] and upstream.STABLE.fullmatch(row["vers"])
    )
    return max(stable, key=lambda row: Version(row["vers"]))


def pin_release(config: dict):
    # A new version must never inherit the previous version's executables.
    config.pop("release", None)
    try:
        sums = upstream.fetch(upstream.release_url(config, "SHA256SUMS.txt"))
        hashes = {}
        for line in sums.decode("utf-8").splitlines():
            if not line.strip():
                continue
            digest, name = line.split(maxsplit=1)
            name = name.lstrip("*")
            if not re.fullmatch(r"[0-9a-fA-F]{64}", digest) or name in hashes:
                raise ValueError(f"Invalid release checksum for {name}")
            hashes[name] = digest.lower()

        pins = {}
        for platform, target in upstream.TARGETS.items():
            if target.asset not in hashes:
                return
            pins[platform] = {"asset": target.asset, "sha256": hashes[target.asset]}
        for platform, pin in pins.items():
            upstream.check_machine(upstream.release_binary(config, pin), platform)
    except HTTPError as error:
        if error.code != 404:
            raise
        return
    config["release"] = pins


def main():
    config = upstream.read_config()
    release = latest(upstream.fetch(INDEX))
    version = release["vers"]
    if Version(version) <= Version(config["version"]):
        print(f"Already current at {config['version']}")
        return

    updated = dict(config, version=version, sha256=release["cksum"])
    with tempfile.TemporaryDirectory() as temp:
        upstream.source(updated, Path(temp))
    pin_release(updated)
    upstream.CONFIG.write_text(
        json.dumps(updated, indent=2) + "\n", encoding="utf-8", newline="\n"
    )
    mode = "GitHub release" if "release" in updated else "source build"
    print(f"Updated {config['version']} to {version} ({mode})")
    if output := os.environ.get("GITHUB_OUTPUT"):
        with open(output, "a", encoding="utf-8") as stream:
            print(f"version={version}", file=stream)


if __name__ == "__main__":
    main()
