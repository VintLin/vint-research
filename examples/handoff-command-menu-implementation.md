# Keyboard-First Command Menu Implementation

We are adding a global command menu (`Cmd/Ctrl+K`) for power users who open it dozens of times a day to jump between views and trigger quick actions. Speed and predictable keyboard control matter more than decorative motion.

## Where things are
- Follow repository conventions and test commands in `AGENTS.md`.
- Existing dialog/overlay primitives and theme tokens live in `src/components/ui/` and `src/styles/tokens.css`.
- Global shortcut registration lives in `src/hooks/useGlobalShortcuts.ts`.

## What we decided
- **Instant open (0ms enter transition):** No scale/fade entrance animation on open; keyboard-triggered overlays feel slower with decorative transitions.
- **Zero-state shows recent items first:** Before typing, display the last 5 used actions/views rather than an empty prompt or full unranked list.
- **Strict combobox keyboard contract:** `ArrowUp`/`ArrowDown` wrap cleanly, `Enter` executes the active item, `Escape` clears a non-empty query first and closes on the second press, and closing always restores focus to the previously focused element.
- **No remote network round-trip on keystroke:** Filter against a pre-loaded local action index so filtering remains synchronous.
- **Skip nested multi-level sub-menus for v1:** Keep command execution single-level; avoid building a breadcrumb sub-palette until real command volume exceeds ~100 entries.

## What the research showed
- [WAI-ARIA APG Combobox Pattern](https://www.w3.org/WAI/ARIA/apg/patterns/combobox/) (`documented`): Screen readers expect `role="combobox"`, `aria-expanded`, `aria-controls`, and `aria-activedescendant` kept in sync as keyboard selection moves, plus reliable focus restoration on dismiss.
- [cmdk source](https://github.com/pacocoursey/cmdk) (`read-in-source`): Client-side scored filtering over registered items avoids flicker and loading states, while explicit empty-state copy prevents silent dead ends when queries have zero matches.
- **Surprise / rejected trap:** Spring-animated dialog entrances (180–250ms) looked polished in marketing demos, but introduced noticeable input lag for repeat keyboard workflows—skipped deliberately.

## Up to you
- Whether to adopt `cmdk` directly or wrap our existing dialog primitive with a small local fuzzy scorer—pick whichever stays cleaner with our current React/token setup and bundle constraints.
- Exact visual spacing, shortcut badge alignment, and list virtualization threshold (if our action count grows). A great result feels instantaneous on `Cmd+K` → type 2 letters → `Enter`, works identically via keyboard only, and leaves zero stray focus traps.
