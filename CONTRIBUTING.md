# Build and release

## Build on Windows

Install uv, Rust stable for MSVC, Visual Studio C++ build tools for x64 and ARM64, and the Windows SDK. From the repository root on Windows x64, run

```powershell
rustup target add x86_64-pc-windows-msvc aarch64-pc-windows-msvc
uv sync --locked
uv run --locked python build.py
uv run --locked twine check --strict dist/*.whl
uv run --locked python -m scripts.smoke "dist/*-win_amd64.whl"
```

By default the builder emits both wheels to `dist/`. Select one with `--target win_arm64` or `--target win_amd64`. Use `--output-dir PATH` for a clean release directory. On an ARM64 host use a native ARM64 Python and pass `"dist/*-win_arm64.whl"` to the smoke script.

The crate version and SHA-256 in `wheel.json` identify the source. Each build verifies the archive before unpacking, checks its manifest, compiles with the upstream Cargo.lock and static CRT, checks the PE architecture and writes the executable, metadata, documentation and notices in one pass. WheelFile generates RECORD. Build dependencies are locked in `uv.lock`. Python 3.12 is used for packaging only.

## Checks

```powershell
uv run --locked ruff check .
uv run --locked ruff format --check .
uv run --locked python -m unittest discover -s tests -v
```

[CI](.github/workflows/ci.yml) runs on PRs, main pushes and release calls. It builds both wheels on Windows x64, runs Twine and uploads one artifact. Windows x64 and Windows ARM64 runners each install the matching wheel from that artifact. Require the **CI result** check on main. The ARM64 job requires access to the GitHub-hosted `windows-11-arm` runner.

The default smoke check installs one wheel offline in a temporary environment, compares the installed executable with the wheel and verifies help and missing-path handling. It does not scan running processes.

To also check file detection, run

```powershell
uv run --locked python -m scripts.smoke "dist/*-win_amd64.whl" --scan
```

Both CI runners require `--scan`. This check opens a temporary file and expects the CLI to report the holder's PID within 60 seconds. A host handle can block the upstream scan. If the installation check passed first, compare the scan with the unpackaged executable on the same host. A timeout fails the scan. Neither check uses `--kill`.

## Update upstream

[Update](.github/workflows/update.yml) runs Fridays at 06:17 UTC or manually. It checks the crates.io sparse index for the newest non-yanked stable three-part version, preflights its source package, then opens or updates the `update-upstream-version` PR against main. It never merges or tags. Enable **Allow GitHub Actions to create and approve pull requests** under Settings → Actions → General. Approve PR workflow execution if prompted. Review changes in the crate, dependencies, license expression and notices before merging. For the same check locally run `uv run --locked python -m scripts.update_version`.

## Publish to PyPI

1. Use `main` as the default branch. Create the GitHub environment `pypi`. Limit deployment to trusted branches and tags such as branch `main` and tags `v*`. Protect release tags and consider required reviewers.
2. Add a [PyPI Trusted Publisher](https://docs.pypi.org/trusted-publishers/adding-a-publisher/) for **win-locksmith-py**. Use a pending publisher for the first release. Enter the actual GitHub owner (expected `Noai-oss`), repository `win-locksmith-py`, workflow filename `release.yml` and environment `pypi`. No PyPI token is needed.
3. Review and merge the change into main. Pushing a tag named exactly `v<version>` matching that commit's wheel.json **publishes automatically**. For example, for version 0.1.3 use `git tag v0.1.3` on the reviewed commit and `git push origin refs/tags/v0.1.3`. A push to main alone only runs CI.
4. For an existing tag, run **Actions → Release → Run workflow** from main. Enter the tag and leave **publish** unchecked to validate only. Checking it requests publication. The workflow does not create the tag.

[Release](.github/workflows/release.yml) resolves the tag to a commit and requires main ancestry before publishing. Only the publish job requests an OIDC token. It downloads the exact validated artifact by ID and uses `uv publish --trusted-publishing always`. If an upload partially succeeds, rerun failed jobs in the original run while the artifact is available. Rebuilding may change the wheel bytes.

## Licenses

Preserve the upstream MIT license, this repository's Apache-2.0 license and the dependency notices in each wheel.
