<a><img src="docs/assets/readme/hero.svg" alt="The readme skill: brief, cards, and checks" width="100%"></a>

<p align="center">

[How it works](#how-it-works) - [Key terms](#key-terms) - [The parts](#the-parts) - [What the README gets](#what-the-readme-gets) - [Quick reference](#quick-reference) - [Design principles](#design-principles) - [Getting started](#getting-started)

</p>

## How it works

Every run walks the same five steps in order. `done` checks the current step and prints the next one.

<a><img src="docs/assets/readme/how.svg" alt="Pipeline: inspect -&gt; outline -&gt; render -&gt; draft -&gt; verify" width="100%"></a>

## Key terms

<a><img src="docs/assets/readme/terms.svg" alt="Key terms" width="100%"></a>

## The parts

Four parts. Two scripts do the work; the references tell the agent how to write.

<a><img src="docs/assets/readme/part-1.svg" alt="1. Workflow state machine" width="100%"></a>

<a><img src="docs/assets/readme/part-2.svg" alt="2. SVG card renderer" width="100%"></a>

<a><img src="docs/assets/readme/part-3.svg" alt="3. Writing references" width="100%"></a>

<a><img src="docs/assets/readme/part-4.svg" alt="4. Tests" width="100%"></a>

## What the README gets

Headings stay markdown so links and anchors work.

<a><img src="docs/assets/readme/output.svg" alt="What the README gets" width="100%"></a>

## Quick reference

Run files live in the OS temp dir and are deleted on completion.

<a><img src="docs/assets/readme/reference-1.svg" alt="Commands" width="100%"></a>

<a><img src="docs/assets/readme/reference-2.svg" alt="Files" width="100%"></a>

## Design principles

Rules the checks enforce or the step instructions require.

<a><img src="docs/assets/readme/principles.svg" alt="Design principles" width="100%"></a>

## Getting started

<a><img src="docs/assets/readme/start-install.svg" alt="1. Install" width="100%"></a>

```bash
ln -s "$PWD" ~/.agents/skills/readme
ln -s "$PWD" ~/.claude/skills/readme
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
