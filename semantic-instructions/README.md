<a><img src="docs/assets/readme/hero.svg" alt="semantic-instructions: minimal agent instructions" width="100%"></a>

<p align="center">

[The parts](#the-parts) - [Quick reference](#quick-reference) - [Design principles](#design-principles) - [Getting started](#getting-started)

</p>

## The parts

The entire skill is one 8-line `SKILL.md` file with no helper scripts or state machine.

<a><img src="docs/assets/readme/part-1.svg" alt="1. SKILL.md" width="100%"></a>

## Quick reference

Why LLMs struggle to author agentic instructions, and the concrete failure modes of overly verbose context.

<a><img src="docs/assets/readme/reference-1.svg" alt="Why LLMs are bad at writing agent instructions" width="100%"></a>

<a><img src="docs/assets/readme/reference-2.svg" alt="Dangers of overly verbose context" width="100%"></a>

## Design principles

The four constraints encoded in `SKILL.md`.

<a><img src="docs/assets/readme/principles.svg" alt="Design principles" width="100%"></a>

## Getting started

<a><img src="docs/assets/readme/start-install.svg" alt="1. Install" width="100%"></a>

```bash
git clone git@github.com:sij0sh/agent-skills.git
cd agent-skills
ln -s "$PWD/semantic-instructions" ~/.agents/skills/semantic-instructions
ln -s "$PWD/semantic-instructions" ~/.claude/skills/semantic-instructions
```

<a><img src="docs/assets/readme/start-use.svg" alt="2. First run" width="100%"></a>

```bash
cat semantic-instructions/SKILL.md
```

```text
---
name: semantic-instructions
description: Use when creating, editing, reviewing, or simplifing instructions for AI agents (prompts, SKILL.md, AGENTS.md, agent definitions, workflow/eval instructions).
---
```

<a><img src="docs/assets/readme/start-uninstall.svg" alt="3. Uninstall" width="100%"></a>

```bash
rm ~/.agents/skills/semantic-instructions ~/.claude/skills/semantic-instructions
```

<sub>Derived from `SKILL.md`.</sub>
