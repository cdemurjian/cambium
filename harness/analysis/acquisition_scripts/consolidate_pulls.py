"""Consolidate all auto-pulled unique files from our run dirs into input_pdfs/files/.

- Dedupe by sha256 across every run.
- Add-only: never overwrite existing curated files; skip content already staged.
- Main papers → input_pdfs/files/<paper>/<category>/
- Gold papers  → input_pdfs/files/gold_standard/<name>/<category>/
"""
import json, glob, os, re, shutil, hashlib
from pathlib import Path
from collections import defaultdict

DRY = os.environ.get("DRY") == "1"
FILES_ROOT = Path("input_pdfs/files")

def canon(run):
    if run == "nagle-regen":
        return ("nagle-2023-regeneration", False)
    if run.startswith("gold_"):
        return (run[len("gold_"):], True)
    return (run, False)

def clean_name(name):
    # Keep names as-is; the cross-run "shortest name wins" pick already prefers
    # the clobber-free version when a clean run downloaded the same file. (Avoid
    # stripping a legitimately-numbered name like table_1.csv.)
    return name

def cat_subdir(category):
    c = (category or "").lower()
    if c in ("data", "supplemental", "publisher"):
        return c
    return "data"

def sha_file(p):
    h = hashlib.sha256()
    with open(p, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()

run_dirs = [d for d in glob.glob("outputs/*/")
            if any(k in os.path.basename(d.rstrip("/")) for k in
                   ("batch","compare","verify","spot","dryad_test","reingest"))]

# paper(target_dir) -> sha -> best (name, category, src_path, size)
papers = defaultdict(dict)
for rd in run_dirs:
    for ij in glob.glob(f"{rd}*/*_ingest.json"):
        run = os.path.basename(os.path.dirname(ij))
        name_, is_gold = canon(run)
        target = FILES_ROOT / "gold_standard" / name_ if is_gold else FILES_ROOT / name_
        d = json.load(open(ij))
        for x in d.get("files", {}).get("downloaded_files", []) or []:
            sha, lp = x.get("sha256"), x.get("local_path")
            if not sha or not lp or not Path(lp).exists():
                continue
            cand = (clean_name(Path(lp).name), cat_subdir(x.get("category")), lp, x.get("size_bytes") or 0)
            prev = papers[str(target)].get(sha)
            # prefer the cleaner (shorter, suffix-free) filename
            if prev is None or len(cand[0]) < len(prev[0]):
                papers[str(target)][sha] = cand

# Existing staged shas per target dir (skip content already present)
added = defaultdict(int); skipped = defaultdict(int); bytes_added = 0
for target_str, byhash in sorted(papers.items()):
    target = Path(target_str)
    existing = {}
    if target.exists():
        for p in target.rglob("*"):
            if p.is_file():
                try: existing[sha_file(p)] = p
                except OSError: pass
    for sha, (name, sub, src, size) in byhash.items():
        if sha in existing:
            skipped[target_str] += 1
            continue
        dest_dir = target / sub
        dest = dest_dir / name
        # avoid clobbering a different-content file of the same name
        n = 1
        while dest.exists() and sha_file(dest) != sha:
            dest = dest_dir / f"{Path(name).stem}__{n}{Path(name).suffix}"
            n += 1
        if dest.exists():
            skipped[target_str] += 1
            continue
        if not DRY:
            dest_dir.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dest)
        added[target_str] += 1
        bytes_added += size

print(f"{'target (input_pdfs/files/...)':46} {'added':>5} {'skip':>5}")
print("-"*60)
ta = ts = 0
for target_str in sorted(papers):
    a, s = added[target_str], skipped[target_str]
    ta += a; ts += s
    rel = target_str.replace("input_pdfs/files/", "")
    print(f"{rel:46} {a:>5} {s:>5}")
print("-"*60)
print(f"{'TOTAL':46} {ta:>5} {ts:>5}")
print(f"\n{'DRY-RUN — nothing written.' if DRY else 'Copied'} {ta} new unique files (~{bytes_added//(1024*1024)} MB); {ts} skipped (already staged).")
