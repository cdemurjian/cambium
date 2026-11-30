from __future__ import annotations

import os
import re
from pathlib import Path

from dotenv import load_dotenv

# Load .env here, before the credential constants below are read at import time.
# Every stage runs as its own subprocess (see harness/pipeline/cli.py) and every
# stage imports this module, so this is the one place that guarantees .env is
# loaded no matter which entry point started the process. Doing it per-stage is
# order-dependent and was already wrong: skeleton.py and artifact.py never
# called it, so skeleton.py silently skipped its LLM residual OV matcher.
load_dotenv()


PIPELINE_DIR = Path(__file__).resolve().parent
CODE_DIR = PIPELINE_DIR.parent
REPO_ROOT = CODE_DIR.parent
RESOURCES_DIR = CODE_DIR / "resources"
PROMPTS_DIR = RESOURCES_DIR / "prompts"
ONTOLOGIES_DIR = RESOURCES_DIR / "ontologies"
SKILLS_DIR = CODE_DIR / "skills"

MIAPPE_TSV_PATH = RESOURCES_DIR / "MIAPPE_Checklist_Data_Model.tsv"
MIAPPE_JSON_PATH = RESOURCES_DIR / "miappe_fields.json"
# llm_api_prompt.md is the active study-stage prompt (merged study + obsunit
# narrative content). The legacy paths below are kept on disk for history but
# are NOT referenced from the active code path; do not point STAGE2_PROMPT_PATH
# back at them without explicit reason.
STAGE2_PROMPT_PATH = PROMPTS_DIR / "llm_api_prompt.md"
OBSUNIT_PROMPT_PATH = PROMPTS_DIR / "obsunit_samples_prompt.txt"  # used by --task obsunits

DEFAULT_STUDY_MODEL = "gpt-5-mini"
DEFAULT_OBSUNIT_MODEL = "gpt-4.1"
DEFAULT_FILE_EVIDENCE_MODEL = "gpt-4.1"

MAX_LLM_PROMPT_TOKENS = 25000
MAX_OBSUNIT_PROMPT_TOKENS = 25000
MAX_FILE_EVIDENCE_PROMPT_TOKENS = 25000

STUDY_STAGES = {"study"}

# ---------------------------------------------------------------------------
# Harness command configs — used by llm_harness.py to build subprocess calls.
# Each entry fully describes how to invoke that harness executable.
# ---------------------------------------------------------------------------

HARNESS_CONFIGS = {
    "claude-code": {
        "executable": "claude",
        "subcommand": [],
        "prompt_flag": "-p",
        "model_flag": "--model",
        # Sonnet 5 — successor to the sonnet-4-6 this defaulted to; near-Opus on
        # agentic work at Sonnet cost, 1M context. Introductory pricing ($2/$10
        # per MTok vs $3/$15) runs through 2026-08-31. Use --model claude-opus-5
        # ($5/$25) for spot-check comparison runs.
        "default_model": "claude-sonnet-5",
        "extra_flags": [
            "--allowedTools", "Read,Write,Edit,Bash",
            "--output-format", "stream-json",
            "--verbose",
            # --effort controls extended thinking depth: low | medium | high | xhigh | max
            "--effort", "medium",
        ],
    },
    "codex": {
        "executable": "codex",
        "subcommand": ["exec"],
        "prompt_flag": None,
        "model_flag": "-m",
        # gpt-5.4 is the standard reasoning model; gpt-5.4-mini for faster/cheaper runs
        # Note: reasoning effort level is not exposed as a Codex CLI flag — it is
        # model-default only. Use gpt-5.4 for standard thinking, gpt-5.5 for max.
        "default_model": "gpt-5.4",
        "extra_flags": [
            "--full-auto",
            "--json",
        ],
    },
}

DEFAULT_HARNESS = "claude-code"

SUPPORTED_EXTENSIONS = {"pdf", "doc", "docx", "txt", "text"}

SECTIONS_LIST = [
    "Title",
    "Abstract",
    "Summary",
    "Introduction",
    "Background",
    "Materials and Methods",
    "Methods",
    "Experimental Procedures",
    "Study Design",
    "Results",
    "Findings",
    "Observations",
    "Data Analysis",
    "Experimental Results",
    "Discussion",
    "Analysis and Discussion",
    "Results and Discussion",
    "Conclusion",
    "Conclusions",
    "Data Availability",
    "Acknowledgements",
    "References",
    "Supporting Information",
    "FullText",
]

