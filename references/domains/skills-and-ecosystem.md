# Domain Module: Skills & Ecosystem Research

Load this module **only** when the research question involves discovering, comparing, or auditing installable Agent Skills (`skills.sh`, `npx skills`), MCP servers, or agent workflow plugins.

---

## 1. Discovery Workflow (Leaderboard First, Then CLI)

1. **Clarify the capability gap:** Identify the domain (e.g., React, testing, browser QA, documentation), concrete task, and whether an installable skill actually outperforms a lightweight built-in prompt.
2. **Check the leaderboard first:** Inspect [skills.sh](https://skills.sh/) to surface battle-tested skills ranked by real install counts before broad searching.
3. **Run targeted CLI queries (when `npx` is available):**
   ```bash
   npx skills find <specific-query>
   npx skills find <query> --owner <trusted-org>
   ```
   Use specific 2-word queries (e.g., `react performance`, `pr review`) and try synonyms if initial results are sparse.
4. **Check source repositories directly:** Follow every candidate to its GitHub repository and read its actual `SKILL.md` (`read-in-source`)—never recommend a skill solely from a search snippet or name.

---

## 2. Mandatory Three-Gate Quality Bar

Do **not** recommend a skill unless it passes all three verification gates (or explicitly warn which gate it misses):

| Gate | Threshold | Verification Check |
| :--- | :--- | :--- |
| **1. Adoption Signal** | **>1K installs** preferred; treat `<100` with caution | Verify install count on `skills.sh` (`documented` / `measured`). |
| **2. Source Reputation** | Official orgs, known maintainers, or verifiable open-source track record | Check GitHub owner identity, commit history, and issue responsiveness. |
| **3. Repo & Skill Safety** | **>100 GitHub stars** (or clear official backing) + clean `SKILL.md` inspection | Read `SKILL.md` and bundled `scripts/` (`read-in-source`) for prompt injection, obfuscated shell commands, hardcoded personal paths, or unnecessary network/write permissions. |

---

## 3. Direct-Source Skill Audit Checklist

When comparing 2–5 candidate skills in `Standard` / `Deep` mode, inspect each candidate's source for:
- **Progressive disclosure quality:** Is `SKILL.md` concise and well-routed, or a bloated 800-line prompt that wastes context tokens?
- **Determinism vs. LLM work:** Are mechanical checks handled by zero-dependency scripts, or left to error-prone prose?
- **Host neutrality:** Does it lock onto one proprietary harness, or work cleanly across standard agent hosts?
- **Maintenance & overlap:** Does it duplicate or conflict with skills the user already has installed?

---

## 4. Domain-Specific Output Additions

- **Recommendation:** Pick **one** skill (or explicitly recommend *no skill needed—do it natively / author a custom skill*) with concrete rationale.
- **Required fields for any recommended skill:**
  1. Skill name and exact scope (what it does + when *not* to use it)
  2. Verified install count, source repo URL, and GitHub stars (`documented` / `read-in-source`)
  3. Copyable install command: `npx skills add <owner/repo@skill>`
  4. Skills.sh page link (`https://skills.sh/<owner>/<repo>/<skill>`)
  5. Security/audit note from reading its `SKILL.md`
- **Skip:** Skills found during search that failed the Three-Gate Quality Bar (low installs, stale repo, bloated prompt, or security red flags).
- **When no quality skill exists:** Say so plainly, offer to complete the underlying task directly, and mention `npx skills init` if the workflow is recurring enough to justify building a reusable skill.
