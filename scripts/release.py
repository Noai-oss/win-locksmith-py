"""Resolve an existing tag once, before building or publishing."""

import json
import os
import subprocess
from pathlib import Path

from scripts.upstream import ROOT, STABLE


def preflight(ref: str, tag: str, publish: bool, root: Path = ROOT) -> dict:
    selected = tag or ref.removeprefix("refs/tags/")
    if not selected.startswith("v") or not STABLE.fullmatch(selected[1:]):
        raise ValueError("Expected a tag like v0.1.3")
    source_ref = f"refs/tags/{selected}"
    if ref != source_ref and not (tag and ref == "refs/heads/main"):
        raise ValueError("Run Release from main or the selected tag")

    def git(*args):
        return subprocess.check_output(["git", *args], cwd=root, text=True).strip()

    sha = git("rev-parse", "--verify", source_ref + "^{commit}")
    if ref == source_ref and sha != git("rev-parse", "HEAD"):
        raise ValueError("Tag moved since the workflow started")
    # A manual run can start on main while the selected tag points to an older release.
    version = json.loads(git("show", f"{sha}:wheel.json"))["version"]
    if selected != f"v{version}":
        raise ValueError(f"Tag must match v{version}")
    if publish:
        git("merge-base", "--is-ancestor", sha, "refs/remotes/origin/main")
    return {
        "source_commit": sha,
        "version": version,
        "publish_requested": str(publish).lower(),
    }


def main():
    result = preflight(
        os.environ["GITHUB_REF"],
        os.environ["RELEASE_TAG"],
        os.environ["PUBLISH_REQUESTED"] == "true",
    )
    print(result)
    with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as stream:
        for name, value in result.items():
            print(f"{name}={value}", file=stream)


if __name__ == "__main__":
    main()
