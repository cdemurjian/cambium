from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Iterable, Optional

import tiktoken  # type: ignore

try:
    from .config import DOI_PATTERN, HTML_TAG_PATTERN, URL_PATTERN
except ImportError:
    from config import DOI_PATTERN, HTML_TAG_PATTERN, URL_PATTERN


try:
    ENCODING = tiktoken.encoding_for_model("gpt-4.1")
except Exception:
    try:
        ENCODING = tiktoken.get_encoding("cl100k_base")
    except Exception:
        ENCODING = None


def ensure_directory(path: Path) -> None:
    path.mkdir(parents=True, exist_ok=True)


def load_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path: Path, data: Any, indent: int | None = 2) -> None:
    ensure_directory(path.parent)
    path.write_text(json.dumps(data, indent=indent, ensure_ascii=False), encoding="utf-8")


def slugify(value: str) -> str:
    value = re.sub(r"[^A-Za-z0-9]+", "-", value).strip("-").lower()
    return value or "document"


def clean_text(text: str) -> str:
    text = re.sub(r"(\w)-\n(\w)", r"\1\2", text)
    text = text.replace("\n", " ")
    return text.strip()


def token_count(text: str) -> int:
    if not text:
        return 0
    if ENCODING is None:
        return len(text.split())
    return len(ENCODING.encode(text))


def truncate_to_tokens(text: str, max_tokens: int) -> str:
    if max_tokens <= 0 or not text:
        return ""
    if ENCODING is None:
        return " ".join(text.split()[:max_tokens])
    tokens = ENCODING.encode(text)
    if len(tokens) <= max_tokens:
        return text
    return ENCODING.decode(tokens[:max_tokens])


def extract_doi(text: str) -> Optional[str]:
    match = DOI_PATTERN.search(text or "")
    return normalize_doi(match.group(1)) if match else None


def normalize_doi(value: Optional[str]) -> Optional[str]:
    if not value:
        return None
    doi = str(value).strip()
    doi = re.sub(r"^(?:https?://(?:dx\.)?doi\.org/)", "", doi, flags=re.IGNORECASE)
    doi = re.sub(r"^doi:\s*", "", doi, flags=re.IGNORECASE)
    return doi.rstrip(").,;]")


def clean_repository_token(value: Optional[str]) -> Optional[str]:
    if not value:
        return None
    token = str(value).strip()
    # PDF-extracted accessions can carry leaked HTML markup / entities wedged
    # *inside* the token (e.g. "dryad.0817<ucode>&thinsp;</ucode>m" → the real DOI
    # is dryad.0817m). REMOVE the tags + entities and rejoin — do NOT truncate at
    # the first '<', which would drop the trailing 'm'. Then cut trailing prose at
    # the first whitespace and strip surrounding punctuation.
    token = re.sub(r"<[^>]*>", "", token)
    token = re.sub(r"&[#A-Za-z0-9]+;", "", token)
    token = re.split(r"\s", token, 1)[0]
    token = token.strip("()[]{}.,;")
    return token or None


def extract_urls_from_nested_json(obj: object) -> list[str]:
    urls: list[str] = []
    if isinstance(obj, dict):
        for value in obj.values():
            urls.extend(extract_urls_from_nested_json(value))
    elif isinstance(obj, list):
        for value in obj:
            urls.extend(extract_urls_from_nested_json(value))
    elif isinstance(obj, str):
        urls.extend(extract_urls(obj))
    return urls


def dedupe_preserve_order(values: Iterable[str]) -> list[str]:
    seen = set()
    deduped: list[str] = []
    for value in values:
        key = value.strip()
        if not key or key in seen:
            continue
        seen.add(key)
        deduped.append(key)
    return deduped


def extract_urls(text: str) -> list[str]:
    return dedupe_preserve_order(match.rstrip(").,;]") for match in URL_PATTERN.findall(text or ""))


def strip_html_tags(text: Optional[str]) -> Optional[str]:
    if text is None:
        return None
    return HTML_TAG_PATTERN.sub(" ", text)


def normalize_label_text(text: Optional[str]) -> Optional[str]:
    if text is None:
        return None
    normalized = re.sub(r"\s+", " ", str(text)).strip()
    return normalized or None


