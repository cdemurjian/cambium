import pytest
from harness.pipeline import cli
from harness.pipeline.runner import Opts


def test_parse_args_rejects_only_plus_from():
    with pytest.raises(SystemExit):
        cli.parse_args(["-i", "x.pdf", "--only", "study", "--from", "ner"])


def test_parse_args_backend_mutually_exclusive():
    with pytest.raises(SystemExit):
        cli.parse_args(["-i", "x.pdf", "--claude-code", "--codex"])


def test_run_pipeline_executes_stages_in_order_and_gates_checkpoints(tmp_path):
    calls, checkpoints = [], []
    opts = Opts(backend="claude-code", use_staged_files=True, yolo=True)

    def fake_execute(stage, run_dir):
        calls.append(stage.name)
        return 0, 0.1

    def fake_confirm(label, payload, **kw):
        checkpoints.append(label)

    rc = cli.run_pipeline(opts, run_dir=tmp_path, study="s",
                          execute=fake_execute, confirm=fake_confirm)
    assert rc == 0
    assert calls == ["ingest", "artifact", "study", "obsunits",
                     "harness", "ner", "skeleton", "ner-dep", "skeleton2"]
    assert checkpoints == ["C1", "C2"]


def test_run_pipeline_aborts_on_stage_failure(tmp_path):
    opts = Opts(backend=None, use_staged_files=True, yolo=True)

    def fake_execute(stage, run_dir):
        return (1, 0.1) if stage.name == "study" else (0, 0.1)

    rc = cli.run_pipeline(opts, run_dir=tmp_path, study="s",
                          execute=fake_execute, confirm=lambda *a, **k: None)
    assert rc != 0


def test_run_pipeline_skips_done_stage_unless_force(tmp_path):
    (tmp_path / "s_llm_study.json").write_text("{}")
    opts = Opts(backend=None, use_staged_files=True, yolo=True, force=False)
    ran = []
    cli.run_pipeline(opts, run_dir=tmp_path, study="s",
                     execute=lambda st, rd: ran.append(st.name) or (0, 0.1),
                     confirm=lambda *a, **k: None)
    assert "study" not in ran


def test_run_pipeline_calls_merge_not_execute_for_merge_stage(tmp_path):
    opts = Opts(backend=None, use_staged_files=False, yolo=True)  # discovery => merge stage present
    executed, merged = [], []

    def fake_execute(stage, rd):
        executed.append(stage.name)
        return 0, 0.1

    def fake_merge(run_dir, files_root, *, stem):
        merged.append(stem)
        return {"added": 2, "skipped_duplicate": 1}

    cli.run_pipeline(opts, run_dir=tmp_path, study="s", execute=fake_execute,
                     confirm=lambda *a, **k: None, merge=fake_merge)
    assert "merge" not in executed       # merge handled by merge(), not execute()
    assert merged == ["s"]               # merge() called once with the stem


def test_from_stage_retains_its_checkpoint(tmp_path):
    opts = Opts(backend="claude-code", use_staged_files=True, start_from="harness", yolo=True)
    checkpoints = []
    cli.run_pipeline(opts, run_dir=tmp_path, study="s",
                     execute=lambda st, rd: (0, 0.1),
                     confirm=lambda label, *a, **k: checkpoints.append(label))
    assert "C2" in checkpoints   # harness keeps its C2 checkpoint even when it is the --from start stage


def test_main_slugifies_study_stem_for_merge(tmp_path, monkeypatch):
    pdf = tmp_path / "mckown_2013.pdf"
    pdf.write_text("x")
    captured = {}

    def fake_run_pipeline(opts, *, run_dir, study, execute, **kw):
        captured["study"] = study
        return 0

    monkeypatch.setattr(cli, "run_pipeline", fake_run_pipeline)
    cli.main(["-i", str(pdf), "--use-staged-files", "--yolo"])
    assert captured["study"] == "mckown-2013"   # slugified, matches the staged-files convention


def test_cli_runs_as_a_script():
    """cli.py must run directly (uv run python harness/pipeline/cli.py ...), not only
    import under pytest. As a script, sys.path[0] is harness/pipeline/ (not the repo
    root), so the harness-package imports must fall back to sibling imports."""
    import subprocess
    import sys
    from pathlib import Path

    repo = Path(__file__).resolve().parent.parent
    r = subprocess.run(
        [sys.executable, str(repo / "harness" / "pipeline" / "cli.py"), "--help"],
        capture_output=True, text=True, cwd=str(repo),
    )
    assert "ModuleNotFoundError" not in r.stderr, r.stderr
    assert r.returncode == 0, (r.returncode, r.stderr)
    assert "usage" in (r.stdout + r.stderr).lower()


# --- --until CLI wiring -------------------------------------------------------

def test_parse_args_accepts_until():
    args = cli.parse_args(["-i", "x.pdf", "--until", "artifact"])
    assert args.until == "artifact"


def test_parse_args_rejects_only_plus_until():
    """--only already runs exactly one stage; bounding it is incoherent."""
    with pytest.raises(SystemExit):
        cli.parse_args(["-i", "x.pdf", "--only", "study", "--until", "ner"])


def test_opts_from_args_threads_until_through():
    args = cli.parse_args(["-i", "x.pdf", "--claude-code", "--from", "study", "--until", "obsunits"])
    opts = cli.opts_from_args(args)
    assert opts.until == "obsunits"
    assert opts.start_from == "study"


def test_until_defaults_to_none_so_full_chain_runs():
    opts = cli.opts_from_args(cli.parse_args(["-i", "x.pdf", "--claude-code"]))
    assert opts.until is None


# --- --harness-model: vary the claude -p / codex model per run ----------------
# cli.py never forwarded a model to the harness stage (REPO_STATUS ledger #37),
# so it always used config.py's default_model. -m/--model drives the OpenAI
# stages (study/obsunits) and must NOT leak into the harness, or a model
# comparison conflates the two.

def test_parse_args_accepts_harness_model():
    args = cli.parse_args(["-i", "x", "--harness-model", "claude-opus-5"])
    assert args.harness_model == "claude-opus-5"


def test_harness_model_defaults_to_none_so_config_default_wins():
    assert cli.parse_args(["-i", "x"]).harness_model is None


def test_harness_model_is_threaded_into_opts():
    opts = cli.opts_from_args(cli.parse_args(["-i", "x", "--harness-model", "claude-sonnet-4-6"]))
    assert opts.harness_model == "claude-sonnet-4-6"


def _harness_argv(argv):
    args = cli.parse_args(argv)
    opts = cli.opts_from_args(args)
    stage = next(s for s in cli.build_stage_plan(opts) if s.name == "harness")
    from pathlib import Path
    return cli.build_argv(stage, Path("outputs/run"), Path("outputs/run"), args, opts)


def test_harness_model_reaches_the_subprocess_argv():
    argv = _harness_argv(["-i", "outputs/run", "--only", "harness", "--claude-code",
                          "--harness-model", "claude-opus-5"])
    assert "--model" in argv and argv[argv.index("--model") + 1] == "claude-opus-5"


def test_no_harness_model_means_no_model_flag_at_all():
    argv = _harness_argv(["-i", "outputs/run", "--only", "harness", "--claude-code"])
    assert "--model" not in argv, "must fall through to config.py's default_model"


def test_openai_model_flag_does_not_leak_into_the_harness():
    """-m gpt-5-mini drives study/obsunits; passing it to claude -p would be wrong."""
    argv = _harness_argv(["-i", "outputs/run", "--only", "harness", "--claude-code",
                          "-m", "gpt-5-mini"])
    assert "gpt-5-mini" not in argv