SECTION_ALIASES = {
    "Materials & Methods": "Materials and Methods",
    "Experimental Methods": "Materials and Methods",
    "M&M": "Materials and Methods",
    "Methods and Materials": "Materials and Methods",
    "Intro": "Introduction",
    "Background Information": "Background",
    "Results and Discussion": "Discussion",
    "Concluding Remarks": "Conclusions",
    "Data Availability Statement": "Data Availability",
    "Data availability": "Data Availability",
    "Availability of data and materials": "Data Availability",
    "Data and code availability": "Data Availability",
    "Accession codes": "Data Availability",
    "Accession numbers": "Data Availability",
}

BIOSAMPLE_SECTIONS = [
    "Materials and Methods",
    "Methods",
    "Study Design",
    "Experimental Procedures",
    "Results",
    "Discussion",
    "Findings",
    "Observations",
    "Data Analysis",
    "Experimental Results",
    "Supporting Information",
]

FUZZY_THRESHOLD = 80
HEADER_REGEX = re.compile(r"^(\d+(?:\.\d+)*\s*[|.]?\s*)?([A-Za-z][A-Za-z0-9\s,&()\/:-]{3,})$")

DOI_PATTERN = re.compile(r"(10\.\d{4,9}/[-._;()/:A-Za-z0-9]+)")
URL_PATTERN = re.compile(r"https?://[^\s)]+", re.IGNORECASE)
HTML_TAG_PATTERN = re.compile(r"<[^>]+>")
HREF_PATTERN = re.compile(r"""href=["']([^"'#]+)["']""", re.IGNORECASE)
ANCHOR_TAG_PATTERN = re.compile(
    r"""<a\b[^>]*href=["']([^"'#]+)["'][^>]*>(.*?)</a>""",
    re.IGNORECASE | re.DOTALL,
)
FIGURE_CAPTION_PATTERN = re.compile(
    r"^(Supplementary\s+Figure|Figure|Fig\.)\s*([A-Za-z0-9]+(?:[-–]\d+)*)?\s*[:.\-]?\s*(.*)$",
    re.IGNORECASE,
)

UNPAYWALL_EMAIL = os.getenv("UNPAYWALL_EMAIL", "metadata@treegenes.org")
# P3 credentialed publisher access — env-gated, never committed. Absent ⇒ the
# relevant adapter is a graceful no-op and gated content routes to manual-pull.
WILEY_TDM_TOKEN = os.getenv("WILEY_TDM_CLIENT_TOKEN")
SPRINGER_OA_KEY = os.getenv("SPRINGER_OA_KEY")
ELSEVIER_API_KEY = os.getenv("ELSEVIER_API_KEY")
# Dryad's v2 API gates file downloads behind a bearer token
# ({"error":"Unauthorized, must have current bearer token"}) — the API path is
# NOT AWS-WAF-walled (the website /downloads/file_stream/ route is). Discovery/
# listing is open. Provide either a pre-minted DRYAD_TOKEN, or DRYAD_CLIENT_ID +
# DRYAD_CLIENT_SECRET (free Dryad API registration) to auto-mint via OAuth
# client-credentials. Absent ⇒ Dryad files route to manual-pull.
DRYAD_TOKEN = os.getenv("DRYAD_TOKEN")
DRYAD_CLIENT_ID = os.getenv("DRYAD_CLIENT_ID")
DRYAD_CLIENT_SECRET = os.getenv("DRYAD_CLIENT_SECRET")
REPO_PATTERNS = [
    ("Dryad", "data_archive", r"(?:doi\.org/|doi:)\s*(10\.5061/dryad\.[A-Za-z0-9]+)"),
    ("Dryad", "data_archive", r"\b(dryad\.[A-Za-z0-9]{6,})\b"),
    ("Figshare", "data_archive", r"(figshare\.com/(?:articles|collections)/[^\s\"<>]+)"),
    ("Figshare", "data_archive", r"(?:doi\.org/|doi:)\s*(10\.6084/m9\.figshare\.[0-9]+)"),
    ("Zenodo", "data_archive", r"zenodo\.org/(?:record|badge/doi)/([0-9]+)"),
    ("Zenodo", "data_archive", r"(?:doi\.org/|doi:)\s*(10\.5281/zenodo\.[0-9]+)"),
    ("SRA", "sequence_archive", r"\b(SRP[0-9]{6,})\b"),
    ("SRA", "sequence_archive", r"\b(SRR[0-9]{6,})\b"),
    ("SRA", "sequence_archive", r"\b(PRJNA[0-9]{5,})\b"),
    ("NCBI", "sequence_archive", r"\b(GSE[0-9]{5,})\b"),
    ("GitHub", "code_repository", r"(github\.com/[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+)"),
    ("OSF", "data_archive", r"osf\.io/([A-Za-z0-9]{5})"),
    ("TreeGenes", "phenotype_archive", r"(treegenesdb\.org/[^\s\"<>]+)"),
    ("ENA", "sequence_archive", r"\b(ERP[0-9]{6,})\b"),
    ("ENA", "sequence_archive", r"\b(ERS[0-9]{6,})\b"),
    # Broadened accession set (P2 #6). Distinctive enough to scan whole-body
    # safely; these are SKIP_REPOSITORIES for download but surfaced as named.
    ("BioProject", "sequence_archive", r"\b(PRJ(?:NA|EB|DB)[0-9]{4,})\b"),
    ("SRA", "sequence_archive", r"\b([SED]R[PRXS][0-9]{5,})\b"),
    ("BioSample", "sequence_archive", r"\b(SAM[NED][A-Z]?[0-9]{4,})\b"),
    ("GEO", "sequence_archive", r"\b(G(?:SM|PL|DS)[0-9]{3,})\b"),
    ("Assembly", "sequence_archive", r"\b(GC[AF]_[0-9]{9}\.[0-9]+)\b"),
    ("ENA", "sequence_archive", r"\b(ERZ[0-9]{4,})\b"),
]

