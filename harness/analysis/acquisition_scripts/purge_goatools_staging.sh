#!/usr/bin/env bash
# Remove goatools' bundled Arabidopsis demo data from jordan-2017's staged tree.
#
# These files were pulled on 2026-05-31 by GitHub data/ recursion (fixed in
# github_contents_classification, which is now default-deny for code repos). The
# code fix does not clean what is already staged, and the staged tree feeds every
# --use-staged-files run: they became 310 of the 338 analytical_summaries rows in
# a Eucalyptus microcarpa study.
#
# Safe to re-run. Verifies content before deleting.
#
# Round 1 fix: the original check only inspected line 1, which is blind to a
# file like association.txt that is alphabetically sorted (gene symbols such
# as "18S RRNA" sort before "AT1G..." loci, so line 1 never shows an AGI ID
# even though 93.8% of the file's 34,284 lines do). is_goatools_contamination()
# now samples lines spread evenly across the WHOLE file (not just the head)
# and applies one explainable rule: a file qualifies as goatools contamination
# if a clear majority (>50%) of the sampled lines open with an Arabidopsis AGI
# locus tag (AT<digit>G<digits>), OR every sampled line carries a GO: term and
# the file contains no Eucalyptus/study identifier anywhere (EWN, VMJ,
# Emicrocarpa, Eucalyptus). A file that clears neither bar is left in place
# with an "inspect manually" message — the fail-safe direction is unchanged,
# and only the same three named files are ever considered for deletion by
# content, never "anything in this directory".
set -euo pipefail

STAGE="input_pdfs/files/jordan-2017/data"
[[ -d "$STAGE" ]] || { echo "no staged tree at $STAGE — nothing to do"; exit 0; }

is_goatools_contamination() {
  local p="$1"
  local total sample_n step sample sample_count agi_count go_count

  total=$(wc -l < "$p")
  (( total > 0 )) || return 1

  # Sample ~500 lines spread evenly across the whole file (step = total /
  # 500), so a sorted file's tail is covered too, not just its head.
  sample_n=500
  step=$(( total / sample_n ))
  (( step < 1 )) && step=1

  sample=$(awk -v s="$step" 'NR % s == 0' "$p")
  sample_count=$(printf '%s\n' "$sample" | grep -c . || true)
  (( sample_count > 0 )) || return 1

  agi_count=$(printf '%s\n' "$sample" | grep -cE '^AT[0-9]G[0-9]+' || true)
  go_count=$(printf '%s\n' "$sample" | grep -cE 'GO:[0-9]+' || true)

  # Rule A: a clear majority of sampled lines open with an AGI locus tag.
  if (( agi_count * 2 > sample_count )); then
    return 0
  fi

  # Rule B: every sampled line carries a GO: term, and the file mentions no
  # Eucalyptus/study identifier anywhere (i.e. it's a generic GO-association
  # dump, not this study's own data).
  if (( go_count == sample_count )) && ! grep -qiE 'EWN|VMJ|Emicrocarpa|Eucalyptus' "$p"; then
    return 0
  fi

  return 1
}

for f in association.txt study.txt population.txt; do
  p="$STAGE/$f"
  [[ -f "$p" ]] || continue
  if is_goatools_contamination "$p"; then
    echo "removing $p (sampled majority-AGI or all-GO/no-study-id — goatools demo data)"
    rm -f "$p"
  else
    echo "KEEPING $p — does not look like goatools data; inspect manually"
  fi
done

if [[ -f "$STAGE/goatools.html" ]]; then
  echo "removing $STAGE/goatools.html (goatools landing page)"
  rm -f "$STAGE/goatools.html"
fi

echo "done. remaining:"
ls -la "$STAGE"
