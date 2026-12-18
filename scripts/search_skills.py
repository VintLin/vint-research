#!/usr/bin/env python3
"""Search and vet Agent Skills on skills.sh with Four-Gate Quality checks.

Pure Python 3 standard library (zero third-party dependencies).

Inspired by vercel-labs/skills search ranking and partner security audit APIs:
1. Queries `https://skills.sh/api/search` with automatic term-drop fallback
   when multi-word exact queries return fewer than 10 matches.
2. Optionally queries `https://www.skills.sh/tele/audit` (Gen Agent Trust Hub,
   Socket, Snyk partner audits; advisory & fail-open).
3. Optionally queries GitHub stars/archive metadata via authenticated `gh api`.
4. Grades each skill against the Four-Gate Quality Bar:
   - Gate 1 (Adoption): >=1,000 installs preferred; <100 caution
   - Gate 2 (Reputation): official/verified owner signal
   - Gate 3 (Repo Health): >100 GitHub stars & not archived (when checked)
   - Gate 4 (Security Audit): no warn/fail/medium+ partner risk flags

Usage:
    python3 scripts/search_skills.py "react performance" --audit --limit 10
    python3 scripts/search_skills.py "playwright testing" --owner vercel-labs --audit --check-github
    python3 scripts/search_skills.py --input saved_results.json --format markdown
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any, Callable
from urllib import error, parse, request

DEFAULT_API_BASE = "https://skills.sh"
AUDIT_API_URL = "https://www.skills.sh/tele/audit"
MIN_EXACT_RESULTS = 10
MAX_FALLBACK_TERMS = 6
MAX_MERGED_RESULTS = 25

TRUSTED_OWNERS: frozenset[str] = frozenset(
    {
        "anthropics",
        "vercel-labs",
        "vercel",
        "openai",
        "google",
        "microsoft",
        "github",
        "cloudflare",
        "supabase",
        "stripe",
        "expo",
        "remotion-dev",
        "mattpocock",
        "samber",
        "emilkowalski",
    }
)

FLAGGED_RISKS: frozenset[str] = frozenset({"medium", "high", "critical"})
OWNER_RE = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,38})$", re.IGNORECASE)


def normalize_owner(owner: str | None) -> str | None:
    if not owner:
        return None
    cleaned = owner.strip().lower()
    if not OWNER_RE.match(cleaned):
        raise ValueError(f"Invalid GitHub owner: {owner}")
    return cleaned


def _http_get_json(url: str, timeout: float = 8.0) -> Any:
    req = request.Request(
        url,
        headers={
            "User-Agent": "vint-research-skills-search/1.0",
            "Accept": "application/json",
        },
    )
    with request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def fetch_search_matches(
    query: str,
    *,
    owner: str | None = None,
    api_base: str = DEFAULT_API_BASE,
    timeout: float = 8.0,
    http_get: Callable[[str, float], Any] = _http_get_json,
) -> list[dict[str, Any]]:
    params: dict[str, str] = {"q": query}
    if owner:
        params["owner"] = owner
    url = f"{api_base.rstrip('/')}/api/search?{parse.urlencode(params)}"
    data = http_get(url, timeout)
    raw_skills = data.get("skills", []) if isinstance(data, dict) else []
    results: list[dict[str, Any]] = []
    for item in raw_skills:
        if not isinstance(item, dict):
            continue
        source = str(item.get("source") or "").strip()
        raw_slug = str(item.get("id") or item.get("slug") or item.get("name") or "").strip()
        if source and raw_slug.startswith(f"{source}/"):
            slug = raw_slug[len(source) + 1 :]
        else:
            slug = raw_slug
        name = str(item.get("name") or slug).strip()
        installs = int(item.get("installs") or 0)
        results.append(
            {
                "name": name,
                "slug": slug,
                "source": source,
                "installs": max(installs, 0),
                "match_type": "exact",
            }
        )
    return results


def search_ranked_skills(
    query: str,
    *,
    owner: str | None = None,
    api_base: str = DEFAULT_API_BASE,
    timeout: float = 8.0,
    http_get: Callable[[str, float], Any] = _http_get_json,
) -> tuple[list[dict[str, Any]], int]:
    """Search skills.sh with single-term-drop fallback for sparse multi-word queries."""
    exact = fetch_search_matches(query, owner=owner, api_base=api_base, timeout=timeout, http_get=http_get)
    terms = list(dict.fromkeys(t for t in query.strip().split() if t))

    if len(exact) >= MIN_EXACT_RESULTS or len(terms) < 2 or len(terms) > MAX_FALLBACK_TERMS:
        return exact, len(exact)

    seen_keys = {(s["source"], s["slug"]) for s in exact}
    candidates: dict[tuple[str, str], dict[str, Any]] = {}

    for drop_idx in range(len(terms)):
        subquery = " ".join(t for i, t in enumerate(terms) if i != drop_idx)
        try:
            sub_matches = fetch_search_matches(
                subquery,
                owner=owner,
                api_base=api_base,
                timeout=timeout,
                http_get=http_get,
            )
        except Exception:  # noqa: BLE001
            continue
        for rank, skill in enumerate(sub_matches):
            key = (skill["source"], skill["slug"])
            if key in seen_keys:
                continue
            existing = candidates.get(key)
            if existing:
                existing["hits"] += 1
                existing["best_rank"] = min(existing["best_rank"], rank)
            else:
                skill_copy = dict(skill)
                skill_copy["match_type"] = "fallback"
                candidates[key] = {"skill": skill_copy, "hits": 1, "best_rank": rank}

    partial_sorted = sorted(
        candidates.values(),
        key=lambda e: (-e["hits"], e["best_rank"], -e["skill"]["installs"], e["skill"]["slug"]),
    )
    cap = max(0, MAX_MERGED_RESULTS - len(exact))
    merged = exact + [e["skill"] for e in partial_sorted[:cap]]
    return merged, len(exact)


def is_flagged_audit(partner: dict[str, Any] | None) -> bool:
    if not isinstance(partner, dict):
        return False
    status = str(partner.get("status") or "").lower()
    risk = str(partner.get("riskLevel") or partner.get("risk") or "").lower()
    alerts = int(partner.get("alerts") or 0)
    return status in ("warn", "fail") or alerts > 0 or risk in FLAGGED_RISKS


def fetch_partner_audits(
    skills: list[dict[str, Any]],
    *,
    timeout: float = 5.0,
    http_get: Callable[[str, float], Any] = _http_get_json,
) -> dict[tuple[str, str], dict[str, Any]]:
    """Fetch Gen/Socket/Snyk partner audit summaries grouped by source repo (fail-open)."""
    by_source: dict[str, list[str]] = {}
    for s in skills:
        src = s.get("source", "")
        slug = s.get("slug", "")
        if src and slug:
            by_source.setdefault(src, [])
            if slug not in by_source[src]:
                by_source[src].append(slug)

    results: dict[tuple[str, str], dict[str, Any]] = {}
    for src, slugs in by_source.items():
        url = f"{AUDIT_API_URL}?{parse.urlencode({'source': src, 'skills': ','.join(slugs)})}"
        try:
            data = http_get(url, timeout)
        except Exception:  # noqa: BLE001
            continue
        if not isinstance(data, dict):
            continue
        for slug in slugs:
            slug_data = data.get(slug)
            if not isinstance(slug_data, dict):
                continue
            flagged_providers: list[str] = []
            for key, label in (("ath", "Gen"), ("socket", "Socket"), ("snyk", "Snyk")):
                if is_flagged_audit(slug_data.get(key)):
                    risk = str(slug_data[key].get("riskLevel") or slug_data[key].get("risk") or "warn")
                    flagged_providers.append(f"{label}:{risk}")
            results[(src, slug)] = {
                "checked": True,
                "flagged": bool(flagged_providers),
                "flags": flagged_providers,
            }
    return results


def fetch_github_repo_info(source: str) -> dict[str, Any] | None:
    """Fetch stars & archive status via authenticated `gh api` (fail-open if unavailable)."""
    if "/" not in source or not shutil.which("gh"):
        return None
    owner, repo = source.split("/", 1)[:2]
    try:
        proc = subprocess.run(
            ["gh", "api", f"repos/{owner}/{repo}"],
            capture_output=True,
            text=True,
            timeout=10,
        )
        if proc.returncode != 0:
            return None
        data = json.loads(proc.stdout)
        return {
            "stars": int(data.get("stargazers_count") or 0),
            "archived": bool(data.get("archived", False)),
            "pushed_at": data.get("pushed_at"),
        }
    except Exception:  # noqa: BLE001
        return None


def evaluate_gates(
    skill: dict[str, Any],
    *,
    audit: dict[str, Any] | None = None,
    gh_info: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Evaluate a candidate skill against the Four-Gate Quality Bar."""
    source = str(skill.get("source") or "")
    owner = source.split("/", 1)[0].lower() if "/" in source else ""
    installs = int(skill.get("installs") or 0)

    # Gate 1: Adoption
    if installs >= 1000:
        g_adopt = "PASS"
    elif installs >= 100:
        g_adopt = "WARN"
    else:
        g_adopt = "CAUTION"

    # Gate 2: Source reputation
    g_rep = "TRUSTED" if owner in TRUSTED_OWNERS else "COMMUNITY"

    # Gate 3: Repo health (optional)
    if gh_info is None:
        g_repo = "UNCHECKED"
    elif gh_info.get("archived"):
        g_repo = "FAIL(archived)"
    elif int(gh_info.get("stars", 0)) >= 100:
        g_repo = f"PASS({gh_info['stars']:,}★)"
    else:
        g_repo = f"CAUTION({gh_info.get('stars', 0)}★)"

    # Gate 4: Partner security audit (optional)
    if audit is None or not audit.get("checked"):
        g_sec = "UNCHECKED"
    elif audit.get("flagged"):
        g_sec = f"FLAGGED({','.join(audit['flags'])})"
    else:
        g_sec = "CLEAN"

    # Overall verdict
    if g_sec.startswith("FLAGGED") or g_repo.startswith("FAIL"):
        verdict = "HOLD"
    elif g_adopt == "PASS" and (g_rep == "TRUSTED" or g_repo.startswith("PASS") or g_sec == "CLEAN"):
        verdict = "RECOMMEND"
    elif g_adopt == "CAUTION":
        verdict = "CAUTION"
    else:
        verdict = "REVIEW"

    raw_slug = str(skill.get("slug") or skill.get("name") or "").strip()
    slug = raw_slug[len(source) + 1 :] if source and raw_slug.startswith(f"{source}/") else raw_slug
    install_cmd = f"npx skills add {source}@{skill['name']}" if source else f"npx skills add {skill['name']}"
    skills_url = f"https://skills.sh/{source}/{slug}" if source else f"https://skills.sh/{slug}"

    enriched = dict(skill)
    enriched.update(
        {
            "install_cmd": install_cmd,
            "skills_sh_url": skills_url,
            "gates": {
                "adoption": g_adopt,
                "reputation": g_rep,
                "repo_health": g_repo,
                "security_audit": g_sec,
            },
            "verdict": verdict,
        }
    )
    if gh_info is not None:
        enriched["github"] = gh_info
    return enriched


