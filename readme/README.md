![The readme skill: brief, cards, and checks](docs/assets/readme/hero.svg)

<details><summary>md</summary>

**Agent skills 101**

# The readme skill: brief, cards, and checks

**readme** is an agent skill that writes a project's `README.md` as a 101 explainer: key terms, how the project works, what each part does and why, plus Install, Getting started and Uninstall. Sections render as SVG cards that keep their design on GitHub, each with a copyable markdown twin.

The agent never decides when it is finished. A script hands out one step at a time and refuses to advance until that step's check passes.

</details>

<p align="center">

[Key terms](#key-terms) - [How it works](#how-it-works) - [The parts](#the-parts) - [What the README gets](#what-the-readme-gets) - [Quick reference](#quick-reference) - [Design principles](#design-principles) - [Install](#install) - [Getting started](#getting-started) - [Uninstall](#uninstall)

</p>

## Key terms

![Key terms](docs/assets/readme/terms.svg)

<details><summary>md</summary>

- **What is a "skill"?** A folder with a `SKILL.md` that an agent harness (Pi, Claude Code) loads on demand. This one is invoked by name; model invocation is disabled.
- **What is "the brief"?** `.agents/readme/brief.json` in the target project. The agent writes its findings and the explainer content there; the scripts only read it.
- **What is a "card"?** One README section rendered as a standalone SVG. GitHub strips CSS from README HTML but keeps it inside a linked SVG, so the design survives.
- **What is the "md twin"?** The same section as plain markdown, inside a `<details>` toggle under each card. Text that can be copied, searched and read by screen readers.
- **What is "body.md"?** `.agents/readme/body.md`: every card plus its md twin, generated from the brief. The agent pastes it into the README unchanged.
- **What is a "step check"?** Code that runs on `done` and either advances the workflow or prints what is still missing. The agent cannot skip it.

</details>

## How it works

![Pipeline: inspect -> outline -> render -> draft -> verify](docs/assets/readme/how.svg)

<details><summary>md</summary>

Every run walks the same five steps in order. `start` begins a run, `done` checks the current step and prints the next one, `status` reprints it after a context reset.

`inspect -> outline -> render -> draft -> verify`

1. **inspect** - Read the project: docs, manifest, source modules, config, install and removal paths. Record `sources`, `install`, `first_use` and `removal`; only commands found in the repo.
2. **outline** - Fill `explainer` in the brief: lead, terms, steps, parts with What/How/Why, optional output, reference and principles. Checked against field caps, ASCII, and that each part's file exists.
3. **render** - `svgcards.py render` writes one SVG per section and `body.md`. The check re-renders in memory and fails if anything on disk is missing or stale.
4. **draft** - Paste `body.md` verbatim, then add `## Install`, `## Getting started` and `## Uninstall` with the brief's commands word for word.
5. **verify** - Run install and first use when safe. The lint checks ASCII, placeholders, local links, required headings, verbatim commands, and that `body.md` is still intact.

> **The key idea:** content lives in one JSON brief. The SVG card and its markdown twin are both generated from it, so the picture and the copyable text can never disagree.

</details>

## The parts

![Part 1: Workflow state machine](docs/assets/readme/part-1.svg)

<details><summary>md</summary>

Four parts. Two scripts do the work; the references tell the agent how to write.

### 1. Workflow state machine

Source: `scripts/readmeflow.py`
Touches: `start`, `status`, `done`, `--root`, `workflow.json`, `brief.json`

**What it does.** Drives a run step by step. It prints the current step's instructions, and on `done` runs that step's check before moving on. When `verify` passes it deletes the run state and prints what to report.

**How it works.**

- Steps run in fixed order: inspect, outline, render, draft, verify.
- `start` writes a brief skeleton and replaces any unfinished run.
- Each check names every missing field at once, e.g. `install` needs exactly one of `command` or `na`.
- The brief must be ASCII; non-ASCII characters are listed and refused.

**Why it matters.** An agent left alone declares victory early: it skips reading the project, invents commands, or forgets a section. A script with hard checks turns "done" into something that can be tested.

</details>

![Part 2: SVG card renderer](docs/assets/readme/part-2.svg)

<details><summary>md</summary>

### 2. SVG card renderer

Source: `scripts/svgcards.py`
Touches: `render`, `validate`, `body.md`, `docs/assets/readme/`

**What it does.** Turns the brief's `explainer` into SVG cards (hero, terms, how it works, one per part, tables, principles) and writes `body.md` with each card, its md twin, and a nav line.

**How it works.**

- Fixed width 880; height grows with text. Words wrap by estimated character width.
- `code` and **bold** in fields become mono and bold text spans.
- A light palette switches to dark under `prefers-color-scheme: dark`.
- The pipeline flow animates and stops under `prefers-reduced-motion`.
- Cards from an earlier run that no longer exist are deleted.

**Why it matters.** GitHub strips `<style>`, classes and ids from README HTML, so a styled layout only survives as an image. Generating both views from one source keeps the copyable text honest.

</details>

![Part 3: Writing references](docs/assets/readme/part-3.svg)

<details><summary>md</summary>

### 3. Writing references

Source: `references`
Touches: `template.md`, `style.md`, `design.md`, `examples.md`

**What it does.** What the agent reads before it writes: section order, the 101 voice, the card catalogue with field caps, and weak-vs-better examples.

**How it works.**

- `template.md`: section order and which brief field feeds each section.
- `style.md`: define terms before use, What/How/Why, numbers only from source, ASCII only.
- `design.md`: colours, components, caps, GitHub SVG limits.
- `examples.md`: weak and better versions of each field.

**Why it matters.** The checks catch missing fields, not weak writing. The references set the bar for the text itself, so a new project gets the same voice and structure every time.

</details>

![Part 4: Tests](docs/assets/readme/part-4.svg)

<details><summary>md</summary>

### 4. Tests

Source: `tests`
Touches: `test_readmeflow.py`, `test_svgcards.py`, `fixtures/explainer.json`

**What it does.** Drive the real scripts in a temp project: a full run, every refusal, and the renderer's output.

**How it works.**

- Workflow tests call the CLI as a subprocess, step by step.
- Renderer tests parse every SVG as XML and check ASCII, escaping, dark mode and the motion guard.
- The fixture is a real explainer: the pi-graft extension.

**Why it matters.** The checks are the product. If a check stops refusing bad input, nothing else notices, so each refusal has a test.

</details>

## What the README gets

![What the README gets](docs/assets/readme/output.svg)

<details><summary>md</summary>

Generated sections first, written ones after. Headings stay markdown so links and anchors work.

| Section | Source | Form |
|---|---|---|
| Hero + nav | `title`, `tag`, `lead` | SVG card + md twin; nav links to every section |
| Key terms | `terms` | SVG card + md twin |
| How it works | `how` | Animated flow, step cards, key idea callout + md twin |
| The parts | `parts.items` | One SVG card per part + md twin |
| Output, reference, principles | `output`, `reference`, `principles` | Optional; SVG cards + md twins |
| Install / Getting started / Uninstall | `install`, `first_use`, `removal` | Plain markdown, commands verbatim |

</details>

## Quick reference

![Commands](docs/assets/readme/reference-1.svg)

<details><summary>md</summary>

Commands and files. All paths are relative to the project being documented.

**Commands**

| Command | Effect |
|---|---|
| `readmeflow.py start` | Begin a run; write the brief skeleton; print step 1. |
| `readmeflow.py done` | Check the current step; print the next one, or DONE. |
| `readmeflow.py status` | Reprint the current step without changing anything. |
| `svgcards.py render` | Write the SVG cards and `body.md` from the brief. |
| `--root PATH` | Run against another project root (both scripts). |

</details>

![Files](docs/assets/readme/reference-2.svg)

<details><summary>md</summary>

**Files**

| Path | Owner | Contents |
|---|---|---|
| `.agents/readme/workflow.json` | script | Current step. Removed when the run finishes. |
| `.agents/readme/brief.json` | agent | Findings and the explainer spec. |
| `.agents/readme/body.md` | script | Generated README sections. |
| `docs/assets/readme/*.svg` | script | Cards. Folder set by `assets` in the brief. |

</details>

## Design principles

![Design principles](docs/assets/readme/principles.svg)

<details><summary>md</summary>

Rules the checks enforce or the step instructions require.

- **Never invent a command** (`verbatim`): Install, first use and removal commands come from the repo and must appear in the README word for word. Commands that could not be run are marked untested.
- **Generated means untouched** (`single source`): Cards and `body.md` are never edited by hand. Change the brief and render again; the render and verify checks fail on drift.
- **ASCII only** (`ascii`): Brief, README and SVG text use straight quotes and plain dashes. Non-ASCII characters are listed and refused.
- **No dependencies** (`stdlib`): Both scripts use the Python 3.9+ standard library only. Nothing to install beyond Python.

> **Script owns the state:** the agent edits the brief; only `done` moves the workflow forward.

</details>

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

`start` wrote the brief skeleton to `.agents/readme/brief.json` and printed step 1. Each `done` checks a step and prints the next, until `DONE`.

## Uninstall

```bash
rm ~/.agents/skills/readme ~/.claude/skills/readme
```

Removes the symlinks only. Projects keep their `.agents/readme/` run files and generated `docs/assets/readme/` cards.

<sub>Derived from `SKILL.md`, `scripts/readmeflow.py`, `scripts/svgcards.py`, `references/`, and `tests/`.</sub>
