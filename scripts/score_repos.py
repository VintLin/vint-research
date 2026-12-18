#!/usr/bin/env python3
"""Deterministic GitHub repository discovery, merge, and composite scorer.

Pure Python 3 standard library (zero third-party dependencies).

Formula:
    activity_score  = sigmoid((days_since_push < 90)*0.4 + (days_since_push < 180)*0.3 + (1 - min(open_issues / max(stars, 1), 1.0))*0.3)
    quality_score   = min(norm_log(stars)*0.3 + norm_log(forks)*0.2 + has_license*0.15 + has_readme*0.15 + not_archived*0.2, 1.0)
    composite_score = relevance * 0.40 + quality * 0.35 + activity * 0.25

Supports:
- One or more JSON/JSONL input files (auto-merged & deduplicated by repo_id)
- Reading from stdin (`-`)
- Optional live discovery via authenticated `gh api search/repositories` (`--gh-search`)

Usage:
    python3 scripts/score_repos.py candidates.jsonl --top 10 --format markdown
    python3 scripts/score_repos.py batch1.jsonl batch2.jsonl --exclude-archived --format jsonl -o ranked.jsonl
    python3 scripts/score_repos.py --gh-search "crdt text editor" --language rust --min-stars 100 --top 10
"""

from __future__ import annotations

import argparse
import json
import math
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urlencode

MAX_LOG = math.log(100001.0)


def _sigmoid(x: float) -> float:
    """Sigmoid with steepness 5 centered at 0.5."""
    return 1.0 / (1.0 + math.exp(-5.0 * (x - 0.5)))


def _parse_iso(dt_str: str | None) -> datetime | None:
    if not dt_str:
        return None
    normalized = str(dt_str).strip().replace("Z", "+00:00")
    try:
        dt = datetime.fromisoformat(normalized)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc)
    except (ValueError, TypeError):
        return None


def _coerce_int(value: Any, default: int = 0) -> int:
    try:
        return max(int(value), 0)
    except (ValueError, TypeError):
        return default


def _coerce_float(value: Any, default: float = 0.0) -> float:
    try:
        return float(value)
    except (ValueError, TypeError):
        return default


def _has_license(rec: dict[str, Any]) -> bool:
    lic = rec.get("license")
    if lic is None:
        lic = rec.get("licenseInfo")
    if isinstance(lic, dict):
        key = str(lic.get("spdx_id") or lic.get("key") or lic.get("name") or "").strip().lower()
        return bool(key) and key not in ("noassertion", "none", "other")
    if isinstance(lic, bool):
        return lic
    if isinstance(lic, str):
        return bool(lic.strip()) and lic.strip().lower() not in ("none", "noassertion")
    return False


def _has_readme(rec: dict[str, Any]) -> bool:
    if "has_readme" in rec:
        return bool(rec["has_readme"])
    if "readme_excerpt" in rec:
        return bool(str(rec["readme_excerpt"] or "").strip())
    if "readme" in rec:
        return bool(str(rec["readme"] or "").strip())
    return False


def normalize_record(raw: dict[str, Any]) -> dict[str, Any]:
    """Normalize heterogeneous GitHub metadata keys into canonical fields."""
    repo_id = (
        raw.get("repo_id")
        or raw.get("full_name")
        or raw.get("nameWithOwner")
        or raw.get("name")
        or ""
    )
    repo_id = str(repo_id).strip()

    stars = _coerce_int(
        raw.get("stars", raw.get("stargazers_count", raw.get("stargazersCount", 0)))
    )
    forks = _coerce_int(
        raw.get("forks", raw.get("forks_count", raw.get("forksCount", 0)))
    )
    open_issues = _coerce_int(
        raw.get(
            "open_issues",
            raw.get("open_issues_count", raw.get("openIssuesCount", 0)),
        )
    )
    pushed_at = raw.get("pushed_at") or raw.get("pushedAt") or raw.get("updated_at")
    archived = bool(raw.get("archived", raw.get("isArchived", False)))

    rel_raw = raw.get("relevance_score", raw.get("relevance", 0.0))
    relevance = min(max(_coerce_float(rel_raw, 0.0), 0.0), 1.0)

    url = raw.get("url") or raw.get("html_url") or (
        f"https://github.com/{repo_id}" if "/" in repo_id else ""
    )

    normalized = dict(raw)
    normalized.update(
        {
            "repo_id": repo_id,
            "url": url,
            "stars": stars,
            "forks": forks,
            "open_issues": open_issues,
            "pushed_at": pushed_at,
            "archived": archived,
            "has_license": _has_license(raw),
            "has_readme": _has_readme(raw),
            "relevance_score": round(relevance, 4),
        }
    )
    return normalized


