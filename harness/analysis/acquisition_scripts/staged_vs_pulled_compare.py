"""Staged-ground-truth vs auto-pulled comparison (P2/P3 re-run).

Matches by normalized basename (compression suffixes stripped) + archive peek
(zip/tar + bare gz/bz2), so a Dryad MASTER_REPORT.txt.gz download counts against
the staged MASTER_REPORT.txt.
"""
import json, glob, os, re, zipfile, tarfile, gzip, bz2, io
from pathlib import Path
from urllib.parse import unquote

BATCH = "outputs/p2_compare"
PAPERS = ["bezemer-2016","evans-2014","geraldes-2011","geraldes-2013","geraldes-2014",
          "geraldes-2015","gonzalez-2016","guerra-2019","jordan-2017","mckown-2013",
          "mckown-2017","mckown-2018","mostert-o-neill-2020","nagle-2023-regeneration",
          "nagle-2023-rooting","resende-2017","shu-2024","suarez-gonzalez-2016"]

def norm(name):
    n = unquote(str(name)).split("?")[0]
    n = os.path.basename(n).lower().strip()
    for suf in (".gz", ".bz2"):
        if n.endswith(suf):
            n = n[: -len(suf)]
    return n

def archive_member_basenames(path, depth=0):
    out = set()
    try:
        if zipfile.is_zipfile(path):
            with zipfile.ZipFile(path) as zf:
                for nm in zf.namelist():
                    if nm.endswith("/"): continue
                    out.add(norm(nm))
                    if depth < 2 and nm.lower().endswith((".zip",".tar.gz",".tgz",".tar.bz2")):
                        try:
                            tmp = Path("/tmp/_cmp_nested.bin"); tmp.write_bytes(zf.read(nm))
                            out |= archive_member_basenames(str(tmp), depth+1)
                        except Exception: pass
        elif tarfile.is_tarfile(path):
            with tarfile.open(path, "r:*") as tf:
                for m in tf.getmembers():
                    if m.isfile(): out.add(norm(m.name))
        else:
            # bare gz/bz2 single stream → inner name is the file name minus suffix
            low = path.lower()
            if low.endswith(".gz") or low.endswith(".bz2"):
                out.add(norm(path))
    except Exception:
        pass
    return out

print(f"{'paper':26} {'staged':>6} {'matched':>7} {'via-arc':>7} {'MISSED':>6}   missed")
print("-"*118)
tot_s = tot_m = tot_a = tot_x = 0
for stem in PAPERS:
    d = f"input_pdfs/files/{stem}"
    relevant = [p for p in Path(d).rglob("*") if p.is_file() and p.parent.name in ("data","supplemental")]
    ij = glob.glob(f"{BATCH}/{stem}/*_ingest.json")
    pulled, arc = set(), set()
    if ij:
        dd = json.load(open(ij[0]))
        for x in dd.get("files",{}).get("downloaded_files",[]) or []:
            lp, su = x.get("local_path"), x.get("source_url")
            if lp: pulled.add(norm(lp))
            if su: pulled.add(norm(su))
            if lp and Path(lp).exists() and (x.get("archive_kind") or Path(lp).suffix.lower() in (".zip",".gz",".bz2",".tar",".tgz")):
                arc |= archive_member_basenames(lp)
    matched = viaarc = 0; missed = []
    for p in relevant:
        nm = norm(p.name)
        if nm in pulled: matched += 1
        elif nm in arc: viaarc += 1
        else: missed.append(p.parent.name+"/"+p.name)
    tot_s += len(relevant); tot_m += matched; tot_a += viaarc; tot_x += len(missed)
    print(f"{stem:26} {len(relevant):>6} {matched:>7} {viaarc:>7} {len(missed):>6}   {('; '.join(missed))[:54]}")
print("-"*118)
rec = tot_m + tot_a
print(f"{'TOTAL':26} {tot_s:>6} {tot_m:>7} {tot_a:>7} {tot_x:>6}")
print(f"\nRecovered (direct+archive): {rec}/{tot_s} = {100*rec//max(tot_s,1)}%   (baseline was 31/90 = 34%)")
