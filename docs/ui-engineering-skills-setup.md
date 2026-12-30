# UI engineering skills: setup notes

**Result (23 December 2026): twelve UI skills are set up for this project and Claude Code can load all of them. Eleven are in the repository; `transitions-dev` has to be installed locally. The design system is written down in [`.interface-design/system.md`](../.interface-design/system.md). No application code changed.**

## Installed skills

Each skill was installed on its own with `skills@1.12.2` (Vercel Labs), pinned to the commit that had been reviewed. The files are identical to that source, ignoring line endings.

| Skill | Repository | Commit | License |
|---|---|---|---|
| `better-interface` and its seven companions: `better-accessibility`, `better-layout`, `better-writing`, `better-typography`, `better-colors`, `better-ui`, `better-motion` | [jakubkrehel/skills](https://github.com/jakubkrehel/skills) | `2c72762dbc0c87b787ee4ec3e8c9de2579e57c5a` | MIT |
| `interface-design` | [Dammyjay93/interface-design](https://github.com/Dammyjay93/interface-design) | `2f9be3206855bcb2d1d0af262c8bae25cba6658d` | MIT |
| `baseline-ui` | [ibelick/skills](https://github.com/ibelick/skills) | `301548b627b2415413756e85203f1cd1d47b77b4` | MIT |
| `improve-animations` | [emilkowalski/skills](https://github.com/emilkowalski/skills) | `82d613b20ae1ef6e8c1951232d8f8edabf784f95` | MIT |
| `transitions-dev` (local only) | [Jakubantalik/transitions.dev](https://github.com/Jakubantalik/transitions.dev) | `8c8f245403616eea5196c07d62f91f67522d5efd` | Transitions.dev License |

Location: `.claude/skills/<name>/`, inside this project only. `skills-lock.json` records the commits and hashes. To add the one that is not in the repository:

```bash
DISABLE_TELEMETRY=1 npx -y skills@1.12.2 add Jakubantalik/transitions.dev@8c8f245403616eea5196c07d62f91f67522d5efd --skill transitions-dev -a claude-code --copy -y --no-gitignore
```

The others were installed with the same form. `DISABLE_TELEMETRY=1` also turns off the installer's own skills.sh audit lookup, so the source was reviewed instead.

**Source review.** The skills contain only Markdown, one CSS file, small YAML files and license texts. There are no scripts to run, no dependencies, and no instructions to use the network or credentials. In the seven companions, the `SKILL.md` files were read, and the reference files were scanned for commands, links, hidden characters and instruction-like sentences rather than read line by line.

## Licenses

- **MIT skills:** the notices are in `.claude/skills/THIRD-PARTY-LICENSES.txt`, because the installer does not copy them. They keep their own license; the OCR_Center license does not apply to them.
- **`transitions-dev`:** its [terms](https://transitions.dev/terms.html) allow use, changes and shipping inside a product, but not publishing the collection as a competing library. This repository is public, and a full copy in it could be read as redistribution, so the folder is in `.gitignore`. This is a cautious reading, not legal advice. Paid Pro transitions are not included.

## Status

All twelve were listed and loaded with the Skill tool by a new Claude Code 2.1.323 process started in this folder. None has been run through its full workflow yet, so there is no UI audit result to report.

## Compatibility

- **`better-interface`** now has the seven companions it needs. Several of their exact values, such as shadows, radius, press scaling and OKLCH colour, do not match this product.
- **`improve-animations`** can audit and plan. Its `execute` option reads a file from `review-animations`, which is not installed.
- **`interface-design`** mentions two extra commands, `design-review` and `design-deslop`. They exist only in its plugin version.
- **`baseline-ui`** expects Tailwind and React libraries. OCR_Center has neither. Use its spacing, type and accessibility rules and skip the stack rules.
- **`transitions-dev`** is plain CSS and JavaScript, so it fits, but most of its effects are too playful for this product.

When skills disagree, `.interface-design/system.md` wins. Section 11 there gives each skill its role and what to ignore.

## Files added

| File | Purpose |
|---|---|
| `.interface-design/system.md` | The design system, taken from the real CSS and scripts. Proposals are labelled |
| `CLAUDE.md` | Short pointer to it |
| `.claude/skills/` | The skills and their license notices |
| `skills-lock.json` | Pinned commits and hashes |
| `docs/ui-engineering-skills-setup.md` | This page |

`.gitignore` has one new entry, for `transitions-dev`.

## Found while checking

On `dc77f5e`, part of a long line could be hidden in Review because the lines were measured before the Thai document font had loaded. Version 0.2.0 fixes it, and `scripts/check_ui.py` now checks for it.
