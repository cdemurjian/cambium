#!/usr/bin/env python3
"""cli.py — Repo-root wrapper for the canonical pipeline runner."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent
PIPELINE_CLI = REPO_ROOT / "harness" / "pipeline" / "cli.py"


def main() -> None:
    if not PIPELINE_CLI.exists():
        raise SystemExit(f"Pipeline CLI not found: {PIPELINE_CLI}")
    cmd = ["uv", "run", "python", str(PIPELINE_CLI), *sys.argv[1:]]
    raise SystemExit(subprocess.run(cmd, cwd=REPO_ROOT).returncode)


if __name__ == "__main__":
    main()
