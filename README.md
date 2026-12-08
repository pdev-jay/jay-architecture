# jay-architecture

Antigravity plugin that enforces the 3-area feature-first architecture (`app/`, `features/`, `core/`) from [pdev-jay/architecture](https://github.com/pdev-jay/architecture) using rules, an on-demand skill, and automated lifecycle hooks.

## What's Inside

```text
jay-architecture/
├── plugin.json
├── hooks.json                  # PreToolUse + PostInvocation hooks
├── rules/
│   └── AGENTS.md               # Always-on one-page rule table (from rules.md)
├── skills/
│   └── architecture/
│       ├── SKILL.md            # Setup, implementation, review, and evolution workflows
│       └── references/         # Synced copies of rules.md, guide.md, roles.md
└── scripts/
    ├── arch_common.py          # Shared rules/config helpers
    ├── guard_write.py          # PreToolUse write guard (forbidden dirs, Domain purity, R20)
    └── check_arch.py           # PostInvocation boundary, Swift §15 symbol, R19 duplicate & evolution checker
```

## Installation

Install directly in Antigravity CLI:

```bash
agy plugin install https://github.com/pdev-jay/jay-architecture
```

Or copy into your global plugins directory:

```bash
cp -R . ~/.gemini/config/plugins/jay-architecture
```

## Syncing Rules from `pdev-jay/architecture`

Add this plugin to `targets.json` in `pdev-jay/architecture`:

```json
{
  "files": ["rules.md", "guide.md", "roles.md"],
  "targets": {
    "jay-verify": "../jay-verify/reference",
    "jay-architecture": "../jay-architecture/skills/architecture/references"
  }
}
```

## Optional Project Configuration (`.arch-check.json`)

Works zero-config by default on any project with `ARCHITECTURE.md` or `app/` + `features/` + `core/`. Override per project only when needed:

```json
{
  "enabled": true,
  "roots": ["Sources/MyApp"],
  "ignorePaths": ["Generated/"],
  "entryFilePatterns": ["entry", "factory", "assembly", "component", "create", "make", "wiring", "di"],
  "allowFolders": [],
  "checkDuplicates": true,
  "duplicateWindow": 6,
  "command": ""
}
```

For verified single-line exceptions, add `// arch-ignore: <rule> (<reason>)`.
