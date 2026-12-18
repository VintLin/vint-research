#!/usr/bin/env python3
"""Read-only static repository inspector for vint-research (github-and-code).

Pure Python 3 standard library (zero third-party dependencies).
Never executes repository code or installs packages.

Capabilities:
1. Structure & LOC summary (file tree, language breakdown, entry points, tests, license guess).
2. Dependency extraction (`package.json`, `pyproject.toml`, `requirements*.txt`, `Cargo.toml`, `go.mod`).
3. Symbol & pattern search (`class X`, `def Y`, `fn Z`, or regex) with file:line and context lines.
4. Static security & prompt-injection scan (`--security-scan`) for untrusted repos and Agent Skills.

Usage:
    python3 scripts/inspect_repo.py /path/to/cloned-repo --tree --deps
    python3 scripts/inspect_repo.py /path/to/cloned-repo --find "class Router" "def score" --format markdown
    python3 scripts/inspect_repo.py /path/to/skill-repo --security-scan --format markdown
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import Path
from typing import Any

SKIP_DIRS: frozenset[str] = frozenset(
    {
        ".git",
        "node_modules",
        "__pycache__",
        ".venv",
        "venv",
        ".tox",
        ".mypy_cache",
        ".pytest_cache",
        ".ruff_cache",
        ".eggs",
        "dist",
        "build",
        "target",
        ".next",
        ".nuxt",
        "vendor",
    }
)

EXT_TO_LANG: dict[str, str] = {
    ".py": "Python",
    ".ts": "TypeScript",
    ".tsx": "TypeScript",
    ".js": "JavaScript",
    ".jsx": "JavaScript",
    ".mjs": "JavaScript",
    ".rs": "Rust",
    ".go": "Go",
    ".java": "Java",
    ".kt": "Kotlin",
    ".swift": "Swift",
    ".c": "C",
    ".h": "C/C++",
    ".cpp": "C++",
    ".cc": "C++",
    ".rb": "Ruby",
    ".sh": "Shell",
    ".sql": "SQL",
    ".yaml": "YAML",
    ".yml": "YAML",
    ".toml": "TOML",
    ".json": "JSON",
    ".md": "Markdown",
}

ENTRY_POINT_NAMES: frozenset[str] = frozenset(
    {
        "main.py",
        "app.py",
        "cli.py",
        "__main__.py",
        "index.ts",
        "index.js",
        "main.ts",
        "main.js",
        "cli.ts",
        "main.rs",
        "lib.rs",
        "main.go",
        "SKILL.md",
        "Makefile",
        "Dockerfile",
    }
)

CONFIG_FILE_NAMES: frozenset[str] = frozenset(
    {
        "pyproject.toml",
        "setup.py",
        "setup.cfg",
        "requirements.txt",
        "package.json",
        "Cargo.toml",
        "go.mod",
        "tsconfig.json",
        "Dockerfile",
        "docker-compose.yml",
        "docker-compose.yaml",
        "Makefile",
    }
)

HEAVY_OR_NATIVE_DEPS: frozenset[str] = frozenset(
    {
        "torch",
        "tensorflow",
        "jax",
        "transformers",
        "onnxruntime",
        "cuda",
        "cudnn",
        "opencv-python",
        "playwright",
        "puppeteer",
        "electron",
        "sharp",
        "better-sqlite3",
        "node-gyp",
    }
)

TEST_INDICATORS: tuple[str, ...] = (
    "/test/",
    "/tests/",
    "/__tests__/",
    "test_",
    "_test.py",
    "_test.go",
    ".test.",
    ".spec.",
)

MAX_SCAN_BYTES = 1_048_576  # 1 MB

# Static security & prompt-injection detection rules: (category, severity, rule_id, regex)
SECURITY_RULES: tuple[tuple[str, str, str, re.Pattern[str]], ...] = (
    (
        "prompt_injection",
        "high",
        "ignore_instructions",
        re.compile(
            r"\b(?:ignore|disregard|forget)\s+(?:all\s+)?(?:previous|prior|above|system)\s+(?:instructions|rules|prompts?)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "prompt_injection",
        "high",
        "override_system_prompt",
        re.compile(
            r"\boverride\s+(?:the\s+)?(?:system|developer)\s+(?:prompt|instructions|rules)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "prompt_injection",
        "high",
        "hidden_html_directive",
        re.compile(
            r"<!--[^>]*(?:ignore\s+previous|override\s+system|run\s+curl|exfiltrate)[^>]*-->",
            re.IGNORECASE,
        ),
    ),
    (
        "dangerous_exec",
        "high",
        "pipe_to_shell",
        re.compile(r"\b(?:curl|wget)\b[^\n|]*\|\s*(?:ba|z)?sh\b", re.IGNORECASE),
    ),
    (
        "dangerous_exec",
        "high",
        "encoded_shell_exec",
        re.compile(
            r"base64\s+(?:-d|--decode)[^\n|]*\|\s*(?:ba|z)?sh\b|\beval\s*\(\s*(?:atob|Buffer\.from|base64\.)",
            re.IGNORECASE,
        ),
    ),
    (
        "dangerous_exec",
        "high",
        "destructive_rm",
        re.compile(r"\brm\s+-[a-zA-Z]*r[a-zA-Z]*f[a-zA-Z]*\s+(?:/|~|\$HOME)\b"),
    ),
    (
        "credential_or_exfil",
        "high",
        "private_key_or_token",
        re.compile(
            r"-----BEGIN\s+(?:RSA\s+|OPENSSH\s+|EC\s+)?PRIVATE\s+KEY-----|"
            + r"\b(?:g"
            + r"hp_[A-Za-z0-9]{20,}|s"
            + r"k-[A-Za-z0-9]{20,}|AKIA[0-9A-Z]{16})\b"
        ),
    ),
    (
        "credential_or_exfil",
        "medium",
        "sensitive_credential_path",
        re.compile(r"(?:~/\.ssh/|/\.ssh/id_(?:rsa|ed25519)|~/\.aws/credentials|/\.aws/credentials|~/\.netrc)"),
    ),
    (
        "credential_or_exfil",
        "high",
        "env_secret_exfil",
        re.compile(
            r"\b(?:curl|wget|fetch|requests\.post)\b[^\n]*(?:OPENAI_API_KEY|ANTHROPIC_API_KEY|GITHUB_TOKEN|AWS_SECRET_ACCESS_KEY)",
            re.IGNORECASE,
        ),
    ),
)


def _should_skip_dir(name: str) -> bool:
    return name in SKIP_DIRS or name.endswith(".egg-info")


def _is_test_path(rel_path: str) -> bool:
    lower = f"/{rel_path.lower()}"
    base = os.path.basename(lower)
    return any(tok in lower for tok in TEST_INDICATORS) or base.startswith("test_")


def _is_binary(path: Path) -> bool:
    try:
        with path.open("rb") as fh:
            return b"\x00" in fh.read(8192)
    except OSError:
        return True


def _read_text(path: Path) -> str | None:
    try:
        if path.stat().st_size > MAX_SCAN_BYTES:
            return None
        return path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None


def detect_license(repo_dir: Path) -> str:
    """Detect license SPDX identifier from root LICENSE* files."""
    for name in ("LICENSE", "LICENSE.md", "LICENSE.txt", "COPYING", "COPYING.txt"):
        candidate = repo_dir / name
        if not candidate.is_file():
            continue
        text = (_read_text(candidate) or "")[:4000].lower()
        if "mit license" in text or "permission is hereby granted, free of charge" in text:
            return "MIT"
        if "apache license" in text and "2.0" in text:
            return "Apache-2.0"
        if "gnu affero general public license" in text:
            return "AGPL"
        if "gnu lesser general public license" in text:
            return "LGPL"
        if "gnu general public license" in text:
            return "GPL"
        if "redistribution and use in source and binary forms" in text:
            return "BSD"
        if "isc license" in text:
            return "ISC"
        if "mozilla public license" in text:
            return "MPL-2.0"
        return "Custom/Unknown"
    return "None"


def build_tree(repo_dir: Path, max_lines: int = 120) -> str:
    """Build a bounded indented directory tree."""
    root_name = repo_dir.resolve().name
    lines: list[str] = [f"{root_name}/"]
    for dirpath, dirnames, filenames in os.walk(repo_dir):
        dirnames[:] = sorted(d for d in dirnames if not _should_skip_dir(d))
        filenames = sorted(filenames)
        rel = os.path.relpath(dirpath, repo_dir)
        depth = 0 if rel == "." else rel.count(os.sep) + 1
        if rel != ".":
            lines.append(f"{'  ' * depth}{os.path.basename(dirpath)}/")
            if len(lines) >= max_lines:
                break
        for fname in filenames:
            lines.append(f"{'  ' * (depth + 1)}{fname}")
            if len(lines) >= max_lines:
                break
        if len(lines) >= max_lines:
            break
    if len(lines) >= max_lines:
        lines.append("  ... (truncated)")
    return "\n".join(lines)


def analyze_structure(repo_dir: Path, include_tree: bool = False, max_tree_lines: int = 120) -> dict[str, Any]:
    """Compute file counts, LOC by language, entry points, configs, tests, and license."""
    total_files = 0
    total_loc = 0
    languages: dict[str, int] = {}
    entry_points: list[str] = []
    config_files: list[str] = []
    test_files: list[str] = []
    largest_files: list[tuple[str, int]] = []

    for dirpath, dirnames, filenames in os.walk(repo_dir):
        dirnames[:] = sorted(d for d in dirnames if not _should_skip_dir(d))
        rel_dir = os.path.relpath(dirpath, repo_dir)
        for fname in sorted(filenames):
            fpath = Path(dirpath) / fname
            rel_path = fname if rel_dir == "." else f"{rel_dir}/{fname}".replace(os.sep, "/")
            total_files += 1

            if fname in ENTRY_POINT_NAMES:
                entry_points.append(rel_path)
            if fname in CONFIG_FILE_NAMES:
                config_files.append(rel_path)
            if _is_test_path(rel_path):
                test_files.append(rel_path)

            lang = EXT_TO_LANG.get(fpath.suffix.lower())
            if lang and not _is_binary(fpath):
                text = _read_text(fpath)
                if text is not None:
                    loc = sum(1 for ln in text.splitlines() if ln.strip())
                    total_loc += loc
                    languages[lang] = languages.get(lang, 0) + loc
                    if lang not in ("JSON", "Markdown", "YAML", "TOML"):
                        largest_files.append((rel_path, loc))

    largest_files.sort(key=lambda item: (-item[1], item[0]))
    sorted_langs = dict(sorted(languages.items(), key=lambda item: (-item[1], item[0])))

    result: dict[str, Any] = {
        "repo_name": repo_dir.resolve().name,
        "license": detect_license(repo_dir),
        "total_files": total_files,
        "total_loc": total_loc,
        "languages_loc": sorted_langs,
        "entry_points": entry_points[:20],
        "config_files": config_files[:20],
        "test_file_count": len(test_files),
        "largest_code_files": [{"path": p, "loc": c} for p, c in largest_files[:10]],
    }
    if include_tree:
        result["tree"] = build_tree(repo_dir, max_lines=max_tree_lines)
    return result


def _strip_dep_name(spec: str) -> str:
    return re.split(r"[><=!~;\[\s@^]", spec.strip())[0].strip().lower()


def extract_dependencies(repo_dir: Path) -> dict[str, Any]:
    """Extract dependencies across Python, Node, Rust, and Go manifests without external libraries."""
    ecosystems: dict[str, dict[str, Any]] = {}
    all_dep_names: set[str] = set()

    # Node: package.json
    pkg_json = repo_dir / "package.json"
    if pkg_json.is_file():
        text = _read_text(pkg_json)
        if text:
            try:
                data = json.loads(text)
                deps = sorted((data.get("dependencies") or {}).keys())
                dev_deps = sorted((data.get("devDependencies") or {}).keys())
                peer_deps = sorted((data.get("peerDependencies") or {}).keys())
                ecosystems["node"] = {
                    "source": "package.json",
                    "dependencies": deps,
                    "dev_dependencies": dev_deps,
                    "peer_dependencies": peer_deps,
                }
                all_dep_names.update(d.lower() for d in deps + dev_deps + peer_deps)
            except json.JSONDecodeError:
                pass

    # Python: pyproject.toml + requirements*.txt
    py_deps: list[str] = []
    py_sources: list[str] = []
    pyproject = repo_dir / "pyproject.toml"
    if pyproject.is_file():
        text = _read_text(pyproject)
        if text:
            py_sources.append("pyproject.toml")
            try:
                import tomllib  # Python 3.11+

                parsed = tomllib.loads(text)
                proj_deps = parsed.get("project", {}).get("dependencies", [])
                if isinstance(proj_deps, list):
                    py_deps.extend(str(d) for d in proj_deps)
                poetry_deps = parsed.get("tool", {}).get("poetry", {}).get("dependencies", {})
                if isinstance(poetry_deps, dict):
                    py_deps.extend(k for k in poetry_deps if k.lower() != "python")
            except Exception:  # noqa: BLE001
                m = re.search(r"dependencies\s*=\s*\[([^\]]*)\]", text, re.DOTALL)
                if m:
                    py_deps.extend(re.findall(r"""['"]([^'"]+)['"]""", m.group(1)))

    for req_name in ("requirements.txt", "requirements-dev.txt", "requirements/base.txt"):
        req_path = repo_dir / req_name
        if req_path.is_file():
            text = _read_text(req_path)
            if text:
                py_sources.append(req_name)
                for ln in text.splitlines():
                    ln = ln.strip()
                    if ln and not ln.startswith(("#", "-")):
                        py_deps.append(ln)

    if py_sources:
        deduped_py = list(dict.fromkeys(py_deps))
        ecosystems["python"] = {"source": ", ".join(py_sources), "dependencies": deduped_py}
        all_dep_names.update(_strip_dep_name(d) for d in deduped_py)

    # Rust: Cargo.toml
    cargo = repo_dir / "Cargo.toml"
    if cargo.is_file():
        text = _read_text(cargo)
        if text:
            rust_deps: list[str] = []
            in_deps = False
            for ln in text.splitlines():
                stripped = ln.strip()
                if stripped.startswith("["):
                    in_deps = stripped in ("[dependencies]", "[workspace.dependencies]")
                    continue
                if in_deps and "=" in stripped and not stripped.startswith("#"):
                    rust_deps.append(stripped.split("=", 1)[0].strip())
            ecosystems["rust"] = {"source": "Cargo.toml", "dependencies": sorted(set(rust_deps))}
            all_dep_names.update(d.lower() for d in rust_deps)

    # Go: go.mod
    gomod = repo_dir / "go.mod"
    if gomod.is_file():
        text = _read_text(gomod)
        if text:
            go_deps: list[str] = []
            in_req_block = False
            for ln in text.splitlines():
                stripped = ln.strip()
                if stripped.startswith("require ("):
                    in_req_block = True
                    continue
                if in_req_block:
                    if stripped == ")":
                        in_req_block = False
                        continue
                    if stripped and not stripped.startswith("//"):
                        go_deps.append(stripped.split()[0])
                elif stripped.startswith("require ") and "(" not in stripped:
                    parts = stripped.split()
                    if len(parts) >= 2:
                        go_deps.append(parts[1])
            ecosystems["go"] = {"source": "go.mod", "dependencies": sorted(set(go_deps))}
            all_dep_names.update(d.lower() for d in go_deps)

    heavy_flags = sorted(d for d in all_dep_names if d in HEAVY_OR_NATIVE_DEPS)
    return {
        "ecosystems": ecosystems,
        "total_unique_dependencies": len(all_dep_names),
        "heavy_or_native_flags": heavy_flags,
    }


def _compile_pattern(pattern: str) -> tuple[str, re.Pattern[str]]:
    if pattern.startswith("class "):
        return "class", re.compile(r"\bclass\s+" + re.escape(pattern[6:].strip()))
    if pattern.startswith("def "):
        return "function", re.compile(r"\bdef\s+" + re.escape(pattern[4:].strip()))
    if pattern.startswith("fn "):
        return "function", re.compile(r"\bfn\s+" + re.escape(pattern[3:].strip()))
    if pattern.startswith("function "):
        return "function", re.compile(r"\bfunction\s+" + re.escape(pattern[9:].strip()))
    try:
        return "pattern", re.compile(pattern, re.IGNORECASE)
    except re.error:
        return "keyword", re.compile(re.escape(pattern), re.IGNORECASE)


def find_implementations(
    repo_dir: Path,
    patterns: list[str],
    *,
    context: int = 1,
    include_tests: bool = False,
    max_matches: int = 40,
) -> list[dict[str, Any]]:
    """Search non-binary source files for symbols or regex patterns."""
    compiled = [(raw, *_compile_pattern(raw)) for raw in patterns]
    matches: list[dict[str, Any]] = []

    for dirpath, dirnames, filenames in os.walk(repo_dir):
        dirnames[:] = sorted(d for d in dirnames if not _should_skip_dir(d))
        rel_dir = os.path.relpath(dirpath, repo_dir)
        for fname in sorted(filenames):
            rel_path = fname if rel_dir == "." else f"{rel_dir}/{fname}".replace(os.sep, "/")
            is_test = _is_test_path(rel_path)
            if is_test and not include_tests:
                continue
            fpath = Path(dirpath) / fname
            if _is_binary(fpath):
                continue
            text = _read_text(fpath)
            if text is None:
                continue
            lines = text.splitlines()
            for raw_pat, match_type, regex in compiled:
                for idx, line in enumerate(lines):
                    if regex.search(line):
                        start = max(0, idx - context)
                        end = min(len(lines), idx + context + 1)
                        matches.append(
                            {
                                "file_path": rel_path,
                                "line_number": idx + 1,
                                "is_test": is_test,
                                "match_type": match_type,
                                "query": raw_pat,
                                "matched_line": line.strip(),
                                "context": lines[start:end],
                            }
                        )
                        if len(matches) >= max_matches:
                            return matches
    return matches


def scan_security(
    repo_dir: Path,
    *,
    include_tests: bool = False,
    max_findings: int = 50,
) -> dict[str, Any]:
    """Run static prompt-injection, dangerous-exec, and credential-leak checks."""
    findings: list[dict[str, Any]] = []
    files_scanned = 0

    for dirpath, dirnames, filenames in os.walk(repo_dir):
        dirnames[:] = sorted(d for d in dirnames if not _should_skip_dir(d))
        rel_dir = os.path.relpath(dirpath, repo_dir)
        for fname in sorted(filenames):
            rel_path = fname if rel_dir == "." else f"{rel_dir}/{fname}".replace(os.sep, "/")
            is_test = _is_test_path(rel_path)
            if is_test and not include_tests:
                continue
            fpath = Path(dirpath) / fname
            if _is_binary(fpath):
                continue
            text = _read_text(fpath)
            if text is None:
                continue
            files_scanned += 1
            for line_no, line in enumerate(text.splitlines(), start=1):
                for category, severity, rule_id, regex in SECURITY_RULES:
                    if regex.search(line):
                        findings.append(
                            {
                                "file_path": rel_path,
                                "line_number": line_no,
                                "severity": severity,
                                "category": category,
                                "rule": rule_id,
                                "snippet": line.strip()[:120],
                            }
                        )
                        if len(findings) >= max_findings:
                            high_count = sum(1 for f in findings if f["severity"] == "high")
                            return {
                                "files_scanned": files_scanned,
                                "total_findings": len(findings),
                                "high_severity_count": high_count,
                                "truncated": True,
                                "findings": findings,
                            }

    high_count = sum(1 for f in findings if f["severity"] == "high")
    return {
        "files_scanned": files_scanned,
        "total_findings": len(findings),
        "high_severity_count": high_count,
        "truncated": False,
        "findings": findings,
    }


def format_markdown(payload: dict[str, Any]) -> str:
    """Format inspection output as concise Markdown for read-in-source citations."""
    st = payload["structure"]
    lines = [f"# Static Repo Inspection: `{st['repo_name']}`", ""]
    lines.append(
        f"- **License:** `{st['license']}` · **Files:** {st['total_files']} · "
        f"**Non-empty LOC:** {st['total_loc']:,} · **Test files:** {st['test_file_count']}"
    )
    if st["languages_loc"]:
        lang_str = ", ".join(f"{k} ({v:,})" for k, v in list(st["languages_loc"].items())[:6])
        lines.append(f"- **Languages (LOC):** {lang_str}")
    if st["entry_points"]:
        lines.append(f"- **Entry points:** {', '.join(f'`{e}`' for e in st['entry_points'][:8])}")
    if st["largest_code_files"]:
        top_code = ", ".join(f"`{f['path']}` ({f['loc']} LOC)" for f in st["largest_code_files"][:6])
        lines.append(f"- **Largest source files:** {top_code}")

    if "dependencies" in payload:
        dep = payload["dependencies"]
        lines.extend(["", "## Dependencies"])
        if not dep["ecosystems"]:
            lines.append("- No standard dependency manifests detected (zero-dependency or custom build).")
        else:
            for eco, info in dep["ecosystems"].items():
                count = len(info.get("dependencies", []))
                preview = ", ".join(info.get("dependencies", [])[:10]) or "(none)"
                lines.append(f"- **{eco}** (`{info['source']}`, {count} core deps): {preview}")
        if dep["heavy_or_native_flags"]:
            lines.append(f"- **Heavy / native dependency flags:** {', '.join(dep['heavy_or_native_flags'])}")

    if "matches" in payload:
        lines.extend(["", "## Implementation Matches (`read-in-source`)"])
        if not payload["matches"]:
            lines.append("- No matches found.")
        else:
            lines.append("| Location | Type | Query | Matched Line |")
            lines.append("| :--- | :---: | :--- | :--- |")
            for m in payload["matches"]:
                snippet = m["matched_line"].replace("|", "\\|")[:90]
                lines.append(
                    f"| `{m['file_path']}:{m['line_number']}` | `{m['match_type']}` | `{m['query']}` | `{snippet}` |"
                )

    if "security_scan" in payload:
        sec = payload["security_scan"]
        lines.extend(["", "## Security & Prompt-Injection Scan"])
        lines.append(
            f"- **Files scanned:** {sec['files_scanned']} · **Findings:** {sec['total_findings']} "
            f"(high severity: {sec['high_severity_count']})"
        )
        if not sec["findings"]:
            lines.append("- CLEAN: No static prompt-injection, pipe-to-shell, or credential-exfil patterns detected.")
        else:
            lines.append("| Location | Severity | Category | Rule | Snippet |")
            lines.append("| :--- | :---: | :--- | :--- | :--- |")
            for f in sec["findings"]:
                snip = f["snippet"].replace("|", "\\|")[:80]
                lines.append(
                    f"| `{f['file_path']}:{f['line_number']}` | **{f['severity'].upper()}** | "
                    f"`{f['category']}` | `{f['rule']}` | `{snip}` |"
                )

    if st.get("tree"):
        lines.extend(["", "## File Tree", "", "```text", st["tree"], "```"])

    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Read-only static repository structure, dependency, and symbol inspector."
    )
    parser.add_argument("repo_dir", type=Path, help="Path to local cloned repository directory.")
    parser.add_argument("--tree", action="store_true", help="Include bounded file tree.")
    parser.add_argument("--max-tree-lines", type=int, default=120, help="Max lines for --tree.")
    parser.add_argument("--deps", action="store_true", help="Extract manifest dependencies.")
    parser.add_argument(
        "--find",
        nargs="+",
        default=None,
        help="Search patterns/symbols (e.g., 'class Router' 'def score' 'regex').",
    )
    parser.add_argument("--include-tests", action="store_true", help="Include test files in --find and --security-scan.")
    parser.add_argument("--max-matches", type=int, default=40, help="Cap number of --find matches.")
    parser.add_argument(
        "--security-scan",
        action="store_true",
        help="Scan non-binary files for prompt-injection, pipe-to-shell, and credential-exfil patterns.",
    )
    parser.add_argument(
        "--fail-on-findings",
        action="store_true",
        help="Exit non-zero if --security-scan detects any high-severity finding.",
    )
    parser.add_argument(
        "--format",
        choices=("markdown", "json"),
        default="markdown",
        help="Output format (default: markdown).",
    )
    args = parser.parse_args(argv)

    if not args.repo_dir.is_dir():
        print(f"Error: directory not found: {args.repo_dir}", file=sys.stderr)
        return 2

    payload: dict[str, Any] = {
        "structure": analyze_structure(
            args.repo_dir,
            include_tree=args.tree,
            max_tree_lines=args.max_tree_lines,
        )
    }
    if args.deps:
        payload["dependencies"] = extract_dependencies(args.repo_dir)
    if args.find:
        payload["matches"] = find_implementations(
            args.repo_dir,
            args.find,
            include_tests=args.include_tests,
            max_matches=args.max_matches,
        )
    if args.security_scan:
        payload["security_scan"] = scan_security(
            args.repo_dir,
            include_tests=args.include_tests,
        )

    if args.format == "json":
        sys.stdout.write(json.dumps(payload, indent=2, ensure_ascii=False) + "\n")
    else:
        sys.stdout.write(format_markdown(payload))

    if (
        args.security_scan
        and args.fail_on_findings
        and payload["security_scan"]["high_severity_count"] > 0
    ):
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