# GitHub repos that are code but genuinely also host the study's data. Empty by
# default: data/ in a code repo is rejected outright, because recursing it pulled
# goatools' bundled Arabidopsis demo files into a Eucalyptus study (310 of
# jordan-2017's 338 analytical_summaries rows). Add a full repo URL here to
# override. Deliberate and visible beats inferred.
GITHUB_DATA_REPO_ALLOWLIST: frozenset = frozenset()

ALLOWED_DOWNLOAD_EXTENSIONS = {
    ".pdf", ".xml", ".html", ".htm", ".csv", ".tsv", ".xlsx", ".xls", ".ods", ".zip", ".docx",
    # Archive bundles (repository deposits arrive as tar/gzip/bzip2). Compound
    # suffixes (.tar.gz/.tar.bz2) are matched via helpers.archive_kind_from_name;
    # the simple suffixes below cover Path.suffix-based checks.
    ".gz", ".tar", ".tgz", ".bz2", ".tbz2",
    # Text/phylo data files (Dryad README/genotype .txt, trees, annotations).
    ".txt", ".nwk", ".tree", ".nex", ".nexus", ".gff", ".gff3",
    # Presentation / legacy office supplements.
    ".pptx", ".ppt", ".doc",
}
ALLOWED_DOWNLOAD_CONTENT_TYPES = {
    "application/pdf",
    "application/xml",
    "text/xml",
    "application/xhtml+xml",
    "text/html",
    "text/csv",
    "text/plain",
    "text/tab-separated-values",
    "application/vnd.ms-excel",
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "application/vnd.oasis.opendocument.spreadsheet",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    "application/vnd.ms-powerpoint",
    "application/msword",
    "application/zip",
    "application/x-zip-compressed",
    # Repository bundles (Zenodo files-archive, Europe PMC supplementaryFiles)
    # arrive as octet-stream or compressed-archive content types. octet-stream is
    # a wide net — it is only safe paired with the post-download magic-byte sniff
    # (helpers.sniff_magic_bytes) and the MAX_DOWNLOAD_BYTES cap.
    "application/octet-stream",
    "application/gzip",
    "application/x-gzip",
    "application/x-tar",
    "application/x-bzip2",
    "application/x-bzip",
}
# Zenodo/Figshare resource types that are never research data deposits. Used as a
# denylist (not a dataset-only allowlist) so legitimate image/other deposits
# survive. Kills the GNU-Parallel-software-cited-as-data false positive.
NON_DATA_ZENODO_TYPES = {
    "software",
    "poster",
    "lesson",
    "presentation",
    "lecture",
    "video",
}
SKIP_REPOSITORIES = {"SRA", "NCBI", "ENA", "BioProject", "BioSample", "GEO", "Assembly"}
MAX_DOWNLOAD_BYTES = 150 * 1024 * 1024
# Files larger than this are downloaded + named but NOT auto-row-summarized in
# build_file_evidence (a large authenticated genotype/SNP table would otherwise
# risk the table-bloat / OOM class of issues). The file stays on disk for a
# curator/subagent to consult directly.
MAX_SUMMARIZE_BYTES = 50 * 1024 * 1024
# Bounded archive extraction (decompression-bomb / traversal safety). Caps apply
# across the whole extraction including nested archives (the OUP supplement is a
# zip-within-zip).
# Sized against the measured corpus, not guessed. Every archive across the 23
# extracted studies was enumerated: exactly one exceeds the old caps —
# RASPberry.zip (suarez-gonzalez-2016), 355 members / 1060 MB uncompressed —
# and 178 of its unexpanded members were the evidence for three questions the
# 2026-08-14 audit judged retrievable-but-missed.
#
# The uncompressed distribution has a clean gap: nothing sits between 92 MB and
# 1060 MB, and the next archive up is 1557 MB. So 1.2 GB admits exactly that one
# archive and leaves the multi-gigabyte ones closed. (500 MB would not have
# admitted it at all.)
MAX_ARCHIVE_UNCOMPRESSED_BYTES = 1_200 * 1024 * 1024
MAX_ARCHIVE_MEMBERS = 2000
MAX_ARCHIVE_DEPTH = 3
# Hard cap on total archives opened across the whole (possibly nested) extraction.
# Nested archives advance neither the member nor byte cap, so this bounds a
# zip-of-zips DoS that would otherwise be limited only by depth.
MAX_ARCHIVE_NODES = 500
HTML_SCRAPE_DENYLIST = (
    "accessibility",
    "cookie",
    "privacy",
    "terms",
    "policy",
    "opensearch",
    "login",
    "signin",
    "javascript:",
    "mailto:",
    ".css",
    ".js",
    ".png",
    ".jpg",
    ".jpeg",
    ".gif",
    ".svg",
    ".woff",
    ".woff2",
    ".ttf",
)
HTML_SCRAPE_ALLOW_HINTS = (
    "supplement",
    "supplementary",
    "supporting",
    "appendix",
    "dataset",
    "table",
    "mediaobjects",
    "moesm",
    "source-data",
)
REPOSITORY_HOST_HINTS = ("dryad", "datadryad.org", "figshare.com", "zenodo.org")
REPOSITORY_FILE_HINTS = (
    "/download",
    "/downloads/",
    "/file/download",
    "/files/",
    "/ndownloader/files/",
    "/api/files/",
    "/api/records/",
    "/articles/",
    "/records/",
)
REPOSITORY_HTML_DENYLIST = (
    "github.com",
    "twitter.com",
    "facebook.com",
    "linkedin.com",
    "orcid.org",
    "mailto:",
    "javascript:",
)
PARSEABLE_EXTENSIONS = {".pdf", ".xml", ".html", ".htm", ".csv", ".tsv", ".xlsx", ".xls", ".ods", ".docx", ".txt"}
BOT_CHALLENGE_MARKERS = (
    "Protected by",
    "BotStopper",
    "Validating...",
    "AwsWafIntegration",
    "challenge.js",
    "You are seeing this because the administrator of this website has set up Anubis",
)
# A spoofed Chrome UA was verified to still 403 on academic.oup.com, so it buys
# nothing — go polite instead. The polite UA + a contact mailto is what OA APIs
# (CrossRef/Unpaywall) reward with the faster, less rate-limited request pool.
HTTP_HEADERS = {
    "User-Agent": (
        f"TreeGenes-metadata/1.0 (+https://treegenes.org; mailto:{UNPAYWALL_EMAIL})"
    ),
    "Accept": (
        "text/html,application/xhtml+xml,application/xml;q=0.9,"
        "application/pdf,text/csv,*/*;q=0.8"
    ),
    "Accept-Language": "en-US,en;q=0.9",
}

