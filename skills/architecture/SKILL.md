---
name: architecture
description: >-
  Guides feature-first 3-folder architecture (app / features / core) design,
  implementation, ARCHITECTURE.md & REVIEW.md setup, risk/patch review
  (S1-S2, P1-P4), and boundary verification. Activate when designing features,
  wiring app/Bridge/Coordinator, handling resource owners/concurrency/Outbox,
  or reviewing structural boundaries.
---

# Jay Architecture Skill

Single-source reference documents synced from `pdev-jay/architecture`:
- `references/rules.md` — One-page rule table (`R1–R20`, `F1–F9`, split triggers, `S1–S2`, `P1–P4`).
- `references/guide.md` — Detailed rationale and worked examples (`§1–§20`). Read ONLY the `§` sections listed in the `Read the guide when the work...` table of `references/rules.md`.
- `references/roles.md` — Component role table (할 일 / 하지 않는 일) used to generate `ARCHITECTURE.md` ("역할" section) and `REVIEW.md` (`A-<component>` checks).

## Workflows

### 1. Project Setup (`ARCHITECTURE.md` & `REVIEW.md`)
1. Inspect the project's existing directories and language.
2. Read `references/roles.md` and copy ONLY the rows for components that exist in this repo into `ARCHITECTURE.md` ("역할" section).
3. Generate `REVIEW.md` `A-<component>` failure items from the "하지 않는 일" column of `references/roles.md`.
4. Add the project's owner table (§13) and Coordinator step-policy table (§10) as those components are introduced.

### 2. Feature Implementation
1. Check `references/rules.md` split triggers before adding a new `Domain`, `I/O contract`, `Controller`, `Lease`, `Coordinator`, or `Feature` (R17: record trigger + 1-line rationale).
2. Read ONLY the relevant `§` sections in `references/guide.md` before writing code:
   - `api/` structure & DI: `§1, §4, §5, §6`
   - Cross-feature Bridge / Outbox / Events: `§3, §5, §11`
   - Multi-feature Coordinator: `§10, §12`
   - Resource owner / lease / restoration: `§7–9, §16`
   - Concurrency isolation: `§20`
3. Keep `api/` split into **contract files** (public API others call, Bridge contracts, public values — referencing only own `api/` contract files and `core/types`) and **entry files** (factories, screen entry points — assembling internal layers without leaking Data/internal concrete types).
4. Keep `Domain` 100% synchronous and pure (no `async`, no I/O contracts, no clock/settings reads; receive values).

### 3. Verification & Review
1. Run the bundled checker against the project root:
   ```bash
   python3 <plugin_root>/scripts/check_arch.py --root <project_root>
   ```
2. Review diffs against patch & risk patterns in `references/rules.md`:
   - `S1` Responsibility pile-up, `S2` Flag patch
   - `P1` Checked ≠ used, `P2` Invalidated resource lifetime, `P3` Derived state bypass, `P4` Undo independent properties

### 4. Auto-Evolution & Exception Protocol
- **Never silently weaken rules or edit plugin scripts during project work.**
- When the `PostInvocation` hook emits `[jay-architecture EVOLUTION PROPOSAL]` (repeated violation) or `[jay-architecture EVOLUTION NOTE]` (new `arch-ignore:` or unwired native checker), present a concise proposal to the user:
  1. **Project-local exception** → add or update `.arch-check.json` at project root:
     ```json
     {
       "enabled": true,
       "roots": ["Sources/MyApp"],
       "ignorePaths": ["Generated/"],
       "entryFilePatterns": ["entry", "factory", "assembly", "wiring"],
       "allowFolders": [],
       "command": ""
     }
     ```
  2. **Single-line verified exception** → `// arch-ignore: <rule> (<reason>)` (also record in `ARCHITECTURE.md` for `R20`).
  3. **Plugin-level improvement** → propose a concrete patch to `jay-architecture` (or `pdev-jay/architecture`) and apply only after user approval.
