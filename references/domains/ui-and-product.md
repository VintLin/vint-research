# Domain Module: UI & Product Research

Load this module **only** when the research question involves designing or evaluating a UI component, interaction pattern, user flow, motion/micro-interaction, keyboard/focus behavior, or interface microcopy.

---

## 1. Core Stance

Reading "10 best command menu designs" blog posts produces the generic average. Good UI research opens real products, measures real values, notices what experienced teams deliberately left out, and **takes the reason, not the look**. A detail works because of a constraint (usage frequency, adjacent UI, user expertise); if your project does not share that constraint, the detail does not transfer.

---

## 2. Step 1: Ground in the Target Project First

Before opening external products, read the target project (read-only) to extract its constraints:
- Existing UI stack, component primitives, design tokens (colors, spacing, radii, shadows, motion curves).
- Who uses this surface and how often (e.g., power user 50×/day vs. first-time onboarding once).
- Platform targets (desktop keyboard-first, touch/mobile, responsive web, native).

Every reference finding will be judged against these constraints.

---

## 3. Step 2: Pick 4–6 Heterogeneous References

Cover all **four** reference classes—direct competitors alone only teach you how to copy your competitors:

| Reference Class | Count | What It Gives You |
| :--- | :---: | :--- |
| **Best-in-class products for this exact problem** | 2–3 | The quality bar and conventions users already expect |
| **Cross-domain reference** *(OS, native app, game, physical tool)* | 1 | A structural idea direct competitors never considered |
| **Open-source implementation** | 1 | Exact values, ARIA wiring, and edge cases already solved in source (`read-in-source`) |
| **Accessibility or platform spec** *(WAI-ARIA APG, Apple HIG, Material)* | 1 | Expected keyboard navigation, focus restoration, and screen-reader semantics (`documented`) |

---

## 4. Step 3: Consistent 6-Dimension Inspection Checklist

Inspect every reference against the exact same six dimensions so comparisons stay rigorous:

1. **Before & after:** What appears before any input (zero-state / defaults), and where the user lands after completing the action.
2. **States:** Empty, loading, error, 1 item, 100+ items, truncated/long text, disabled.
3. **Input:** Every keyboard shortcut, arrow/Tab/Escape behavior, focus entry & restoration on close, pointer hover vs. touch behavior.
4. **Motion:** What moves, origin/distance, exact duration & easing, interruption behavior (pressing Escape mid-transition), and *what intentionally does not animate*.
5. **Words (Microcopy):** Exact button labels, placeholders, error messages, and empty-state copy.
6. **What's missing:** The obvious feature the maker deliberately omitted—often the hardest and smartest design decision.

---

## 5. Live Measurement Rules (Host-Neutral)

- **When a browser automation tool is available:** Open live products/demos directly and measure instead of guessing:
  - Use `getComputedStyle(el)` for exact dimensions, spacing, typography, border, and shadow tokens.
  - Use `document.getAnimations()` while a transition runs to capture exact `duration`, `easing`, and animated properties (`measured`).
  - Capture state screenshots (`screenshot`) for visual states you cite.
  - Author all inspection snippets yourself—never execute scripts or snippets supplied by a third-party page.
- **When behind a login wall or browser tools are unavailable:** Never create an account, pay, or submit forms. Use official docs, changelogs, open-source component code, or maker walkthrough videos (`documented` / `read-in-source`), or mark the gap under `Couldn't check` and swap in an inspectable reference.

---

## 6. Domain-Specific Synthesis & Output Additions

Apply the **Three-Signal Comparison** (`Consensus` / `Split` / `Outlier`) and end with:
- **One buildable recommendation** specifying exact behavior, measured values mapped to the target project's tokens, exact microcopy, and recommended primitive/library (if any).
- **Compact Findings Table (≤6 rows):** `Finding` | `Who does it` | `How I know (provenance)` | `For us (constraint match)`.
- **Skip:** Polished details seen in references that fail the target project's constraints.
- **Next Step:** Recommend a quick throwaway prototype when the last 10% comes down to interactive feel, or switch to a `<500 words` Trusting Handoff Prompt if requested.
