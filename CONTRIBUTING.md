# Contributing

This repository uses [GitHub Flow](https://docs.github.com/en/get-started/using-github/github-flow).
`main` is the only permanent branch. There is no `develop`, `staging` or `release`
branch unless a real deployment need appears.

## Branches

Name a branch `<type>/<short-description>`, in lowercase with hyphens.

| Type | Use it for | Example |
|---|---|---|
| `feat/` | A new capability | `feat/table-extraction` |
| `fix/` | A bug | `fix/thai-language-detection` |
| `docs/` | Documentation | `docs/api-reference` |
| `refactor/` | Code structure | `refactor/ocr-pipeline` |
| `test/` | Tests | `test/real-image-benchmark` |
| `chore/` | Repository upkeep | `chore/update-dependencies` |
| `ci/` | CI and CD | `ci/update-github-actions` |
| `security/` | Security work | `security/api-key-rotation` |

- Create the branch from the latest `main`.
- One branch holds one task.
- Do not put people's names, AI names, session IDs, timestamps or generated thread
  names in a branch you create.
- Leave `dependabot/` branches to Dependabot.

## Changes

1. Open a pull request for every change.
2. Wait for the required `test` and `docker` checks to pass.
3. Merge into `main`, then delete the branch.

Keep commit messages and pull request titles short and plain. Do not rewrite
history or change contributor attribution while cleaning up branches.
