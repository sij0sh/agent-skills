<a><img src="docs/assets/readme/hero.svg" alt="readme: script-gated README writer with SVG cards" width="100%"></a>

<p align="center">

[How it works](#how-it-works) - [The parts](#the-parts) - [Quick reference](#quick-reference) - [Design principles](#design-principles) - [Getting started](#getting-started)

</p>

## How it works

Every `/readme` run walks the same five steps in order. `done` checks the current step and prints the next one.

<a><img src="docs/assets/readme/how.svg" alt="Pipeline: inspect -&gt; outline -&gt; render -&gt; draft -&gt; verify" width="100%"></a>

## The parts

Two stdlib Python scripts enforce the pipeline and render the cards; four reference docs guide the writing.

<a><img src="docs/assets/readme/part-1.svg" alt="1. readmeflow.py" width="100%"></a>

<a><img src="docs/assets/readme/part-2.svg" alt="2. svgcards.py" width="100%"></a>

<a><img src="docs/assets/readme/part-3.svg" alt="3. references/" width="100%"></a>

## Quick reference

CLI commands for running or inspecting a workflow.

<a><img src="docs/assets/readme/reference-1.svg" alt="Commands" width="100%"></a>

## Design principles

Rules enforced by the workflow and renderer checks.

<a><img src="docs/assets/readme/principles.svg" alt="Design principles" width="100%"></a>

## Getting started

<a><img src="docs/assets/readme/start-install.svg" alt="1. Install" width="100%"></a>

```bash
git clone git@github.com:sij0sh/agent-skills.git
cd agent-skills
ln -s "$PWD/readme" ~/.agents/skills/readme
ln -s "$PWD/readme" ~/.claude/skills/readme
```

<a><img src="docs/assets/readme/start-use.svg" alt="2. First run" width="100%"></a>

```bash
python3 ~/.agents/skills/readme/scripts/readmeflow.py start
```

```text
STEP: INSPECT
Read the project before writing. Cover what exists:
```

<a><img src="docs/assets/readme/start-uninstall.svg" alt="3. Uninstall" width="100%"></a>

```bash
rm ~/.agents/skills/readme ~/.claude/skills/readme
```

<sub>Derived from `SKILL.md`, `scripts/readmeflow.py`, `scripts/svgcards.py`, `references/`, and `tests/`.</sub>
