# win-locksmith-py

[![PyPI version](https://img.shields.io/pypi/v/win-locksmith-py.svg)](https://pypi.org/project/win-locksmith-py/) [![Monthly downloads](https://img.shields.io/pypi/dm/win-locksmith-py)](https://pypistats.org/packages/win-locksmith-py)

[Locksmith](https://github.com/wangfu91/locksmith) finds Windows processes holding a file or using a directory. This unofficial distribution packages the [upstream Windows executables](https://github.com/wangfu91/locksmith/releases) when a verified pair is available. Otherwise it builds both from the published [win-locksmith crate](https://crates.io/crates/win-locksmith). The wheel installs `locksmith.exe` directly. No Rust toolchain is needed to use it.

## Install on Windows

Install Locksmith with uv using a native x64 or ARM64 Python environment.

```powershell
uv tool install win-locksmith-py
locksmith --help
locksmith "C:\path with spaces\example.txt"
```

To upgrade, run `uv tool upgrade win-locksmith-py`.

Locksmith can only report processes it can inspect. Empty results do not guarantee that a path is free. See the [upstream documentation](https://github.com/wangfu91/locksmith#usage) for options and exit codes.

## Packaging

[Build and release guide](https://github.com/Noai-oss/win-locksmith-py/blob/main/CONTRIBUTING.md) · [Packaging source](https://github.com/Noai-oss/win-locksmith-py)

The packaging code uses Apache-2.0. Each wheel includes Locksmith's MIT license, upstream README, packaging license and dependency notices. The notices link to the corresponding crate sources, including the unmodified MPL-2.0 dependency `colored`.
