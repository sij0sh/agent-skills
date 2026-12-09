<a><img src="docs/assets/readme/hero.svg" alt="agent-skills: tools for coding agents, not longer prompts" width="100%"></a>

<p align="center">

[How it works](#how-it-works) - [Key terms](#key-terms) - [The parts](#the-parts) - [What each skill keeps](#what-each-skill-keeps) - [Quick reference](#quick-reference) - [Design principles](#design-principles) - [Getting started](#getting-started)

</p>

## How it works

All three skills follow the same loop. Only the view they derive differs: guardrail checks, history evidence, or README cards.

<a><img src="docs/assets/readme/how.svg" alt="Pipeline: invoke -&gt; derive -&gt; judge -&gt; approve -&gt; check" width="100%"></a>

## Key terms

<a><img src="docs/assets/readme/terms.svg" alt="Key terms" width="100%"></a>

## The parts

Each skill is self-contained in its own folder, with its own scripts, tests, version, and README.

<a><img src="docs/assets/readme/part-1.svg" alt="1. Guardrails" width="100%"></a>

<a><img src="docs/assets/readme/part-2.svg" alt="2. Session evidence" width="100%"></a>

<a><img src="docs/assets/readme/part-3.svg" alt="3. README writer" width="100%"></a>

## What each skill keeps

No skill keeps an authoritative memory store. Some state is real, though, and listed here.

<a><img src="docs/assets/readme/output.svg" alt="What each skill keeps" width="100%"></a>

## Quick reference

Which skill to reach for, and how these differ from popular methodology skills.

<a><img src="docs/assets/readme/reference-1.svg" alt="Which skill" width="100%"></a>

<a><img src="docs/assets/readme/reference-2.svg" alt="Versus methodology skills" width="100%"></a>

## Design principles

Shared design rules. Each skill states its own in its `SKILL.md`.

<a><img src="docs/assets/readme/principles.svg" alt="Design principles" width="100%"></a>

## Getting started

<a><img src="docs/assets/readme/start-install.svg" alt="1. Install" width="100%"></a>

```bash
git clone git@github.com:sij0sh/agent-skills.git
cd agent-skills
for s in foundation remember readme; do
  ln -s "$PWD/$s" ~/.agents/skills/$s
  ln -s "$PWD/$s" ~/.claude/skills/$s
done
```

<a><img src="docs/assets/readme/start-use.svg" alt="2. First run" width="100%"></a>

```bash
python3 ~/.agents/skills/foundation/scripts/check_convictions.py --root foundation
```

```text
Convictions (/path/to/agent-skills/foundation)
----------------------------------------------------------------
[PASS] runtime-parity
[PASS] hexagonal-boundaries
[PASS] topology-budgets
[NA  ] derived-maps
       - Non-cellular layout; root.map.json not required.
[PASS] static-hygiene
[PASS] secrets-hygiene
[PASS] tamper-resistance
----------------------------------------------------------------
PASS
```

<a><img src="docs/assets/readme/start-uninstall.svg" alt="3. Uninstall" width="100%"></a>

```bash
rm ~/.agents/skills/{foundation,remember,readme} ~/.claude/skills/{foundation,remember,readme}
rm -rf ~/.cache/remember
```

## Conventions

| Skill | Docs | Version |
|---|---|---|
| foundation | [README](foundation/README.md) - [SKILL.md](foundation/SKILL.md) | `foundation/VERSION` |
| remember | [README](remember/README.md) - [SKILL.md](remember/SKILL.md) | `remember/VERSION` |
| readme | [README](readme/README.md) - [SKILL.md](readme/SKILL.md) | `readme/VERSION` |

- Each skill is self-contained in its own directory, with its own tests.
- Per-skill version: `<skill>/VERSION`; bump 0.0.1 per commit touching the skill.
- Per-skill changelog: `<skill>/CHANGELOG.md` (where present).
- Tags: `<skill>/v<version>`, e.g. `remember/v0.5.45`.
- Pre-monorepo histories imported with paths rewritten under `<skill>/`; original repos: github.com/sij0sh/foundation and github.com/sij0sh/remember.

<sub>Derived from each skill's `SKILL.md`, `README.md`, and `scripts/`, plus an internal design review of the three skills.</sub>