def guess_title(first_page_text: str) -> Optional[str]:
    lines = [line.strip() for line in (first_page_text or "").splitlines() if line.strip()]
    if not lines:
        return None
    for line in lines[:12]:
        if len(line) > 20 and not line.lower().startswith(("doi", "http", "www")):
            return line
    return lines[0] if lines else None


def strip_markdown(text: str) -> str:
    clean = text or ""
    clean = re.sub(r"(?m)^#{1,6}\s*", "", clean)
    clean = re.sub(r"\*\*(.*?)\*\*", r"\1", clean)
    clean = re.sub(r"__(.*?)__", r"\1", clean)
    clean = re.sub(r"`([^`]*)`", r"\1", clean)
    clean = re.sub(r"\[(.*?)\]\((.*?)\)", r"\1", clean)
    clean = re.sub(r"(?m)^\s*[-*+]\s+", "", clean)
    return clean


def normalize_section_name(name: str, aliases: dict[str, str]) -> str:
    name_clean = name.strip()
    return aliases.get(name_clean, name_clean)


def clean_llm_json_text(raw: str) -> str:
    clean = raw.strip()
    if clean.startswith("```"):
        clean = clean.split("\n", 1)[1].rsplit("```", 1)[0].strip()
    clean = re.sub(r"(?m)^\s*//.*$", "", clean)
    clean = clean.replace('\n"', ' "')
    clean = re.sub(r",(\s*[}\]])", r"\1", clean)
    clean = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", clean)
    return clean


def archive_kind_from_name(name: str) -> Optional[str]:
    """Classify an archive by filename, compound-suffix aware.

    Returns one of "zip" / "tar.gz" / "tar.bz2" / "tar" / "gz" / "bz2",
    or None for non-archives. Path.suffix only returns ".gz" for
    "x.tar.gz", so compound suffixes are matched first.
    """
    lowered = (name or "").strip().lower()
    if not lowered or "." not in lowered:
        return None
    if lowered.endswith((".tar.gz", ".tgz")):
        return "tar.gz"
    if lowered.endswith((".tar.bz2", ".tbz2", ".tbz")):
        return "tar.bz2"
    if lowered.endswith(".tar"):
        return "tar"
    if lowered.endswith(".gz"):
        return "gz"
    if lowered.endswith(".bz2"):
        return "bz2"
    if lowered.endswith(".zip"):
        return "zip"
    return None


def host_throttle_delay(
    last_request_times: dict, host: str, now: float, min_interval: float
) -> float:
    """Seconds to wait before politely hitting `host` again.

    Pure (no sleeping / no clock read) so it can be unit-tested. Returns 0.0 when
    the host has not been seen or at least `min_interval` has elapsed since the
    last request; otherwise the remaining fraction of the interval.
    """
    last = last_request_times.get(host)
    if last is None:
        return 0.0
    elapsed = now - last
    if elapsed >= min_interval:
        return 0.0
    return min_interval - elapsed


def sniff_magic_bytes(data: bytes) -> Optional[str]:
    """Identify a downloaded payload by its leading bytes.

    Used to route extension-less / octet-stream downloads and to reject
    mislabeled HTML error pages. Returns "zip" / "gzip" / "bzip2" / "pdf"
    / "html" / "xml", or None when no signature matches.
    """
    if not data:
        return None
    if data[:2] == b"PK" and len(data) >= 4 and data[2:4] in (b"\x03\x04", b"\x05\x06", b"\x07\x08"):
        return "zip"
    if data[:2] == b"\x1f\x8b":
        return "gzip"
    if data[:3] == b"BZh":
        return "bzip2"
    if data[:4] == b"%PDF":
        return "pdf"
    # Text signatures: strip a leading UTF-8 BOM and whitespace first.
    head = data[:512]
    if head[:3] == b"\xef\xbb\xbf":
        head = head[3:]
    stripped = head.lstrip()
    lowered = stripped[:64].lower()
    if lowered.startswith(b"<?xml"):
        return "xml"
    if lowered.startswith(b"<!doctype html") or lowered.startswith(b"<html"):
        return "html"
    return None


def format_validation_errors(exc: Exception) -> str:
    lines: list[str] = []
    for err in getattr(exc, "errors", lambda: [{"msg": str(exc)}])():
        loc = " -> ".join(str(l) for l in err.get("loc", []))
        msg = err.get("msg", str(err))
        lines.append(f"- {loc or '<root>'}: {msg}")
    return "\n".join(lines) if lines else f"- {exc}"
