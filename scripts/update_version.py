"""Check crates.io and update both fields only after validating the source."""

import json
import os
import tempfile
from pathlib import Path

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
    upstream.CONFIG.write_text(
        json.dumps(updated, indent=2) + "\n", encoding="utf-8", newline="\n"
    )
    print(f"Updated {config['version']} to {version}")
    if output := os.environ.get("GITHUB_OUTPUT"):
        with open(output, "a", encoding="utf-8") as stream:
            print(f"version={version}", file=stream)


if __name__ == "__main__":
    main()