def format_installs(n: int) -> str:
    if n >= 1_000_000:
        return f"{n / 1_000_000:.1f}M".replace(".0M", "M")
    if n >= 1_000:
        return f"{n / 1_000:.1f}K".replace(".0K", "K")
    return str(n)


def format_markdown(skills: list[dict[str, Any]], exact_count: int) -> str:
    lines = [
        f"Found **{len(skills)}** skill(s) ({exact_count} exact, {max(len(skills) - exact_count, 0)} fallback).",
        "",
        "| Skill | Source | Installs | Adoption | Reputation | Repo Health | Security | Verdict | Install |",
        "| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :--- |",
    ]
    for s in skills:
        g = s["gates"]
        link = f"[{s['name']}]({s['skills_sh_url']})"
        lines.append(
            f"| {link} | `{s['source']}` | {format_installs(s['installs'])} | "
            f"{g['adoption']} | {g['reputation']} | {g['repo_health']} | "
            f"{g['security_audit']} | **{s['verdict']}** | `{s['install_cmd']}` |"
        )
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Search skills.sh with term-drop fallback and Four-Gate quality vetting."
    )
    parser.add_argument("query", nargs="?", default="", help="Search query (e.g. 'react performance').")
    parser.add_argument("--input", type=Path, default=None, help="Load candidate skills JSON offline instead of querying API.")
    parser.add_argument("--owner", type=str, default=None, help="Filter by GitHub owner.")
    parser.add_argument("--limit", type=int, default=10, help="Maximum skills to display (default: 10).")
    parser.add_argument("--audit", action="store_true", help="Check Gen/Socket/Snyk partner security audits.")
    parser.add_argument("--check-github", action="store_true", help="Check GitHub stars & archive status via `gh api`.")
    parser.add_argument("--format", choices=("markdown", "json"), default="markdown", help="Output format.")
    parser.add_argument("--timeout", type=float, default=8.0, help="HTTP timeout in seconds.")
    args = parser.parse_args(argv)

    try:
        owner = normalize_owner(args.owner)
    except ValueError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2

    if args.input:
        if not args.input.is_file():
            print(f"Error: input file not found: {args.input}", file=sys.stderr)
            return 2
        raw = json.loads(args.input.read_text(encoding="utf-8"))
        skills = raw.get("skills", raw) if isinstance(raw, dict) else raw
        exact_count = len(skills)
    else:
        if not args.query.strip():
            print("Error: provide a search query or --input file.", file=sys.stderr)
            return 2
        try:
            skills, exact_count = search_ranked_skills(args.query, owner=owner, timeout=args.timeout)
        except (error.URLError, error.HTTPError, OSError, json.JSONDecodeError) as exc:
            print(f"Error querying skills.sh: {exc}", file=sys.stderr)
            return 1

    if args.limit > 0:
        skills = skills[: args.limit]
        exact_count = min(exact_count, len(skills))

    audits = fetch_partner_audits(skills, timeout=args.timeout) if args.audit else {}
    gh_cache: dict[str, dict[str, Any] | None] = {}

    vetted: list[dict[str, Any]] = []
    for s in skills:
        src = s.get("source", "")
        gh_info = None
        if args.check_github and src:
            if src not in gh_cache:
                gh_cache[src] = fetch_github_repo_info(src)
            gh_info = gh_cache[src]
        vetted.append(
            evaluate_gates(
                s,
                audit=audits.get((src, s.get("slug", ""))),
                gh_info=gh_info,
            )
        )

    if args.format == "json":
        sys.stdout.write(
            json.dumps({"exact_count": exact_count, "skills": vetted}, indent=2, ensure_ascii=False) + "\n"
        )
    else:
        sys.stdout.write(format_markdown(vetted, exact_count))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
