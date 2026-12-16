<picture><img src="docs/assets/readme/hero.svg" alt="remember: search past sessions, Git, and code on demand" width="100%"></picture>

Memory for coding agents with nothing to maintain. **remember** answers "why does this code look like this, and what broke last time?" by querying your source, Git history, and the session logs your harnesses already write.

<picture><img src="docs/assets/readme/evidence.svg" alt="Agent logs, Git history, and source code feed a per-call SQLite view that the commands query" width="100%"></picture>

## Why remember

- **Stateless.** Each call builds a SQLite view from real evidence and drops it after. No memory file exists to drift, conflict, or rot.
- **Backward compatible.** It reads logs Claude Code, Pi, Codex, dsh, and Antigravity already keep, so sessions from before install are searchable on day one. Harness formats live in declarative JSON profiles (`scripts/profiles/`).
- **Maintenance free.** The agent never writes, summarizes, or prunes memory. The only cache is a source snapshot in `~/.cache/remember`, refreshed on file change and purged after 14 idle days.
- **Tools, not a workflow.** The agent pulls context when it needs it: leads before a risky edit, callers before a refactor, a past exchange when a fix looks odd. Every result cites a commit SHA or session ref to check against current code.

| | Hand-kept memory file | remember |
|---|---|---|
| Agent upkeep | Write, summarize, prune every session | None |
| Freshness | Drifts from code | Rebuilt from source each call |
| Past sessions | Only what someone saved | Every recorded session, any harness |
| Trust | Unsourced notes | Commit SHA or session ref per lead |
| Context cost | Loaded every turn | Loaded only when queried |

## Quick start

**Requires:** Python 3.11+ and Git. Stdlib only; optional extras (tree-sitter parsers, dense retrieval) in `requirements.txt` and `requirements-ml.txt` are not installed automatically.

### Install

Installed with the rest of [agent-skills](../README.md#install). `remember` is the one skill the agent may invoke on its own.

### First run

From any repo, preview the source map, then ask about a goal:

```bash
python3 ~/.agents/skills/remember/scripts/remember.py map --limit 6 --format table --no-primer
python3 ~/.agents/skills/remember/scripts/remember.py investigate "auth retry" --format table
```

```text
ok | map | 6 of 291 rows | transient
kind       path                      name
directory  .                         .
directory  .github                   .github
directory  .github/workflows         workflows
file       .github/workflows/ci.yml  ci.yml
file       .gitignore                .gitignore
file       AGENTS.md                 AGENTS.md
```

<details><summary>Uninstall</summary>

Remove with agent-skills, then clear the cache. Inspected repos are never written to.

```bash
rm -rf ~/.cache/remember
```

</details>

## Reference

| Question | Command |
|---|---|
| What pitfalls, rules, or decisions apply here? | `investigate GOAL --path PATH` |
| What could changing this affect, and what broke before? | `inspect TARGET` |
| What failed around this file in past sessions? | `signals TARGET` |
| What happened around this commit or session ref? | `trace REF` or `show REF` |
| Where is a file or symbol? | `map` or `find TEXT` |
| Handoff packet or past session spans for a goal? | `context GOAL` or `slices GOAL` |
| Anything else? | `query 'SELECT ...'` (read-only; `--preset untested_hotspots` etc.) |

Add `--format table` to all but `context` and `slices` (JSON). Empty results report coverage, so "searched, found nothing" never looks like "skipped".

<details><summary>Defaults</summary>

| Setting | Value |
|---|---|
| Standard budget | 30s, 20k files, 25 logs, 200 commits |
| Deep budget | 120s, 50k files, 100 logs, 2,000 commits |
| Log locations | `settings.json` |
| Fact-Plugins | `--plugin`, `$REMEMBER_PLUGINS`, `~/.config/remember/plugins.json`, `settings.json` |

</details>

See [references/](references/runtime.md) for runtime, SQL tables, and log formats.

<sub>Derived from `SKILL.md`, `settings.json`, `scripts/profiles/`, `scripts/helper/graph/store.py`, `requirements*.txt`, and `references/`.</sub>