# Per-host politeness: minimum seconds between requests to the same host within a
# single session burst. Wiley's TDM endpoint enforces ~60 req / 10 min.
DEFAULT_HOST_MIN_INTERVAL = 1.0
PER_HOST_MIN_INTERVAL = {
    "api.wiley.com": 10.0,
    "onlinelibrary.wiley.com": 10.0,
}
# urllib3 Retry backoff for transient failures (429 / 5xx). Kept small so gated
# content (403/401) — which is NOT retried — fails fast to manual-pull.
HTTP_RETRY_TOTAL = 3
HTTP_RETRY_BACKOFF_FACTOR = 1.0
HTTP_RETRY_STATUS_FORCELIST = (429, 500, 502, 503, 504)

# .txt is included because repository deposits (Dryad especially) routinely ship
# tabular data as .txt — resende-2017's Pedigree_data.txt / Phenotypic_data.txt
# are the study's real phenotype tables. Acquisition already downloads these
# (fetch_dryad_files was broadened to .txt/.nwk in P2); without .txt here the
# summarizer dropped them as "not a prioritized supplemental evidence file".
# Unlike the other extensions, .txt has no implied delimiter, so
# summarize_table_file sniffs it and REJECTS non-tabular content — plenty of
# staged .txt files are prose or bare ID lists.
TABLE_EXTENSIONS = {".csv", ".tsv", ".txt", ".xlsx", ".xls", ".ods"}
DOCUMENT_EXTENSIONS = {".pdf"}
# .docx supplements (e.g. per-accession rosters) are parsed for text + embedded tables.
# python-docx handles .docx only; legacy .doc is not supported.
DOCX_EXTENSIONS = {".docx"}
# Landing pages / publisher full-text. Summarized (not row-parsed): these carry
# per-file download URLs, licences, and supplement manifests.
HTML_EXTENSIONS = {".html", ".htm"}
MAX_HTML_TEXT_CHARS = 20_000
MAX_HTML_LINKS = 300
MAX_SCAN_ROWS = 12
MAX_PREVIEW_ROWS = 8
MAX_PDF_PAGES = 2