def deduplicate(records: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Deduplicate records by case-insensitive repo_id; later entries update earlier fields."""
    merged_by_id: dict[str, dict[str, Any]] = {}
    order: list[str] = []
    passthrough: list[dict[str, Any]] = []

    for rec in records:
        rid = str(rec.get("repo_id", "")).strip().lower()
        if not rid:
            passthrough.append(rec)
            continue
        if rid not in merged_by_id:
            order.append(rid)
            merged_by_id[rid] = dict(rec)
        else:
            prev = merged_by_id[rid]
            combined = dict(prev)
            for k, v in rec.items():
                if v not in (None, "", [], {}):
                    combined[k] = v
            merged_by_id[rid] = combined

    return [merged_by_id[rid] for rid in order] + passthrough


def compute_activity_score(rec: dict[str, Any], now: datetime) -> float:
    """Compute activity score in [0, 1]."""
    pushed = _parse_iso(rec.get("pushed_at"))
    if pushed is None:
        return _sigmoid(0.0)

    days_since_push = max((now - pushed).days, 0)
    recent_push = 1.0 if days_since_push < 90 else 0.0
    has_recent_commits = 1.0 if days_since_push < 180 else 0.0

    stars = max(_coerce_int(rec.get("stars", 0)), 1)
    open_issues = _coerce_int(rec.get("open_issues", 0))
    ratio = min(open_issues / stars, 1.0)
    issues_component = 1.0 - ratio

    raw = recent_push * 0.4 + has_recent_commits * 0.3 + issues_component * 0.3
    return _sigmoid(raw)


def compute_quality_score(rec: dict[str, Any]) -> float:
    """Compute quality score in [0, 1]."""
    stars = _coerce_int(rec.get("stars", 0))
    forks = _coerce_int(rec.get("forks", 0))

    star_comp = min(math.log(stars + 1) / MAX_LOG, 1.0) * 0.3
    fork_comp = min(math.log(forks + 1) / MAX_LOG, 1.0) * 0.2
    license_comp = 0.15 if rec.get("has_license") else 0.0
    readme_comp = 0.15 if rec.get("has_readme") else 0.0
    not_archived_comp = 0.2 if not rec.get("archived", False) else 0.0

    return min(star_comp + fork_comp + license_comp + readme_comp + not_archived_comp, 1.0)


def score_record(raw: dict[str, Any], now: datetime) -> dict[str, Any]:
    """Normalize and compute activity, quality, and composite scores."""
    rec = normalize_record(raw)
    activity = round(compute_activity_score(rec, now), 4)
    quality = round(compute_quality_score(rec), 4)
    relevance = rec["relevance_score"]
    composite = round(relevance * 0.4 + quality * 0.35 + activity * 0.25, 4)

    rec["activity_score"] = activity
    rec["quality_score"] = quality
    rec["composite_score"] = composite
    return rec


def build_gh_query(
    query: str,
    *,
    language: str | None = None,
    min_stars: int | None = None,
    topic: str | None = None,
) -> str:
    """Build qualified GitHub search query string."""
    parts = [query.strip()]
    if language:
        parts.append(f"language:{language.strip()}")
    if min_stars is not None and min_stars > 0:
        parts.append(f"stars:>={min_stars}")
    if topic:
        parts.append(f"topic:{topic.strip()}")
    return " ".join(p for p in parts if p)


def search_github_via_gh(
    query: str,
    *,
    language: str | None = None,
    min_stars: int | None = None,
    topic: str | None = None,
    sort: str = "stars",
    limit: int = 30,
) -> list[dict[str, Any]]:
    """Query GitHub search API through authenticated `gh` CLI."""
    if not shutil.which("gh"):
        raise RuntimeError("`gh` CLI not found on PATH; install GitHub CLI or pass a JSON/JSONL file.")
    qualified = build_gh_query(query, language=language, min_stars=min_stars, topic=topic)
    per_page = min(max(limit, 1), 100)
    params: dict[str, str | int] = {"q": qualified, "per_page": per_page}
    if sort in ("stars", "forks", "updated"):
        params["sort"] = sort
        params["order"] = "desc"
    endpoint = f"search/repositories?{urlencode(params)}"
    proc = subprocess.run(["gh", "api", endpoint], capture_output=True, text=True, timeout=30)
    if proc.returncode != 0:
        raise RuntimeError(f"gh api search failed: {proc.stderr.strip()}")
    data = json.loads(proc.stdout)
    items = data.get("items", []) if isinstance(data, dict) else []
    mapped: list[dict[str, Any]] = []
    for item in items[:limit]:
        if not isinstance(item, dict):
            continue
        mapped.append(
            {
                "repo_id": item.get("full_name", ""),
                "url": item.get("html_url", ""),
                "description": item.get("description") or "",
                "language": item.get("language") or "",
                "stars": item.get("stargazers_count", 0),
                "forks": item.get("forks_count", 0),
                "open_issues": item.get("open_issues_count", 0),
                "pushed_at": item.get("pushed_at"),
                "license": item.get("license"),
                "has_readme": bool(item.get("description")),
                "archived": bool(item.get("archived", False)),
                "relevance_score": 0.5,
            }
        )
    return mapped


def load_records(text: str) -> list[dict[str, Any]]:
    """Parse JSON array, JSON wrapper object (`repos`/`items`), or JSONL."""
    stripped = text.strip()
    if not stripped:
        return []

    try:
        parsed = json.loads(stripped)
        if isinstance(parsed, list):
            return [r for r in parsed if isinstance(r, dict)]
        if isinstance(parsed, dict):
            for key in ("repos", "items"):
                if isinstance(parsed.get(key), list):
                    return [r for r in parsed[key] if isinstance(r, dict)]
            return [parsed]
    except json.JSONDecodeError:
        pass

    records: list[dict[str, Any]] = []
    for line_no, line in enumerate(stripped.splitlines(), start=1):
        line = line.strip()
        if not line:
            continue
        try:
            obj = json.loads(line)
        except json.JSONDecodeError as exc:
            raise ValueError(f"Invalid JSON on line {line_no}: {exc}") from exc
        if not isinstance(obj, dict):
            raise ValueError(f"Expected JSON object on line {line_no}")
        records.append(obj)
    return records


def rank_repos(
    records: list[dict[str, Any]],
    *,
    now: datetime | None = None,
    exclude_archived: bool = False,
    min_stars: int | None = None,
    min_score: float | None = None,
    top: int | None = None,
) -> list[dict[str, Any]]:
    """Deduplicate, score, filter, and deterministically sort candidate repos."""
    reference_now = now or datetime.now(timezone.utc)
    normalized = [normalize_record(r) for r in records]
    unique = deduplicate(normalized)
    scored = [score_record(r, reference_now) for r in unique]

    filtered: list[dict[str, Any]] = []
    for rec in scored:
        if exclude_archived and rec["archived"]:
            continue
        if min_stars is not None and rec["stars"] < min_stars:
            continue
        if min_score is not None and rec["composite_score"] < min_score:
            continue
        filtered.append(rec)

    filtered.sort(
        key=lambda r: (
            -r["composite_score"],
            -r["stars"],
            str(r.get("repo_id", "")).lower(),
        )
    )

    if top is not None and top > 0:
        filtered = filtered[:top]
    return filtered


def format_markdown(records: list[dict[str, Any]]) -> str:
    """Render ranked repositories as a compact Markdown table."""
    lines = [
        "| Rank | Repo | Composite | Relevance | Quality | Activity | Stars | Archived |",
        "| :---: | :--- | :---: | :---: | :---: | :---: | :---: | :---: |",
    ]
    for idx, rec in enumerate(records, start=1):
        rid = rec.get("repo_id") or "(unknown)"
        url = rec.get("url") or ""
        label = f"[{rid}]({url})" if url else rid
        lines.append(
            f"| {idx} | {label} | {rec['composite_score']:.4f} | "
            f"{rec['relevance_score']:.2f} | {rec['quality_score']:.4f} | "
            f"{rec['activity_score']:.4f} | {rec['stars']:,} | "
            f"{'Yes' if rec['archived'] else 'No'} |"
        )
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Discover, merge, and score GitHub repos via composite_score (relevance*0.4 + quality*0.35 + activity*0.25)."
    )
    parser.add_argument(
        "inputs",
        nargs="*",
        help="Input JSON/JSONL file path(s), or '-' for stdin.",
    )
    parser.add_argument(
        "--gh-search",
        type=str,
        default=None,
        help="Discover candidate repos directly via `gh api search/repositories`.",
    )
    parser.add_argument("--language", type=str, default=None, help="Language qualifier for --gh-search.")
    parser.add_argument("--topic", type=str, default=None, help="Topic qualifier for --gh-search.")
    parser.add_argument(
        "--sort",
        choices=("stars", "forks", "updated", "best-match"),
        default="stars",
        help="Sort order for --gh-search (default: stars).",
    )
    parser.add_argument("--limit", type=int, default=30, help="Max results for --gh-search (default: 30).")
    parser.add_argument(
        "-o",
        "--output",
        type=Path,
        default=None,
        help="Optional output file path (defaults to stdout).",
    )
    parser.add_argument(
        "--format",
        choices=("markdown", "json", "jsonl"),
        default="markdown",
        help="Output format (default: markdown).",
    )
    parser.add_argument("--top", type=int, default=None, help="Limit output to top N ranked repositories.")
    parser.add_argument("--min-stars", type=int, default=None, help="Exclude repos with fewer than N stars.")
    parser.add_argument("--min-score", type=float, default=None, help="Exclude repos below composite_score.")
    parser.add_argument("--exclude-archived", action="store_true", help="Exclude archived repositories.")
    parser.add_argument(
        "--now",
        type=str,
        default=None,
        help="Optional ISO-8601 reference timestamp for deterministic activity scoring.",
    )
    args = parser.parse_args(argv)

    if not args.inputs and not args.gh_search:
        print("Error: provide at least one input file (or '-') or --gh-search.", file=sys.stderr)
        return 2

    now = _parse_iso(args.now) if args.now else datetime.now(timezone.utc)
    if args.now and now is None:
        print(f"Error: invalid --now timestamp: {args.now}", file=sys.stderr)
        return 2

    records: list[dict[str, Any]] = []
    if args.gh_search:
        try:
            records.extend(
                search_github_via_gh(
                    args.gh_search,
                    language=args.language,
                    min_stars=args.min_stars,
                    topic=args.topic,
                    sort=args.sort,
                    limit=args.limit,
                )
            )
        except RuntimeError as exc:
            print(f"Error: {exc}", file=sys.stderr)
            return 1

    for src in args.inputs:
        if src == "-":
            raw_text = sys.stdin.read()
        else:
            path = Path(src)
            if not path.is_file():
                print(f"Error: input file not found: {path}", file=sys.stderr)
                return 2
            raw_text = path.read_text(encoding="utf-8")
        try:
            records.extend(load_records(raw_text))
        except ValueError as exc:
            print(f"Error: {exc}", file=sys.stderr)
            return 2

    ranked = rank_repos(
        records,
        now=now,
        exclude_archived=args.exclude_archived,
        min_stars=args.min_stars,
        min_score=args.min_score,
        top=args.top,
    )

    if args.format == "markdown":
        rendered = format_markdown(ranked) + "\n"
    elif args.format == "json":
        rendered = json.dumps(ranked, indent=2, ensure_ascii=False) + "\n"
    else:
        rendered = "\n".join(json.dumps(r, ensure_ascii=False) for r in ranked) + (
            "\n" if ranked else ""
        )

    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(rendered, encoding="utf-8")
    else:
        sys.stdout.write(rendered)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
