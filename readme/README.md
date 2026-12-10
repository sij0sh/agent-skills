<a><img src="docs/assets/readme/hero.svg" alt="readme: SVG-card README renderer and verifier" width="100%"></a>

<p align="center">

[How it works](#how-it-works) - [The parts](#the-parts) - [Quick reference](#quick-reference) - [Design principles](#design-principles) - [Getting started](#getting-started)

</p>

## How it works

Three stateless script commands handle setup, rendering, and verification; the model decides how to inspect and write.

<a><img src="docs/assets/readme/how.svg" alt="Pipeline: init -&gt; render -&gt; verify" width="100%"></a>

## The parts

Two stdlib Python scripts initialize, render, and verify; four reference docs specify layout, caps, and style.

<a><img src="docs/assets/readme/part-1.svg" alt="1. readmeflow.py" width="100%"></a>

<a><img src="docs/assets/readme/part-2.svg" alt="2. svgcards.py" width="100%"></a>

<a><img src="docs/assets/readme/part-3.svg" alt="3. references/" width="100%"></a>

## Quick reference

CLI commands for initializing, rendering, and verifying a README.

<a><img src="docs/assets/readme/reference-1.svg" alt="Commands" width="100%"></a>

## Design principles

Rules enforced by the renderer and verifier.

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
python3 ~/.agents/skills/readme/scripts/readmeflow.py init
```

```text
brief: /tmp/readme-skill-8781bfcbbc5a/brief.json
body: /tmp/readme-skill-8781bfcbbc5a/body.md
```

<a><img src="docs/assets/readme/start-uninstall.svg" alt="3. Uninstall" width="100%"></a>

```bash
rm ~/.agents/skills/readme ~/.claude/skills/readme
```

<sub>Derived from `SKILL.md`, `scripts/readmeflow.py`, `scripts/svgcards.py`, `references/`, and `tests/`.</sub>
