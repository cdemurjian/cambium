"""`.txt` deposits must be readable as tables — but only when they are tables.

The P2 acquisition work broadened DOWNLOADING to .txt/.nwk Dryad files
(fetch_dryad_files), but TABLE_EXTENSIONS was never broadened to READ them, so
artifact.py dropped every one as "not a prioritized supplemental evidence file".
Acquisition fetched them and the summarizer threw them away.

The real corpus impact is narrow but genuine — resende-2017's Pedigree_data.txt
and Phenotypic_data.txt are the study's actual phenotype data (MAI/BWD/SPY traits
plus block/spacing/age design fields), written by R's write.table: quoted fields,
SPACE delimited, CRLF line endings.

Equally important is what must NOT be promoted. Several .txt files in the staged
tree are prose or third-party junk, and turning them into "tables" would feed the
paid file-enrichment subagent noise:

  suarez-gonzalez-2016/data/Gene_sequences/text.txt   prose paragraph, no delimiter
  jordan-2017/data/population.txt                     one Arabidopsis gene ID per
                                                      line (goatools example data)

A single-column file is not a table. Sniffing must fail closed.
"""

import csv

import pytest

from harness.pipeline.artifact import summarize_table_file
from harness.pipeline.config import TABLE_EXTENSIONS


def _w(tmp_path, name, text, newline="\n"):
    p = tmp_path / name
    p.write_bytes(text.replace("\n", newline).encode("utf-8"))
    return p


def test_txt_is_a_recognised_table_extension():
    assert ".txt" in TABLE_EXTENSIONS


class TestRealWorldDelimiters:
    def test_r_write_table_quoted_space_delimited(self, tmp_path):
        """resende-2017 Phenotypic_data.txt shape: quoted headers, space sep, CRLF."""
        p = _w(
            tmp_path,
            "Phenotypic_data.txt",
            # NOTE the ragged header: 6 fields vs 7 in each data row. R's
            # write.table(row.names=TRUE) emits the row-name column with no
            # header entry. Taken verbatim in shape from the real file.
            '"id" "family" "block" "age" "MAI" "BWD"\n'
            '"1" "TPH157" 1 "F09" 3.02 46.45511\n'
            '"2" "TPH158" 1 "F09" 3.02 44.10000\n',
            newline="\r\n",
        )
        out = summarize_table_file(p)
        sheets = out["sheet_summaries"]
        assert sheets, "quoted space-delimited .txt produced no sheet summary"
        headers = sheets[0]["headers"]
        assert "MAI" in headers and "BWD" in headers, headers
        assert '"tph"' not in headers, "quotes must be stripped by the csv reader"

    def test_tab_delimited_with_comment_header(self, tmp_path):
        """guerra-2019 cytobands shape: leading '#' header, tab separated."""
        p = _w(
            tmp_path,
            "cytobands.txt",
            "#chrom\tchromStart\tchromEnd\tname\tgieStain\n"
            "chr1\t0\t8918386\tqA1\tgpos100\n"
            "chr2\t0\t5000000\tqA2\tgneg\n",
        )
        out = summarize_table_file(p)
        assert out["sheet_summaries"], "tab-delimited .txt produced no sheet summary"

    def test_comma_delimited_txt(self, tmp_path):
        p = _w(tmp_path, "runinfo.txt", "Run,ReleaseDate,spots\nSRR1,2018-06-01,1944594\nSRR2,2018-06-02,1000\n")
        out = summarize_table_file(p)
        assert out["sheet_summaries"]


class TestNonTablesAreRejected:
    def test_prose_txt_is_not_promoted_to_a_table(self, tmp_path):
        """suarez text.txt: a paragraph must not become a one-column 'table'."""
        p = _w(
            tmp_path,
            "text.txt",
            "For three candidate genes in chromosome 15 (PRR5, Potri.015G002300; "
            "TTG1, Potri.015G002600), that showed signatures of selection we "
            "resequenced a panel of individuals.\n",
        )
        assert summarize_table_file(p)["sheet_summaries"] == []

    def test_single_column_id_list_is_not_a_table(self, tmp_path):
        """jordan population.txt: 33k bare gene IDs, one per line."""
        p = _w(tmp_path, "population.txt", "".join(f"AT1G{i:05d}\n" for i in range(200)))
        assert summarize_table_file(p)["sheet_summaries"] == []

    def test_empty_txt_is_safe(self, tmp_path):
        assert summarize_table_file(_w(tmp_path, "empty.txt", ""))["sheet_summaries"] == []

    def test_rejected_txt_records_a_reason(self, tmp_path):
        p = _w(tmp_path, "text.txt", "Just one sentence of prose with no delimiter.\n")
        out = summarize_table_file(p)
        assert out.get("notes"), "a rejected .txt must say why, not vanish silently"


class TestExistingBehaviourUnchanged:
    def test_csv_still_uses_comma_not_the_sniffer(self, tmp_path):
        """A .csv with spaces inside fields must not be re-sniffed as space-delimited."""
        p = _w(tmp_path, "t.csv", "site name,latitude\nBlue Mountain,45.5\nRed Hill,44.1\n")
        headers = summarize_table_file(p)["sheet_summaries"][0]["headers"]
        assert headers[:2] == ["site name", "latitude"], headers

    def test_tsv_still_uses_tab(self, tmp_path):
        p = _w(tmp_path, "t.tsv", "a b\tc\nx y\tz\n")
        headers = summarize_table_file(p)["sheet_summaries"][0]["headers"]
        assert headers[:2] == ["a b", "c"], headers


class TestRaggedHeaderRegression:
    """R write.table(row.names=TRUE): header is exactly one field short.

    Caught only by running the sniffer against the real resende-2017 files —
    the first synthetic fixture had a matching header width and passed while
    the real files were still rejected.
    """

    def test_header_one_narrower_than_data_is_accepted(self, tmp_path):
        p = _w(tmp_path, "Pedigree_data.txt",
               '"id" "male" "female"\n"1" 1 0 0\n"2" 2 0 0\n', newline="\r\n")
        assert summarize_table_file(p)["sheet_summaries"], "R row-names table rejected"

    def test_header_two_narrower_is_still_rejected(self, tmp_path):
        p = _w(tmp_path, "weird.txt", '"a" "b"\n1 2 3 4\n5 6 7 8\n')
        assert summarize_table_file(p)["sheet_summaries"] == []

    def test_ragged_data_rows_are_rejected(self, tmp_path):
        p = _w(tmp_path, "ragged.txt", "a b c\n1 2 3\n4 5\n6 7 8 9\n")
        assert summarize_table_file(p)["sheet_summaries"] == []
