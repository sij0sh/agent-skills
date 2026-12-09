<a><img src="docs/assets/readme/hero.svg" alt="foundation: automated guardrails for agent-built codebases" width="100%"></a>

<p align="center">

[How it works](#how-it-works) - [The parts](#the-parts) - [Quick reference](#quick-reference) - [Design principles](#design-principles) - [Getting started](#getting-started)

</p>

## How it works

Every `/foundation` run follows four steps in order.

<a><img src="docs/assets/readme/how.svg" alt="Pipeline: audit -&gt; propose -&gt; wire -&gt; verify" width="100%"></a>

## The parts

Two stdlib Python scripts do the checking; starter templates do the wiring.

<a><img src="docs/assets/readme/part-1.svg" alt="1. check_convictions.py" width="100%"></a>

<a><img src="docs/assets/readme/part-2.svg" alt="2. topology.py" width="100%"></a>

<a><img src="docs/assets/readme/part-3.svg" alt="3. assets/" width="100%"></a>

## Quick reference

The seven guardrails (`convictions`) and what each one requires to pass.

<a><img src="docs/assets/readme/reference-1.svg" alt="The 7 guardrails" width="100%"></a>

## Design principles

Rules enforced across every audit and wire run.

<a><img src="docs/assets/readme/principles.svg" alt="Design principles" width="100%"></a>

## Getting started

<a><img src="docs/assets/readme/start-install.svg" alt="1. Install" width="100%"></a>

```bash
git clone git@github.com:sij0sh/agent-skills.git
cd agent-skills
ln -s "$PWD/foundation" ~/.agents/skills/foundation
ln -s "$PWD/foundation" ~/.claude/skills/foundation
```

<a><img src="docs/assets/readme/start-use.svg" alt="2. First run" width="100%"></a>

```bash
python3 ~/.agents/skills/foundation/scripts/check_convictions.py --root .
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
rm ~/.agents/skills/foundation ~/.claude/skills/foundation
```

<sub>Derived from `SKILL.md`, `scripts/check_convictions.py`, `scripts/topology.py`, and `assets/`.</sub>
