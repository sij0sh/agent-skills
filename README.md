<a><img src="docs/assets/readme/hero.svg" alt="agent-skills: minimal skills for coding agents" width="100%"></a>

<p align="center">

[The parts](#the-parts) - [Quick reference](#quick-reference) - [Design principles](#design-principles) - [Getting started](#getting-started)

</p>

## The parts

Each skill lives in its own folder with its own `SKILL.md`, README, and (where deterministic checks apply) scripts and tests.

<a><img src="docs/assets/readme/part-1.svg" alt="1. foundation" width="100%"></a>

<a><img src="docs/assets/readme/part-2.svg" alt="2. remember" width="100%"></a>

<a><img src="docs/assets/readme/part-3.svg" alt="3. readme" width="100%"></a>

<a><img src="docs/assets/readme/part-4.svg" alt="4. semantic-instructions" width="100%"></a>

## Quick reference

When to reach for each skill, and how minimal skills differ from verbose prompt rails.

<a><img src="docs/assets/readme/reference-1.svg" alt="When to use each skill" width="100%"></a>

<a><img src="docs/assets/readme/reference-2.svg" alt="Minimal skills vs. verbose prompt rails" width="100%"></a>

## Design principles

What all four skills share under the hood.

<a><img src="docs/assets/readme/principles.svg" alt="Design principles" width="100%"></a>

## Getting started

<a><img src="docs/assets/readme/start-install.svg" alt="1. Install" width="100%"></a>

```bash
git clone git@github.com:sij0sh/agent-skills.git
cd agent-skills
for s in foundation remember readme semantic-instructions; do
  ln -s "$PWD/$s" ~/.agents/skills/$s
  ln -s "$PWD/$s" ~/.claude/skills/$s
done
```

<a><img src="docs/assets/readme/start-use.svg" alt="2. First run" width="100%"></a>

```bash
python3 foundation/scripts/check_convictions.py --root .
```

```text
Convictions (/path/to/agent-skills)
----------------------------------------------------------------
[PASS] runtime-parity
[PASS] hexagonal-boundaries
[PASS] topology-budgets
[NA  ] derived-maps
       - Marked n/a in .agents/foundation.json.
[PASS] static-hygiene
[PASS] secrets-hygiene
[PASS] tamper-resistance
----------------------------------------------------------------
PASS
```

<a><img src="docs/assets/readme/start-uninstall.svg" alt="3. Uninstall" width="100%"></a>

```bash
rm ~/.agents/skills/{foundation,remember,readme,semantic-instructions} ~/.claude/skills/{foundation,remember,readme,semantic-instructions}
rm -rf ~/.cache/remember
```

<sub>Derived from `foundation/SKILL.md`, `remember/SKILL.md`, `readme/SKILL.md`, `semantic-instructions/SKILL.md`, each skill's README, `mise.toml`, and `readme/scripts/`.</sub>
