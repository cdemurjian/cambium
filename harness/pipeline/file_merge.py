from __future__ import annotations

import hashlib
import shutil
from pathlib import Path

# The only category subdirectories the staged loaders read (ingest.py:230).
# Anything else written here is copied in and then never read again.
CANONICAL_CATEGORIES = ("data", "supplemental", "publisher")


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def merge_run_files(run_dir: Path, files_root: Path, *, stem: str, dry: bool = False) -> dict:
    """Add-only, sha256-deduped merge of a single run's pulled files
    (run_dir/files/<category>/...) into files_root/<stem>/<category>/...

    - Skips a source whose content (sha256) already exists anywhere under the dest stem.
    - Never overwrites an existing curated file; de-collides name -> name_1, name_2, ...
    Returns {'added': int, 'skipped_duplicate': int}.
    """
    run_dir, files_root = Path(run_dir), Path(files_root)
    src_root = run_dir / "files"
    dest_stem = files_root / stem
    added = skipped = 0

    existing_shas = {
        _sha256(p) for p in dest_stem.rglob("*") if p.is_file()
    } if dest_stem.exists() else set()

    for src in sorted(src_root.rglob("*")) if src_root.is_dir() else []:
        if not src.is_file():
            continue
        sha = _sha256(src)
        if sha in existing_shas:
            skipped += 1
            continue
        # Take the TOP-LEVEL directory under files/ as the category, not the
        # immediate parent: an extracted-archive subdir (files/data/foo_extracted/)
        # would otherwise become its own pseudo-category, and the staged loaders
        # only read CANONICAL_CATEGORIES (ingest.py:230) — so those files would be
        # copied in and then silently never read again.
        rel_parts = src.relative_to(src_root).parts
        top = rel_parts[0] if len(rel_parts) > 1 else None
        category = top if top in CANONICAL_CATEGORIES else "data"
        dest_dir = dest_stem / category
        target = dest_dir / src.name
        i = 1
        while target.exists():
            target = dest_dir / f"{src.stem}_{i}{src.suffix}"
            i += 1
        added += 1
        existing_shas.add(sha)
        if not dry:
            dest_dir.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, target)
    return {"added": added, "skipped_duplicate": skipped}
