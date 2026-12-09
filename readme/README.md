![The readme skill: brief, cards, and checks](docs/assets/readme/hero.svg)

<p align="center">

[Key terms](#key-terms) - [How it works](#how-it-works) - [The parts](#the-parts) - [What the README gets](#what-the-readme-gets) - [Quick reference](#quick-reference) - [Design principles](#design-principles) - [Install](#install) - [Getting started](#getting-started) - [Uninstall](#uninstall)

</p>

## Key terms

![Key terms](docs/assets/readme/terms.svg)

## How it works

![Pipeline: inspect -> outline -> render -> draft -> verify](docs/assets/readme/how.svg)

## The parts

![Part 1: Workflow state machine](docs/assets/readme/part-1.svg)

![Part 2: SVG card renderer](docs/assets/readme/part-2.svg)

![Part 3: Writing references](docs/assets/readme/part-3.svg)

![Part 4: Tests](docs/assets/readme/part-4.svg)

## What the README gets

![What the README gets](docs/assets/readme/output.svg)

## Quick reference

![Commands](docs/assets/readme/reference-1.svg)

![Files](docs/assets/readme/reference-2.svg)

## Design principles

![Design principles](docs/assets/readme/principles.svg)

## Install

Needs Python 3.9+. Nothing to build. Symlink this checkout into each harness's skills directory:

```bash
ln -s "$PWD" ~/.agents/skills/readme
ln -s "$PWD" ~/.claude/skills/readme
```

Model invocation is disabled in `SKILL.md`; invoke the skill by name (`/readme`).

## Getting started

In the agent, from the project to document, ask for `/readme`. The agent runs the workflow itself. To see the first step directly:

```bash
python3 ~/.agents/skills/readme/scripts/readmeflow.py start
```

```text
STEP: INSPECT
Read the project before writing. Cover what exists:
```

`start` wrote the temporary brief skeleton and printed step 1. Each `done` checks a step and prints the next, until `DONE`.

## Uninstall

```bash
rm ~/.agents/skills/readme ~/.claude/skills/readme
```

Removes the symlinks only. Projects keep no `.agents/readme/` run files; only the generated `docs/assets/readme/` cards and `README.md` remain.

<sub>Derived from `SKILL.md`, `scripts/readmeflow.py`, `scripts/svgcards.py`, `references/`, and `tests/`.</sub>
