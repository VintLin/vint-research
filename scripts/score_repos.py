#!/usr/bin/env python3
"""Deterministic GitHub repository scorer and ranker for vint-research.

Pure Python 3 standard library (zero third-party dependencies).

Formula:
    activity_score  = sigmoid((days_since_push < 90)*0.4 + (days_since_push < 180)*0.3 + (1 - min(open_issues / max(stars, 1), 1.0))*0.3)
    quality_score   = min(norm_log(stars)*0.3 + norm_log(forks)*0.2 + has_license*0.15 + has_readme*0.15 + not_archived*0.2, 1.0)
    composite_score = relevance * 0.40 + quality * 0.35 + activity * 0.25

Supports JSON arrays, JSON objects with `repos`/`items`, and JSONL inputs,
including both custom fields and GitHub API / `gh` CLI field names.

Usage:
    python3 scripts/score_repos.py candidates.jsonl --top 10 --format markdown
    python3 scripts/score_repos.py candidates.json --exclude-archived --format jsonl -o ranked.jsonl
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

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
    """Deduplicate records by case-insensitive repo_id; later entries win."""
    latest_index: dict[str, int] = {}
    passthrough: list[dict[str, Any]] = []
    indexed: list[dict[str, Any]] = []

    for rec in records:
        rid = str(rec.get("repo_id", "")).strip().lower()
        if not rid:
            passthrough.append(rec)
            continue
        latest_index[rid] = len(indexed)
        indexed.append(rec)

    kept_indices = sorted(latest_index.values())
    return [indexed[i] for i in kept_indices] + passthrough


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


def load_records(text: str) -> list[dict[str, Any]]:
    """Parse JSON array, JSON wrapper object (`repos`/`items`), or JSONL."""
    stripped = text.strip()
    if not stripped:
        return []

    # Try full JSON first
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

    # Fall back to JSONL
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
        description="Compute composite_score (relevance*0.4 + quality*0.35 + activity*0.25) and rank GitHub repos."
    )
    parser.add_argument(
        "input",
        help="Input JSON or JSONL file path, or '-' to read from stdin.",
    )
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
    parser.add_argument(
        "--top",
        type=int,
        default=None,
        help="Limit output to top N ranked repositories.",
    )
    parser.add_argument(
        "--min-stars",
        type=int,
        default=None,
        help="Exclude repositories with fewer than N stars.",
    )
    parser.add_argument(
        "--min-score",
        type=float,
        default=None,
        help="Exclude repositories with composite_score below this threshold.",
    )
    parser.add_argument(
        "--exclude-archived",
        action="store_true",
        help="Exclude archived repositories.",
    )
    parser.add_argument(
        "--now",
        type=str,
        default=None,
        help="Optional ISO-8601 reference timestamp for deterministic activity scoring.",
    )
    args = parser.parse_args(argv)

    if args.input == "-":
        raw_text = sys.stdin.read()
    else:
        path = Path(args.input)
        if not path.is_file():
            print(f"Error: input file not found: {path}", file=sys.stderr)
            return 2
        raw_text = path.read_text(encoding="utf-8")

    now = _parse_iso(args.now) if args.now else datetime.now(timezone.utc)
    if args.now and now is None:
        print(f"Error: invalid --now timestamp: {args.now}", file=sys.stderr)
        return 2

    try:
        records = load_records(raw_text)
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
