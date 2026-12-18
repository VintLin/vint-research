#!/usr/bin/env python3
"""Deterministic citation and structural auditor for vint-research reports.

Pure Python 3 standard library (zero third-party dependencies).

Checks:
1. Required report sections (`Recommendation`, `Skip`, `Couldn't check`, `Sources`)
   and non-empty content in `Skip` / `Couldn't check`.
2. URL validity (scheme, host, malformed syntax, placeholder URLs).
3. Duplicate URLs inside the `Sources` / `References` section.
4. Potential unsourced quantitative/factual assertions in report prose.
5. Provenance tag coverage (`measured`, `read-in-source`, `documented`, `screenshot`).
6. Optional live HTTP reachability check via `--check-urls`.

Usage:
    python3 scripts/verify_citations.py path/to/report.md
    python3 scripts/verify_citations.py path/to/report.md --check-urls --strict
    python3 scripts/verify_citations.py path/to/handoff.md --handoff --strict
    python3 scripts/verify_citations.py path/to/report.md --json
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Callable
from urllib import error, parse, request

PROVENANCE_TAGS = ("measured", "read-in-source", "documented", "screenshot")

PLACEHOLDER_HOSTS = {
    "example.com",
    "example.org",
    "example.net",
    "placeholder.com",
    "your-url.com",
    "foo.bar",
    "localhost",
}

SECTION_PATTERNS: dict[str, re.Pattern[str]] = {
    "recommendation": re.compile(
        r"^(recommendation|recommended direction|conclusion|verdict|决策结论|核心推荐|推荐方案|结论)\b",
        re.IGNORECASE,
    ),
    "skip": re.compile(
        r"^(skip|what to skip|rejected|not recommended|放弃|不采用|跳过)\b",
        re.IGNORECASE,
    ),
    "couldnt_check": re.compile(
        r"^(couldn['’]t check|could not check|blind spots|gaps|limitations|未验证|盲区|未核查)\b",
        re.IGNORECASE,
    ),
    "sources": re.compile(
        r"^(sources|references|bibliography|信息源|参考来源|引用来源)\b",
        re.IGNORECASE,
    ),
}

# Markdown link: [label](target) excluding images ![alt](target)
MD_LINK_RE = re.compile(r"(?<!!)\[([^\]]+)\]\(([^)\s]+)(?:\s+\"[^\"]*\")?\)")
BARE_URL_RE = re.compile(r"(?<![(\[<])(https?://[^\s<>)\]]+)")
INLINE_CITATION_RE = re.compile(
    r"(?<!!)\[[^\]]+\]\((?:https?://|file://|\.?\.?/)[^)\s]+\)|\[\d+\]|\[Low Confidence\]|`(?:measured|read-in-source|documented|screenshot)`",
    re.IGNORECASE,
)

# Quantitative / strong factual claim indicators in prose
QUANT_CLAIM_RE = re.compile(
    r"(?:"
    r"\b\d+(?:\.\d+)?\s*%"
    r"|\$\s*\d+(?:[.,]\d+)*\s*(?:[KMBT]|billion|million|thousand)?\b"
    r"|\b\d+(?:\.\d+)?\s*(?:ms|s|sec|seconds|µs|us|ns|rps|qps|tps|gb|mb|kb|tb|x|×)\b"
    r"|\b\d+(?:,\d{3})+\b"
    r"|\b\d+(?:\.\d+)?[KMB]\+?\s+(?:stars|installs|users|downloads|repos|developers)\b"
    r")",
    re.IGNORECASE,
)

DOI_RE = re.compile(r"\b(10\.\d{4,9}/[^\s)\]>\"']+)", re.IGNORECASE)

SUSPICIOUS_TITLE_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (
        re.compile(r"['\"](?:A |An |The )?(?:Comprehensive|Complete|Systematic) (?:Review|Survey|Analysis) of [^'\"]+['\"]", re.IGNORECASE),
        "Generic templated academic title without verifiable URL/DOI",
    ),
    (
        re.compile(r"['\"](?:Recent|Current|Modern) (?:Advances|Developments|Trends) in [^'\"]+['\"]", re.IGNORECASE),
        "Generic 'Advances/Trends' title without verifiable URL/DOI",
    ),
)


@dataclass
class Issue:
    severity: str  # "error" | "warning"
    code: str
    message: str
    line: int | None = None


@dataclass
class AuditReport:
    path: str
    errors: list[Issue] = field(default_factory=list)
    warnings: list[Issue] = field(default_factory=list)
    stats: dict[str, object] = field(default_factory=dict)

    @property
    def ok(self) -> bool:
        return len(self.errors) == 0


def _strip_fenced_code(lines: list[str]) -> list[tuple[int, str]]:
    """Return (1-based line_no, text) tuples excluding fenced code blocks."""
    result: list[tuple[int, str]] = []
    in_fence = False
    fence_marker = ""
    for idx, line in enumerate(lines, start=1):
        stripped = line.lstrip()
        if stripped.startswith(("```", "~~~")):
            marker = stripped[:3]
            if not in_fence:
                in_fence = True
                fence_marker = marker
            elif stripped.startswith(fence_marker):
                in_fence = False
                fence_marker = ""
            continue
        if not in_fence:
            result.append((idx, line))
    return result


def _parse_sections(non_code_lines: list[tuple[int, str]]) -> list[dict[str, object]]:
    """Parse level-2+ Markdown sections with their line ranges and body lines."""
    sections: list[dict[str, object]] = []
    current: dict[str, object] | None = None
    heading_re = re.compile(r"^(#{2,6})\s+(.+?)\s*#*\s*$")

    for line_no, line in non_code_lines:
        m = heading_re.match(line.strip())
        if m:
            if current is not None:
                sections.append(current)
            current = {
                "level": len(m.group(1)),
                "title": m.group(2).strip(),
                "line": line_no,
                "lines": [],
            }
        elif current is not None:
            current["lines"].append((line_no, line))

    if current is not None:
        sections.append(current)
    return sections


def _match_section_key(title: str) -> str | None:
    for key, pattern in SECTION_PATTERNS.items():
        if pattern.search(title):
            return key
    return None


def _normalize_url(url: str) -> str:
    """Normalize a URL for duplicate detection (strip trailing punctuation/slash)."""
    cleaned = url.strip().rstrip(".,;:")
    parsed = parse.urlsplit(cleaned)
    scheme = parsed.scheme.lower()
    netloc = parsed.netloc.lower()
    path = parsed.path.rstrip("/") or ""
    return parse.urlunsplit((scheme, netloc, path, parsed.query, ""))


def _validate_url(url: str) -> str | None:
    """Return an error reason if the URL is invalid or a placeholder, else None."""
    if "..." in url or "<" in url or ">" in url or "{" in url or "}" in url:
        return f"Placeholder or template URL detected: {url}"

    parsed = parse.urlsplit(url)
    if parsed.scheme.lower() not in ("http", "https"):
        return f"Unsupported or missing HTTP(S) scheme: {url}"

    host = (parsed.hostname or "").lower()
    if not host or "." not in host:
        return f"Invalid or incomplete host in URL: {url}"

    if host in PLACEHOLDER_HOSTS or host.endswith(".example"):
        return f"Placeholder host detected in URL: {url}"

    return None


def check_url_live(url: str, timeout: float = 8.0) -> tuple[bool, str]:
    """Perform a live HTTP reachability check (HEAD with GET fallback)."""
    headers = {"User-Agent": "vint-research-citation-verifier/1.0"}
    for method in ("HEAD", "GET"):
        req = request.Request(url, method=method, headers=headers)
        try:
            with request.urlopen(req, timeout=timeout) as resp:
                status = getattr(resp, "status", 200)
                if 200 <= status < 400:
                    return True, f"HTTP {status}"
                return False, f"HTTP {status}"
        except error.HTTPError as exc:
            if method == "HEAD" and exc.code in (403, 405, 501):
                continue
            return False, f"HTTP {exc.code}"
        except Exception as exc:  # noqa: BLE001
            return False, f"Network error: {exc}"
    return False, "Unreachable"


def check_doi_live(doi: str, timeout: float = 8.0) -> tuple[bool, str]:
    """Verify a DOI resolves via doi.org content negotiation (free, no API key)."""
    clean_doi = doi.strip().rstrip(".,;:")
    url = f"https://doi.org/{parse.quote(clean_doi, safe='/')}"
    req = request.Request(
        url,
        headers={
            "Accept": "application/vnd.citationstyles.csl+json",
            "User-Agent": "vint-research-citation-verifier/1.0",
        },
    )
    try:
        with request.urlopen(req, timeout=timeout) as resp:
            status = getattr(resp, "status", 200)
            if 200 <= status < 400:
                return True, f"DOI resolved (HTTP {status})"
            return False, f"HTTP {status}"
    except error.HTTPError as exc:
        return False, f"DOI HTTP {exc.code}"
    except Exception as exc:  # noqa: BLE001
        return False, f"DOI error: {exc}"


def audit_markdown(
    content: str,
    path: str = "<memory>",
    *,
    allow_no_gaps: bool = False,
    check_urls: bool = False,
    timeout: float = 8.0,
    url_checker: Callable[[str, float], tuple[bool, str]] = check_url_live,
    doi_checker: Callable[[str, float], tuple[bool, str]] = check_doi_live,
) -> AuditReport:
    """Audit a Markdown research report deterministically."""
    report = AuditReport(path=path)
    raw_lines = content.splitlines()
    non_code = _strip_fenced_code(raw_lines)
    sections = _parse_sections(non_code)

    found_sections: dict[str, dict[str, object]] = {}
    for sec in sections:
        key = _match_section_key(str(sec["title"]))
        if key and key not in found_sections:
            found_sections[key] = sec

    # 1. Required sections & non-empty checks
    required_keys = ["recommendation", "skip", "sources"]
    if not allow_no_gaps:
        required_keys.append("couldnt_check")

    display_names = {
        "recommendation": "Recommendation",
        "skip": "Skip",
        "couldnt_check": "Couldn't check",
        "sources": "Sources",
    }

    for key in required_keys:
        if key not in found_sections:
            report.errors.append(
                Issue(
                    severity="error",
                    code=f"missing_{key}",
                    message=f"Missing required section: `{display_names[key]}`.",
                )
            )
        else:
            sec_lines = found_sections[key]["lines"]
            meaningful = [
                text.strip()
                for _, text in sec_lines
                if text.strip() and not text.strip().startswith("<!--")
            ]
            if not meaningful:
                report.errors.append(
                    Issue(
                        severity="error",
                        code=f"empty_{key}",
                        message=f"Required section `{display_names[key]}` is empty.",
                        line=int(found_sections[key]["line"]),
                    )
                )

    # 2. Extract & validate URLs across the document
    all_urls: list[tuple[int, str]] = []
    seen_all_norm: set[str] = set()
    bare_url_count = 0

    for line_no, line in non_code:
        # Check Markdown links
        for _, target in MD_LINK_RE.findall(line):
            target_clean = target.strip()
            if target_clean.startswith("#"):
                continue
            if target_clean.startswith(("http://", "https://")):
                err = _validate_url(target_clean)
                if err:
                    report.errors.append(
                        Issue(severity="error", code="invalid_url", message=err, line=line_no)
                    )
                else:
                    all_urls.append((line_no, target_clean))
                    seen_all_norm.add(_normalize_url(target_clean))
            elif target_clean.startswith(("mailto:", "./", "../", "/")):
                continue
            elif "://" in target_clean or target_clean.startswith("www."):
                report.errors.append(
                    Issue(
                        severity="error",
                        code="invalid_url",
                        message=f"Malformed or non-HTTP(S) link target: {target_clean}",
                        line=line_no,
                    )
                )

        # Strip markdown links before looking for bare URLs
        line_without_md = MD_LINK_RE.sub("", line)
        for bare in BARE_URL_RE.findall(line_without_md):
            bare_clean = bare.rstrip(".,;:)")
            bare_url_count += 1
            err = _validate_url(bare_clean)
            if err:
                report.errors.append(
                    Issue(severity="error", code="invalid_url", message=err, line=line_no)
                )
            else:
                all_urls.append((line_no, bare_clean))
                seen_all_norm.add(_normalize_url(bare_clean))
                report.warnings.append(
                    Issue(
                        severity="warning",
                        code="bare_url",
                        message=f"Prefer descriptive Markdown link `[Title](url)` over bare URL: {bare_clean}",
                        line=line_no,
                    )
                )

    if not all_urls:
        report.errors.append(
            Issue(
                severity="error",
                code="no_urls",
                message="Report contains zero HTTP(S) source URLs.",
            )
        )

    # 3. Duplicate URL detection & hallucinated academic title scan in Sources section
    duplicate_source_urls = 0
    if "sources" in found_sections:
        seen_in_sources: dict[str, int] = {}
        for line_no, line in found_sections["sources"]["lines"]:
            urls_on_line = [
                target.strip()
                for _, target in MD_LINK_RE.findall(line)
                if target.strip().startswith(("http://", "https://"))
            ]
            line_no_md = MD_LINK_RE.sub("", line)
            urls_on_line.extend(u.rstrip(".,;:)") for u in BARE_URL_RE.findall(line_no_md))
            has_doi_on_line = bool(DOI_RE.search(line))

            if not urls_on_line and not has_doi_on_line:
                for pat, reason in SUSPICIOUS_TITLE_PATTERNS:
                    if pat.search(line):
                        report.warnings.append(
                            Issue(
                                severity="warning",
                                code="suspicious_citation",
                                message=f"{reason}: {line.strip()[:90]}",
                                line=line_no,
                            )
                        )
                        break

            for url in urls_on_line:
                if _validate_url(url) is not None:
                    continue
                norm = _normalize_url(url)
                if norm in seen_in_sources:
                    duplicate_source_urls += 1
                    report.errors.append(
                        Issue(
                            severity="error",
                            code="duplicate_source_url",
                            message=(
                                f"Duplicate URL in Sources section (first seen on line "
                                f"{seen_in_sources[norm]}): {url}"
                            ),
                            line=line_no,
                        )
                    )
                else:
                    seen_in_sources[norm] = line_no

    # 4. Provenance tag coverage
    lower_doc = content.lower()
    provenance_hits = sum(len(re.findall(rf"\b{re.escape(tag)}\b", lower_doc)) for tag in PROVENANCE_TAGS)
    if provenance_hits == 0:
        report.warnings.append(
            Issue(
                severity="warning",
                code="missing_provenance_tags",
                message=(
                    "No provenance tags found (`measured`, `read-in-source`, "
                    "`documented`, or `screenshot`)."
                ),
            )
        )

    # 5. Unsourced quantitative assertions scan (outside Skip / Couldn't check / Sources / Next Step)
    skip_scan_sections = {"skip", "couldnt_check", "sources"}
    unsourced_count = 0
    for sec in sections:
        sec_key = _match_section_key(str(sec["title"]))
        if sec_key in skip_scan_sections:
            continue
        if re.match(r"^(next step|methodology|scope)\b", str(sec["title"]), re.IGNORECASE):
            continue

        for line_no, line in sec["lines"]:
            stripped = line.strip()
            if (
                not stripped
                or stripped.startswith((">", "|", "#", "---", "***", "<!--"))
                or len(stripped) < 20
            ):
                continue
            if QUANT_CLAIM_RE.search(stripped) and not INLINE_CITATION_RE.search(stripped):
                unsourced_count += 1
                preview = stripped[:90] + ("..." if len(stripped) > 90 else "")
                report.warnings.append(
                    Issue(
                        severity="warning",
                        code="unsourced_claim",
                        message=f"Quantitative claim without inline citation or provenance tag: \"{preview}\"",
                        line=line_no,
                    )
                )

    # 6. Optional live URL & DOI reachability check (once per unique URL / DOI)
    checked_urls = 0
    failed_urls = 0
    checked_dois = 0
    failed_dois = 0
    if check_urls and all_urls:
        checked_cache: dict[str, tuple[bool, str]] = {}
        for line_no, url in all_urls:
            norm = _normalize_url(url)
            if norm in checked_cache:
                continue
            checked_urls += 1
            ok, detail = url_checker(url, timeout)
            checked_cache[norm] = (ok, detail)
            if not ok:
                failed_urls += 1
                report.errors.append(
                    Issue(
                        severity="error",
                        code="dead_url",
                        message=f"URL reachability check failed ({detail}): {url}",
                        line=line_no,
                    )
                )

    if check_urls:
        seen_dois: set[str] = set()
        for line_no, line in non_code:
            for raw_doi in DOI_RE.findall(line):
                doi = raw_doi.rstrip(".,;:")
                key = doi.lower()
                if key in seen_dois:
                    continue
                seen_dois.add(key)
                checked_dois += 1
                ok, detail = doi_checker(doi, timeout)
                if not ok:
                    failed_dois += 1
                    report.errors.append(
                        Issue(
                            severity="error",
                            code="invalid_doi",
                            message=f"DOI resolution check failed ({detail}): {doi}",
                            line=line_no,
                        )
                    )

    report.stats = {
        "total_url_mentions": len(all_urls),
        "unique_urls": len(seen_all_norm),
        "bare_urls": bare_url_count,
        "duplicate_source_urls": duplicate_source_urls,
        "provenance_tag_mentions": provenance_hits,
        "unsourced_claim_warnings": unsourced_count,
        "checked_urls": checked_urls,
        "failed_urls": failed_urls,
        "checked_dois": checked_dois,
        "failed_dois": failed_dois,
        "sections_found": sorted(found_sections.keys()),
    }
    return report


HANDOFF_SECTION_PATTERNS: dict[str, re.Pattern[str]] = {
    "what_we_decided": re.compile(
        r"^(what we decided|decisions?|已拍板|已确定|决策结论)\b",
        re.IGNORECASE,
    ),
    "up_to_you": re.compile(
        r"^(up to you|open questions|your call|交给你决定|开放项|自主决定)\b",
        re.IGNORECASE,
    ),
}

CONVERSATIONAL_BACKREF_RE = re.compile(
    r"(?:\bas\s+(?:we\s+)?(?:discussed|talked\s+about|mentioned\s+earlier)\b"
    r"|\bfrom\s+our\s+(?:chat|conversation|earlier\s+discussion)\b"
    r"|\bthe\s+(?:first|second|third)\s+option\b"
    r"|\boption\s+[123]\b"
    r"|如前所述|如上讨论|刚才聊的|前面提到的)",
    re.IGNORECASE,
)

# CJK characters count individually; Latin/numeric words count per token
WORD_TOKEN_RE = re.compile(r"[\u4e00-\u9fff]|[A-Za-z0-9_'-]+")


def count_words(text: str) -> int:
    """Count words accurately across English and CJK text."""
    return len(WORD_TOKEN_RE.findall(text))


def audit_handoff(
    content: str,
    path: str = "<memory>",
    *,
    max_words: int = 500,
    check_urls: bool = False,
    timeout: float = 8.0,
    url_checker: Callable[[str, float], tuple[bool, str]] = check_url_live,
) -> AuditReport:
    """Audit a <500 words Trusting Handoff Prompt deterministically."""
    report = AuditReport(path=path)
    raw_lines = content.splitlines()
    non_code = _strip_fenced_code(raw_lines)
    sections = _parse_sections(non_code)

    word_count = count_words(content)
    if word_count >= max_words:
        report.errors.append(
            Issue(
                severity="error",
                code="handoff_too_long",
                message=f"Handoff prompt has {word_count} words; must be strictly under {max_words} words.",
            )
        )

    found: dict[str, dict[str, object]] = {}
    for sec in sections:
        title = str(sec["title"])
        for key, pat in HANDOFF_SECTION_PATTERNS.items():
            if pat.search(title) and key not in found:
                found[key] = sec

    labels = {"what_we_decided": "What we decided", "up_to_you": "Up to you"}
    for key in ("what_we_decided", "up_to_you"):
        if key not in found:
            report.errors.append(
                Issue(
                    severity="error",
                    code=f"missing_{key}",
                    message=f"Handoff missing required boundary section: `{labels[key]}`.",
                )
            )
        else:
            meaningful = [
                text.strip()
                for _, text in found[key]["lines"]
                if text.strip() and not text.strip().startswith("<!--")
            ]
            if not meaningful:
                report.errors.append(
                    Issue(
                        severity="error",
                        code=f"empty_{key}",
                        message=f"Handoff section `{labels[key]}` is empty.",
                        line=int(found[key]["line"]),
                    )
                )

    all_urls: list[tuple[int, str]] = []
    seen_norm: set[str] = set()
    backref_hits = 0

    for line_no, line in non_code:
        if CONVERSATIONAL_BACKREF_RE.search(line):
            backref_hits += 1
            report.warnings.append(
                Issue(
                    severity="warning",
                    code="conversational_backref",
                    message=f"Handoff must stand alone without prior chat context: \"{line.strip()[:80]}\"",
                    line=line_no,
                )
            )

        for _, target in MD_LINK_RE.findall(line):
            target_clean = target.strip()
            if target_clean.startswith(("http://", "https://")):
                err = _validate_url(target_clean)
                if err:
                    report.errors.append(
                        Issue(severity="error", code="invalid_url", message=err, line=line_no)
                    )
                else:
                    all_urls.append((line_no, target_clean))
                    seen_norm.add(_normalize_url(target_clean))

        line_no_md = MD_LINK_RE.sub("", line)
        for bare in BARE_URL_RE.findall(line_no_md):
            bare_clean = bare.rstrip(".,;:)")
            err = _validate_url(bare_clean)
            if err:
                report.errors.append(
                    Issue(severity="error", code="invalid_url", message=err, line=line_no)
                )
            else:
                all_urls.append((line_no, bare_clean))
                seen_norm.add(_normalize_url(bare_clean))

    if not all_urls:
        report.errors.append(
            Issue(
                severity="error",
                code="no_urls",
                message="Handoff prompt contains zero supporting HTTP(S) reference URLs.",
            )
        )

    checked_urls = 0
    failed_urls = 0
    if check_urls and all_urls:
        checked_cache: dict[str, tuple[bool, str]] = {}
        for line_no, url in all_urls:
            norm = _normalize_url(url)
            if norm in checked_cache:
                continue
            checked_urls += 1
            ok, detail = url_checker(url, timeout)
            checked_cache[norm] = (ok, detail)
            if not ok:
                failed_urls += 1
                report.errors.append(
                    Issue(
                        severity="error",
                        code="dead_url",
                        message=f"URL reachability check failed ({detail}): {url}",
                        line=line_no,
                    )
                )

    lower_doc = content.lower()
    provenance_hits = sum(len(re.findall(rf"\b{re.escape(tag)}\b", lower_doc)) for tag in PROVENANCE_TAGS)

    report.stats = {
        "mode": "handoff",
        "word_count": word_count,
        "max_words": max_words,
        "unique_urls": len(seen_norm),
        "provenance_tag_mentions": provenance_hits,
        "conversational_backrefs": backref_hits,
        "checked_urls": checked_urls,
        "failed_urls": failed_urls,
        "sections_found": sorted(found.keys()),
    }
    return report


def _format_human(report: AuditReport) -> str:
    is_handoff = report.stats.get("mode") == "handoff"
    label = "Handoff Audit" if is_handoff else "Citation Audit"
    lines = [f"{label}: {report.path}"]
    extra = (
        f" | {report.stats['word_count']}/{report.stats['max_words']} words"
        if is_handoff
        else ""
    )
    lines.append(
        f"Summary: {len(report.errors)} error(s), {len(report.warnings)} warning(s)"
        f"{extra} | {report.stats['unique_urls']} unique URL(s) "
        f"| {report.stats['provenance_tag_mentions']} provenance tag(s)"
    )
    if report.errors:
        lines.append("\nErrors:")
        for issue in report.errors:
            loc = f"L{issue.line}" if issue.line else "-"
            lines.append(f"  [ERROR] ({loc}) {issue.code}: {issue.message}")
    if report.warnings:
        lines.append("\nWarnings:")
        for issue in report.warnings:
            loc = f"L{issue.line}" if issue.line else "-"
            lines.append(f"  [WARN]  ({loc}) {issue.code}: {issue.message}")
    if not report.errors and not report.warnings:
        lines.append("PASS: All deterministic citation and structural checks passed.")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Deterministic citation and structural auditor for Markdown research reports."
    )
    parser.add_argument("report", type=Path, help="Path to the Markdown report file.")
    parser.add_argument(
        "--check-urls",
        action="store_true",
        help="Perform live HTTP HEAD/GET reachability checks on all extracted URLs.",
    )
    parser.add_argument(
        "--timeout",
        type=float,
        default=8.0,
        help="HTTP timeout in seconds when --check-urls is enabled (default: 8.0).",
    )
    parser.add_argument(
        "--allow-no-gaps",
        action="store_true",
        help="Do not treat a missing `Couldn't check` section as an error.",
    )
    parser.add_argument(
        "--handoff",
        action="store_true",
        help="Audit a standalone <500-word Trusting Handoff Prompt instead of a full report.",
    )
    parser.add_argument(
        "--max-words",
        type=int,
        default=500,
        help="Strict upper word bound for --handoff mode (default: 500).",
    )
    parser.add_argument(
        "--strict",
        action="store_true",
        help="Exit non-zero if any warnings are present in addition to errors.",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        dest="as_json",
        help="Emit machine-readable JSON output.",
    )
    args = parser.parse_args(argv)

    if not args.report.is_file():
        print(f"Error: report file not found: {args.report}", file=sys.stderr)
        return 2

    content = args.report.read_text(encoding="utf-8")
    if args.handoff:
        result = audit_handoff(
            content,
            path=str(args.report),
            max_words=args.max_words,
            check_urls=args.check_urls,
            timeout=args.timeout,
        )
    else:
        result = audit_markdown(
            content,
            path=str(args.report),
            allow_no_gaps=args.allow_no_gaps,
            check_urls=args.check_urls,
            timeout=args.timeout,
        )

    if args.as_json:
        payload = {
            "path": result.path,
            "ok": result.ok and (not args.strict or len(result.warnings) == 0),
            "errors": [asdict(i) for i in result.errors],
            "warnings": [asdict(i) for i in result.warnings],
            "stats": result.stats,
        }
        print(json.dumps(payload, indent=2, ensure_ascii=False))
    else:
        print(_format_human(result))

    if result.errors:
        return 1
    if args.strict and result.warnings:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
