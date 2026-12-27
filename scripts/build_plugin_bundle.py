#!/usr/bin/env python3
"""Copy the part of ``src/cassette`` that the MCP server needs into ``plugins/cassette/cassette/``.

Why: the plugin has to run from its own folder with a locked environment (see ``plugins/cassette/README.md``), and the
``cassette-bio`` package is not on PyPI yet, so the server's own source ships inside the plugin, next to ``server.py``.
Only the modules the MCP server imports are copied (no command line, no benchmark code), plus ``_bundled_version.py`` so
provenance manifests record the right version.

    python scripts/build_plugin_bundle.py          # rewrite the copy
    python scripts/build_plugin_bundle.py --check  # exit 1 if the copy is out of date (CI runs this as a test)

The locked dependencies are separate: edit ``plugins/cassette/pyproject.toml`` and run ``uv lock`` in ``plugins/cassette``.
Once ``cassette-bio`` is on PyPI, delete the copy, depend on ``cassette-bio==<version>`` in that pyproject and relock; see
CONTRIBUTING.md.
"""

from __future__ import annotations

import argparse
import shutil
import sys
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "src" / "cassette"
DEST = ROOT / "plugins" / "cassette" / "cassette"
MODULES = ["__init__", "_name", "compare", "export", "io", "mcp_server", "provenance", "schema", "splits", "storage", "validate"]


def expected_files() -> dict[str, str]:
    version = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]["version"]
    files = {f"{m}.py": (SRC / f"{m}.py").read_text() for m in MODULES}
    files["_bundled_version.py"] = (
        '"""Written by scripts/build_plugin_bundle.py; do not edit."""\n\n' f'VERSION = "{version}"\n'
    )
    return files


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--check", action="store_true", help="only check that the bundled copy is up to date")
    args = parser.parse_args()
    files = expected_files()
    if args.check:
        have = {p.name: p.read_text() for p in DEST.glob("*.py")} if DEST.is_dir() else {}
        stale = sorted(n for n in files if have.get(n) != files[n]) + sorted(n for n in have if n not in files)
        if stale:
            print(f"plugins/cassette/cassette is out of date ({', '.join(stale)}); run scripts/build_plugin_bundle.py", file=sys.stderr)
            return 1
        print("plugin bundle is up to date")
        return 0
    if DEST.exists():
        shutil.rmtree(DEST)
    DEST.mkdir(parents=True)
    for name, text in files.items():
        (DEST / name).write_text(text)
    print(f"wrote {len(files)} files to {DEST.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