NS_MAIN = {"a": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
NS_REL = {"r": "http://schemas.openxmlformats.org/package/2006/relationships"}
NS_ODS = {
    "office": "urn:oasis:names:tc:opendocument:xmlns:office:1.0",
    "table": "urn:oasis:names:tc:opendocument:xmlns:table:1.0",
    "text": "urn:oasis:names:tc:opendocument:xmlns:text:1.0",
}

UNIT_ALIASES = {
    "centimeters": "cm",
    "centimeter": "cm",
    "cms": "cm",
    "meters": "m",
    "meter": "m",
    "mm": "mm",
    "millimeters": "mm",
    "millimeter": "mm",
    "grams": "g",
    "gram": "g",
    "kilograms": "kg",
    "kilogram": "kg",
    "degrees": "°",
    "degree": "°",
    "celsius": "°C",
    "fahrenheit": "°F",
    "percent": "%",
    "percentage": "%",
    "parts per million": "ppm",
    "moles per liter": "mol/L",
    "grams per square meter": "g/m²",
    "grams per meter squared": "g/m²",
}

US_STATE_CODES = {
    "AL", "AK", "AZ", "AR", "CA", "CO", "CT", "DE", "FL", "GA", "HI", "ID",
    "IL", "IN", "IA", "KS", "KY", "LA", "ME", "MD", "MA", "MI", "MN", "MS",
    "MO", "MT", "NE", "NV", "NH", "NJ", "NM", "NY", "NC", "ND", "OH", "OK",
    "OR", "PA", "RI", "SC", "SD", "TN", "TX", "UT", "VT", "VA", "WA", "WV",
    "WI", "WY", "DC",
}

LOCATION_UNIT_BLOCKLIST = {
    "USA", "US", "U.S", "U.S.A", "UNITED", "STATES",
    "CANADA", "CAN",
    "UK", "U.K", "UNITED", "KINGDOM",
    "AU", "AUS", "AUSTRALIA",
    "NZ", "NEW", "ZEALAND",
    "IE", "IRELAND",
    "DE", "GERMANY",
    "FR", "FRANCE",
    "ES", "SPAIN",
    "IT", "ITALY",
    "NL", "NETHERLANDS",
    "SE", "SWEDEN",
    "NO", "NORWAY",
    "FI", "FINLAND",
    "CH", "SWITZERLAND",
    "AT", "AUSTRIA",
    "BE", "BELGIUM",
    "DK", "DENMARK",
    "PT", "PORTUGAL",
    "BR", "BRAZIL",
    "MX", "MEXICO",
    "JP", "JAPAN",
    "CN", "CHINA",
    "IN", "INDIA",
    "KR", "KOREA",
    "RU", "RUSSIA",
    "ZA", "SOUTH", "AFRICA",
    "BC", "AB", "MB", "NB", "NL", "NS", "NT", "NU", "ON", "PE", "QC", "SK", "YT",
    "N", "S", "E", "W", "NE", "NW", "SE", "SW",
    "NORTH", "SOUTH", "EAST", "WEST",
}

METHOD_VERBS = {
    "measured", "determined", "calculated", "estimated", "assessed",
    "quantified", "recorded", "obtained", "derived", "computed",
    "was measured", "were measured", "was determined", "were determined",
    "was calculated", "were calculated",
}

ONTOLOGY_FILES = {
    "ENV_TERM": "envo_expanded.csv",
    "TRAIT_QUALITY": "pato_expanded.csv",
    "PLANT_STRUCTURE": "po_expanded.csv",
    "UNIT": "uo_expanded.csv",
    "CROP_TRAIT": "crop_traits_simple.csv",
}
