# agent-skills

Monorepo of agent skills. Each skill self-contained in own dir.

| Skill | Dir |
|---|---|
| foundation | `foundation/` |
| remember | `remember/` |
| readme | `readme/` |

## Conventions
- Per-skill version: `<skill>/VERSION`; bump 0.0.1 per commit touching skill.
- Per-skill changelog: `<skill>/CHANGELOG.md` (where present).
- Tags: `<skill>/v<version>`, e.g. `remember/v0.5.45`.
- Pre-monorepo histories imported with paths rewritten under `<skill>/`; original repos: github.com/sij0sh/{foundation,remember}.
