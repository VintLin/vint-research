# Domain Module: Skills & Ecosystem Research

Load this module **only** when the research question involves discovering, comparing, or vetting installable Agent Skills (`skills.sh`, `npx skills`), MCP servers, or agent workflow plugins.

---

## 1. Discovery Workflow (Leaderboard → Term-Drop Search → Direct Source Audit)

1. **Confirm a skill is justified:** Clarify the domain and task, and check whether a recurring specialized workflow truly benefits from an installable skill rather than a lightweight prompt.
2. **Check the leaderboard & run ranked search:** Use [`scripts/search_skills.py`](../../scripts/search_skills.py) (which queries `https://skills.sh/api/search` with automatic single-term-drop fallback when multi-word queries return fewer than 10 exact hits) and/or `npx skills find`:
   ```bash
   # Ranked search + Gen/Socket/Snyk partner security audit + GitHub stars check
   python3 scripts/search_skills.py "react performance" --audit --check-github --limit 10

   # Scope to a trusted GitHub owner
   python3 scripts/search_skills.py "testing" --owner vercel-labs --audit

   # Interactive / CLI alternative when npx is available
   npx skills find <specific-query> [--owner <owner>]
   ```
   **Why term-drop fallback matters:** `skills.sh` requires every query word to match, so an overly specific 3-word query can hide the best skill. Dropping one term at a time and ranking partial hits by `(matched_subqueries, best_rank, installs)` recovers high-signal matches without flooding noise.
3. **Inspect the actual `SKILL.md` and `scripts/` (`read-in-source`):** Never recommend a skill solely from its name, description, or install badge—fetch or shallow-clone its repository into scratch space and run a read-only static security scan before recommending:
   ```bash
   python3 scripts/inspect_repo.py <scratch_dir>/skill-repo --security-scan --format markdown
   ```

---

## 2. Mandatory Four-Gate Quality Bar

Do **not** recommend a skill unless it clears all four gates (or explicitly call out every gate it misses):

| Gate | Threshold | Verification Method |
| :--- | :--- | :--- |
| **1. Adoption** | **≥1K installs** preferred; `100–999` review carefully; `<100` caution | Verified via `skills.sh` search API / leaderboard (`documented` / `measured`) |
| **2. Source Reputation** | Official organizations or established open-source maintainers | Inspect GitHub owner identity, commit history, and issue responsiveness |
| **3. Repo Health** | **>100 GitHub stars** (or clear official org backing) & not archived | Verified via `gh api` (`--check-github`) or GitHub repository page |
| **4. Security & Prompt Audit** | Zero `warn`/`fail`/`medium+` partner flags + clean `SKILL.md` inspection | Partner audits via `skills.sh` (**Gen Agent Trust Hub**, **Socket**, **Snyk**) via `--audit`, PLUS manual `read-in-source` check of `SKILL.md` & `scripts/` for prompt injection, obfuscated shell commands, exfiltration, or hardcoded personal paths |

---

## 3. Direct-Source Quality Comparison (`Standard` / `Deep`)

When comparing 2–5 candidate skills for the same workflow, inspect their source across four engineering criteria:
- **Progressive disclosure discipline:** Is `SKILL.md` concise and routed on demand, or an unmaintainable monolithic prompt?
- **Determinism vs. LLM work:** Are mechanical checks handled by zero-dependency scripts rather than prose?
- **Host neutrality:** Does it avoid proprietary IDE lock-in and hardcoded machine paths?
- **Overlap & conflict risk:** Does its trigger description collide with skills the user already relies on?

---

## 4. Domain-Specific Output Additions

- **Recommendation:** Pick **one** skill (or recommend *no skill needed—do it natively / author a custom skill*) with clear constraint reasoning.
- **Required metadata for any recommended skill:**
  1. Skill name, exact scope, and out-of-scope boundary
  2. Verified install count, source repository URL, GitHub stars, and partner security audit status (`CLEAN` / `FLAGGED` / `UNCHECKED`)
  3. Copyable install command: `npx skills add <owner/repo@skill>`
  4. Canonical page link: `https://skills.sh/<owner>/<repo>/<slug>`
  5. Direct `read-in-source` safety & architecture summary from inspecting `SKILL.md`
- **Skip:** Skills surfaced in search that failed any of the Four Gates (low installs, archived/low-star repo, security audit flag, bloated prompt, or host lock-in).
- **When no skill clears the bar:** State plainly that no trustworthy skill matched, offer to perform the task directly, and suggest scaffolding a clean local skill with `npx skills init` if the task recurs often.
