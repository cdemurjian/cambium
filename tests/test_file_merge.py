from harness.pipeline.file_merge import merge_run_files


def test_merge_copies_new_and_skips_sha_duplicates(tmp_path):
    run_dir = tmp_path / "run"; (run_dir / "files" / "data").mkdir(parents=True)
    (run_dir / "files" / "data" / "new.csv").write_text("payload-A")
    (run_dir / "files" / "data" / "dup.csv").write_text("same-bytes")

    files_root = tmp_path / "staged"
    stem_dir = files_root / "jordan-2017" / "data"; stem_dir.mkdir(parents=True)
    (stem_dir / "already.csv").write_text("same-bytes")     # sha-equal to dup.csv

    result = merge_run_files(run_dir, files_root, stem="jordan-2017")

    assert (files_root / "jordan-2017" / "data" / "new.csv").read_text() == "payload-A"
    assert result["added"] == 1
    assert result["skipped_duplicate"] == 1


def test_merge_never_overwrites_existing_curated_file(tmp_path):
    run_dir = tmp_path / "run"; (run_dir / "files" / "data").mkdir(parents=True)
    (run_dir / "files" / "data" / "x.csv").write_text("NEW")
    files_root = tmp_path / "staged"
    dest = files_root / "s" / "data"; dest.mkdir(parents=True)
    (dest / "x.csv").write_text("CURATED")

    merge_run_files(run_dir, files_root, stem="s")
    assert (dest / "x.csv").read_text() == "CURATED"
    assert (dest / "x_1.csv").read_text() == "NEW"


def test_merge_dry_run_writes_nothing(tmp_path):
    run_dir = tmp_path / "run"; (run_dir / "files" / "data").mkdir(parents=True)
    (run_dir / "files" / "data" / "n.csv").write_text("z")
    files_root = tmp_path / "staged"
    result = merge_run_files(run_dir, files_root, stem="s", dry=True)
    assert result["added"] == 1
    assert not (files_root / "s").exists()
