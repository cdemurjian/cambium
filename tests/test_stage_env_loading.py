"""Importing a pipeline stage must make .env credentials visible.

cli.py runs each stage as its own subprocess (harness/pipeline/cli.py), so a stage
only sees what its own process loaded. The failure mode is silent: skeleton.py
guards its LLM residual OV matcher on OPENAI_API_KEY, found nothing, printed
"[align] OPENAI_API_KEY not set; skipping LLM residual matcher", and shipped a
degraded alignment on every run.

config.py compounds it by reading every credential at module import time
(UNPAYWALL_EMAIL, WILEY_TDM_TOKEN, SPRINGER_OA_KEY, ELSEVIER_API_KEY,
DRYAD_TOKEN/CLIENT_ID/CLIENT_SECRET). Any importer that has not already loaded
.env binds those module-level constants to None for the life of the process —
ingest.py works only because load_dotenv() happens to run before it imports
artifact/config.

These tests assert the *behavior* (the credential is readable after import),
not which file calls load_dotenv, so the fix is free to live in one place.
"""

import os
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]

# Stages that read credentials, directly or via config.py's import-time reads.
CREDENTIAL_STAGES = ["skeleton", "artifact", "config", "ingest", "llm"]


def _run_importing(module: str, cwd: Path, snippet: str) -> str:
    """Import a pipeline module in a clean subprocess and run `snippet`.

    The child gets an environment scrubbed of the credentials under test, so a
    pass can only come from .env being loaded — never from the parent shell.
    """
    env = {
        k: v
        for k, v in os.environ.items()
        if k not in {"OPENAI_API_KEY", "DRYAD_TOKEN", "UNPAYWALL_EMAIL"}
    }
    env["PYTHONPATH"] = str(REPO_ROOT)
    code = textwrap.dedent(
        f"""
        import os
        import harness.pipeline.{module}  # noqa: F401
        {snippet}
        """
    )
    proc = subprocess.run(
        [sys.executable, "-c", code],
        cwd=str(cwd),
        env=env,
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert proc.returncode == 0, f"import of {module} failed:\n{proc.stderr}"
    return proc.stdout.strip().splitlines()[-1] if proc.stdout.strip() else ""


@pytest.fixture
def env_dir(tmp_path: Path) -> Path:
    """A directory holding a .env, standing in for the repo root at runtime."""
    (tmp_path / ".env").write_text(
        "OPENAI_API_KEY=sk-test-sentinel\nDRYAD_TOKEN=dryad-test-sentinel\n",
        encoding="utf-8",
    )
    return tmp_path


@pytest.mark.parametrize("module", CREDENTIAL_STAGES)
def test_importing_stage_makes_dotenv_credentials_visible(module: str, env_dir: Path):
    out = _run_importing(
        module, env_dir, "print(os.environ.get('OPENAI_API_KEY'))"
    )
    assert out == "sk-test-sentinel", (
        f"after `import harness.pipeline.{module}`, OPENAI_API_KEY from .env is "
        f"not visible (got {out!r}). This stage runs as its own subprocess, so it "
        f"will silently degrade — e.g. skeleton.py skips the LLM residual OV matcher."
    )


def test_config_credential_constants_are_bound_after_dotenv_load(env_dir: Path):
    """config.py reads credentials at import time — they must not bind to None."""
    out = _run_importing(
        "config",
        env_dir,
        "print(harness.pipeline.config.DRYAD_TOKEN)",
    )
    assert out == "dryad-test-sentinel", (
        f"config.DRYAD_TOKEN bound to {out!r} instead of the .env value. config.py "
        f"reads credentials at module scope, so .env must be loaded before those "
        f"lines execute — not by whichever module happens to import it first."
    )


def test_scrubbed_env_really_is_scrubbed(tmp_path: Path):
    """Guard against a vacuous pass: with no .env present, the key must be absent."""
    out = _run_importing(
        "config", tmp_path, "print(os.environ.get('OPENAI_API_KEY'))"
    )
    assert out == "None", (
        f"expected no OPENAI_API_KEY with no .env on disk, got {out!r} — the "
        f"subprocess is inheriting it, so the other tests here prove nothing."
    )
