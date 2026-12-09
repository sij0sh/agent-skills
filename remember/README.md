<a><img src="docs/assets/readme/hero.svg" alt="remember: search past sessions, Git, and code on demand" width="100%"></a>

<p align="center">

[The parts](#the-parts) - [Quick reference](#quick-reference) - [Design principles](#design-principles) - [Getting started](#getting-started)

</p>

## The parts

Four capabilities backed by one read-only Python CLI (`scripts/remember.py`).

<a><img src="docs/assets/readme/part-1.svg" alt="1. investigate" width="100%"></a>

<a><img src="docs/assets/readme/part-2.svg" alt="2. inspect &amp; map" width="100%"></a>

<a><img src="docs/assets/readme/part-3.svg" alt="3. query" width="100%"></a>

<a><img src="docs/assets/readme/part-4.svg" alt="4. checkpoint &amp; slices" width="100%"></a>

## Quick reference

Common questions mapped to commands, plus default scan budgets and cache settings.

<a><img src="docs/assets/readme/reference-1.svg" alt="Which command to start with" width="100%"></a>

<a><img src="docs/assets/readme/reference-2.svg" alt="Defaults and configuration" width="100%"></a>

## Design principles

Core guarantees enforced in code and tests.

<a><img src="docs/assets/readme/principles.svg" alt="Design principles" width="100%"></a>

## Getting started

<a><img src="docs/assets/readme/start-install.svg" alt="1. Install" width="100%"></a>

```bash
git clone git@github.com:sij0sh/agent-skills.git
cd agent-skills
ln -s "$PWD/remember" ~/.agents/skills/remember
ln -s "$PWD/remember" ~/.claude/skills/remember
```

<a><img src="docs/assets/readme/start-use.svg" alt="2. First run" width="100%"></a>

```bash
python3 ~/.agents/skills/remember/scripts/remember.py map --limit 6 --format table --no-primer
```

```text
partial | map | 6 of 314 rows | transient
gaps: {"count": 15514, "incomplete": 3, "query": "SELECT * FROM gaps"}
TRUNCATED: More computed rows exist; follow next. Coverage is reported separately.
kind       path                     name
directory  .                        .
directory  .agents                  .agents
file       .agents/foundation.json  foundation.json
directory  .github                  .github
file       .github/CODEOWNERS       CODEOWNERS
directory  .github/workflows        workflows
```

<a><img src="docs/assets/readme/start-uninstall.svg" alt="3. Uninstall" width="100%"></a>

```bash
rm ~/.agents/skills/remember ~/.claude/skills/remember
rm -rf ~/.cache/remember
```

## Reference

- [Runtime and SQL](references/runtime.md)
- [Graph tools](references/graph.md)
- [History tools](references/history.md)
- [Setup and limits](references/reader.md)
- [Architecture](references/architecture.md)

<sub>Derived from `SKILL.md`, `settings.json`, `requirements*.txt`, `references/*.md`, and `scripts/helper/`.</sub>
