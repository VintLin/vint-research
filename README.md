<p align="right">
  <strong>English</strong> · <a href="./README.zh-CN.md">简体中文</a>
</p>

<p align="center">
  <img src="./assets/readme/hero.svg" width="100%" alt="vint-research: evidence-first Agent Skill combining primary sources, adversarial counter-evidence, one concrete decision, and deterministic citation auditing">
</p>

<p align="center">
  <a href="./SKILL.md"><img src="https://img.shields.io/badge/Agent_Skill-vint--research-2563EB?style=flat-square" alt="Agent Skill vint-research"></a>
  <img src="https://img.shields.io/badge/python-%3E%3D3.10-16A34A?style=flat-square" alt="Python 3.10+">
  <a href="./LICENSE"><img src="https://img.shields.io/badge/license-MIT-0F172A?style=flat-square" alt="MIT License"></a>
</p>

Turn open-ended technical, UI, codebase, or market questions into **one evidence-backed decision** instead of a generic summary. `vint-research` routes each request to a single domain module on demand, pairs parallel primary-source gathering with an adversarial counter-evidence hunter, and audits every report with zero-dependency Python scripts.

## Showcase

<p align="center">
  <img src="./assets/readme/workflow.svg" width="100%" alt="Four-stage evidence-to-decision workflow: frame and route to one domain, gather primary sources and counter-evidence, synthesize into one verdict with Skip and Couldn't check, and audit citations or deliver a handoff under 500 words">
</p>

Inspect real sample outputs generated in the exact deliverable formats:

| Sample Artifact | Mode / Domain | What It Demonstrates |
| :--- | :--- | :--- |
| [`examples/report-sqlite-vs-duckdb-local-analytics.md`](./examples/report-sqlite-vs-duckdb-local-analytics.md) | `Standard` · `tech-and-architecture` | Conclusion-first verdict, Items × Fields matrix, Three-Signal comparison, counter-evidence, `Skip`, `Couldn't Check`, and audited primary links |
| [`examples/handoff-command-menu-implementation.md`](./examples/handoff-command-menu-implementation.md) | `Handoff` · `ui-and-product` | Standalone 353-word Trusting Handoff Prompt cleanly separating `What we decided` from `Up to you` |
| [`examples/sample-repos.jsonl`](./examples/sample-repos.jsonl) | `github-and-code` input | Candidate repository fixture ranked by `scripts/score_repos.py` |

Deterministic verification output on the sample report:

```text
$ python3 scripts/verify_citations.py examples/report-sqlite-vs-duckdb-local-analytics.md --strict
Citation Audit: examples/report-sqlite-vs-duckdb-local-analytics.md
Summary: 0 error(s), 0 warning(s) | 8 unique URL(s) | 24 provenance tag(s)
PASS: All deterministic citation and structural checks passed.
```

## Features

- **Decision-First, Anti-Topic-Dumping**: Frames a concrete decision and falsifiable hypotheses upfront, then leads with **one** actionable recommendation alongside mandatory `Skip` and `Couldn't check` sections.
- **Primary Sources & Provenance Tags**: Enforces *"memory tells you where to look, never what you saw."* Every key claim carries a source URL/path and provenance tag (`measured`, `read-in-source`, `documented`, or `screenshot`), requiring ≥2 independent sources for critical facts or an explicit `[Low Confidence]` flag.
- **Adversarial Counter-Evidence Pass**: `Standard` and `Deep` runs dedicate an explicit collector to failure modes, criticisms, lock-in traps, and conflicting sources—capped at ≤7 parallel subagents with zero recursive spawning.
- **Progressive Disclosure Across 5 Domains & 3 Depths**: Keeps `SKILL.md` thin and loads **only 1** domain module per task across `Quick`, `Standard` *(default)*, and `Deep` depths.
- **Report or `<500 words` Trusting Handoff**: Delivers either an argument-driven Markdown report or a compact copy-pasteable handoff prompt for another coding session.
- **Deterministic Scripts & Prompt-Injection Defense**: Pure Python 3 stdlib scripts audit citations and rank GitHub repos; all third-party pages and repos are treated strictly as untrusted data, never executable instructions.

