<picture><img src="docs/assets/readme/hero.svg" alt="semantic-instructions: minimal agent instructions" width="100%"></picture>

**semantic-instructions** is an 8-line skill for drafting, editing, and simplifying instructions for AI agents.

LLMs are surprisingly bad at writing agentic instructions on their own. Treat this skill as a tight starting point, then hand-edit the result.

<picture><img src="docs/assets/readme/rails-vs-minimal.svg" alt="Verbose prompt rails versus minimal instructions" width="100%"></picture>

<p align="center">

[The parts](#the-parts) - [Quick reference](#quick-reference) - [Design principles](#design-principles) - [Getting started](#getting-started)

</p>

<picture><img src="docs/assets/readme/divider.svg" alt="" width="100%"></picture>

## The parts

The entire skill is one 8-line `SKILL.md` file with no helper scripts or state machine.

### 1. SKILL.md (Prompt skill)

Source: `SKILL.md` | Touches: `SKILL.md`, `AGENTS.md`, `prompts`, `evals`

**What it does.** Steers an agent to draft the shortest instruction set that achieves the intended outcome, ready for a final human edit.

**Why it matters.** Every extra line competes for attention and gives the agent verbose prose patterns to mirror.

**How it works.**

- Keeps only non-inferable context, constraints, formats, and safety boundaries.
- States the goal and completion condition while leaving method to the agent.
- Drops rules with no behavioral effect and tests literal compliance against intent.
- Uses plain sentences with no bold-label bullets or contrast slogans.

<picture><img src="docs/assets/readme/divider.svg" alt="" width="100%"></picture>

## Quick reference

Why LLMs struggle to author agentic instructions, and the concrete failure modes of overly verbose context.

### Why LLMs are bad at writing agent instructions

| Model habit | Why it happens | Why hand-editing still matters |
|---|---|---|
| Verbosity bias | Post-training rewards thorough, defensive prose, so models pad prompts with obvious advice. | A human immediately spots sentences that add zero new information and cuts them. |
| Blind-spot confusion | Models struggle to separate universal coding knowledge from project-specific constraints. | You know which facts are genuinely non-obvious to a fresh session. |
| Procedural reflex | Asked to instruct another agent, models default to numbered step-by-step checklists. | Hand-editing turns rigid workflow rails back into clear goals and boundaries. |
| AI-prose tells | Models reach for bold-label bullets and contrast slogans that downstream agents mirror. | Rewriting in plain sentences sets the register you actually want back. |

Use this skill to get a stripped-down first draft, then edit it by hand before committing.

### Dangers of overly verbose context

| Failure mode | What goes wrong | Minimal alternative |
|---|---|---|
| Workflow rails | Step-by-step procedures override a frontier model's own reasoning loop and waste turns. | State the goal and completion condition; specify order only when it truly matters. |
| Context dilution | Restating baseline competence crowds out real constraints and project-specific facts. | Include only context, formats, or safety limits the agent cannot infer on its own. |
| Style mirroring | Bold-label bullets and contrast slogans train the model to emit the same AI prose tells. | Write plain, direct sentences that model the exact register you want back. |
| No-op rules | Rules that repeat default behavior add tokens without changing any decision. | Remove any rule whose deletion would leave model behavior unchanged. |

Use deterministic scripts for objective checks (lint, AST, links); use minimal prose for pure judgment.

<picture><img src="docs/assets/readme/divider.svg" alt="" width="100%"></picture>

## Design principles

The four constraints encoded in `SKILL.md`.

- **Shortest sufficient set** (`minimal`): Write the shortest instruction set that achieves the intended outcome. If one sentence gives the agent what it needs, use one sentence.
- **Fill missing context only** (`gaps`): Keep only sentences that supply context, constraints, formats, or safety boundaries the agent cannot infer on its own.
- **Leave method to the agent** (`goals`): State the goal and completion condition. Prescribe steps only when execution order or technique genuinely matters.
- **Test necessity and compliance** (`verify`): Remove rules with no effect on behavior, check whether literal compliance could miss intent, and ask about consequential ambiguity.

> [!NOTE]
> **The core idea:** use the skill as a clean starting point, then edit by hand--every unnecessary word dilutes attention and teaches bad prose habits.

<picture><img src="docs/assets/readme/divider.svg" alt="" width="100%"></picture>

## Getting started

### 1. Install

Clone the repo and symlink `semantic-instructions` where your coding agent discovers skills.

> [!WARNING]
> Untested: this command was not run while writing this README.

```bash
git clone git@github.com:sij0sh/agent-skills.git
cd agent-skills
ln -s "$PWD/semantic-instructions" ~/.agents/skills/semantic-instructions
ln -s "$PWD/semantic-instructions" ~/.claude/skills/semantic-instructions
```

### 2. First run

The skill activates automatically when authoring or reviewing agent instructions. Inspect the full 8-line prompt:

```bash
cat semantic-instructions/SKILL.md
```

```text
---
name: semantic-instructions
description: Use when creating, editing, reviewing, or simplifing instructions for AI agents (prompts, SKILL.md, AGENTS.md, agent definitions, workflow/eval instructions).
---
```

### 3. Uninstall

Removes the skill symlinks. Files you edited with the skill stay intact.

> [!WARNING]
> Untested: this command was not run while writing this README.

```bash
rm ~/.agents/skills/semantic-instructions ~/.claude/skills/semantic-instructions
```

<sub>Derived from `SKILL.md`.</sub>