| Domain Module (Loaded 1 at a Time) | Best For | Key Checks & Artifacts |
| :--- | :--- | :--- |
| **`github-and-code`** | OSS repo discovery, source audits, paper-to-code | 7-strategy search, `score_repos.py` merge/ranking, `inspect_repo.py` static AST/deps/symbol audit |
| **`ui-and-product`** | Component patterns, interaction flows, motion/ARIA | 4 reference classes, 6-dimension inspection, live DOM/animation measurement |
| **`tech-and-architecture`** | Stack selection, benchmarks, RFCs, infra trade-offs | Iterative Items × Fields matrix, benchmark skepticism audit, migration & failure-mode risks |
| **`market-and-strategy`** | Competitors, pricing teardowns, industry due diligence | Hidden-assumption framing, private-company caveats, incentive & silence analysis |
| **`skills-and-ecosystem`** | Finding and vetting Agent Skills & MCP tools | `search_skills.py` term-drop fallback, Gen/Socket/Snyk audit, Four-Gate quality bar |

## Quick Start

Install via CLI or send `https://github.com/VintLin/vint-research` directly to your coding agent:

```bash
npx skills add VintLin/vint-research
```

Copyable usage prompts:

```text
Use $vint-research to compare SQLite WAL vs. DuckDB for local desktop analytics and recommend one architecture with counter-evidence and citations.
```

```text
Research how the best developer tools design keyboard-first command menus (empty state, focus restoration, motion) and deliver a <500-word handoff prompt for a new coding session.
```

```text
Use $vint-research in Deep mode to find and audit open-source GitHub repositories implementing Rust CRDT text editors, rank them, read their source, and give a reuse recommendation.
```

Run the bundled deterministic scripts locally (Python 3.10+ stdlib only):

```bash
# Audit report citations, DOIs, provenance tags, unsourced claims, and required sections
python3 scripts/verify_citations.py examples/report-sqlite-vs-duckdb-local-analytics.md --strict

# Audit a <500-word Trusting Handoff Prompt (word cap, boundaries, zero chat back-references)
python3 scripts/verify_citations.py examples/handoff-command-menu-implementation.md --handoff --strict

# Discover, merge, and score GitHub repositories (relevance*0.4 + quality*0.35 + activity*0.25)
python3 scripts/score_repos.py examples/sample-repos.jsonl --exclude-archived --format markdown

# Inspect a local cloned repo or Agent Skill statically (deps, symbols, prompt-injection & security scan)
python3 scripts/inspect_repo.py . --deps --security-scan --find "def rank_repos" --format markdown

# Search skills.sh with term-drop fallback and Four-Gate + Gen/Socket/Snyk security vetting
python3 scripts/search_skills.py "react performance" --audit --limit 10
```

## Architecture & Docs

- **Progressive Disclosure Layout**:
  - Entry router: [`SKILL.md`](./SKILL.md) (thin router with 7 hard rules, 5-domain intent table, and 3 depth tiers)
  - Core methodology (loaded by phase): [`references/core/evidence-and-citations.md`](./references/core/evidence-and-citations.md) · [`references/core/parallel-orchestration.md`](./references/core/parallel-orchestration.md) · [`references/core/output-and-handoff.md`](./references/core/output-and-handoff.md)
  - Domain modules (load exactly 1): [`github-and-code.md`](./references/domains/github-and-code.md) · [`ui-and-product.md`](./references/domains/ui-and-product.md) · [`tech-and-architecture.md`](./references/domains/tech-and-architecture.md) · [`market-and-strategy.md`](./references/domains/market-and-strategy.md) · [`skills-and-ecosystem.md`](./references/domains/skills-and-ecosystem.md)
  - Deterministic scripts & evals: [`scripts/verify_citations.py`](./scripts/verify_citations.py) · [`scripts/score_repos.py`](./scripts/score_repos.py) · [`scripts/inspect_repo.py`](./scripts/inspect_repo.py) · [`scripts/search_skills.py`](./scripts/search_skills.py) · [`evals/evals.json`](./evals/evals.json)
- **Requirements & Optional Capabilities**: Scripts require only **Python 3.10+** standard library. Live research benefits from web search/fetch; optional host tools (browser automation for live UI measurement, `gh` CLI for GitHub search, `npx skills` for skill lookup) are used automatically when available and degrade cleanly when absent.
- **Boundaries (Not For)**: Single-fact lookups (e.g., *"what port does Postgres use?"*), writing or refactoring production code (the skill is strictly read-only on target repositories), or actions requiring paid signups/external form submissions.

## Star History

<a href="https://www.star-history.com/#VintLin/vint-research&Date">
 <picture>
   <source media="(prefers-color-scheme: dark)" srcset="https://api.star-history.com/svg?repos=VintLin/vint-research&type=Date&theme=dark" />
   <source media="(prefers-color-scheme: light)" srcset="https://api.star-history.com/svg?repos=VintLin/vint-research&type=Date" />
   <img alt="Star History Chart" src="https://api.star-history.com/svg?repos=VintLin/vint-research&type=Date" />
 </picture>
</a>

## License

[MIT](./LICENSE)
