<picture><img src="docs/assets/readme/hero.svg" alt="readme: hybrid markdown and SVG README writer" width="100%"></picture>

**readme** is an agent skill that turns a temporary JSON brief into a project `README.md`. Prose, tables, and commands render as markdown, so readers can copy and search them.

SVG is kept for the hero, dividers, and diagrams. Deterministic Python scripts render both and refuse to pass until the brief, every SVG, and the README check out.

<picture><img src="docs/assets/readme/before-after.svg" alt="All-SVG cards versus hybrid markdown plus SVG" width="100%"></picture>

<p align="center">

[How it works](#how-it-works) - [The parts](#the-parts) - [Quick reference](#quick-reference) - [Design principles](#design-principles) - [Getting started](#getting-started)

</p>

<picture><img src="docs/assets/readme/divider.svg" alt="" width="100%"></picture>

## How it works

Three stateless commands handle setup, rendering, and verification. The model decides how to inspect the repo and what to write.

<picture><img src="docs/assets/readme/flow.svg" alt="Pipeline: init -&gt; render -&gt; verify" width="100%"></picture>

1. **init** - `readmeflow.py init` writes a fresh `brief.json` skeleton in an OS temp dir and prints its path.
2. **render** - `readmeflow.py render` validates the brief, writes the SVGs under `assets`, and writes `body.md`.
3. **verify** - `readmeflow.py verify` checks the brief, render freshness, every README SVG, and README lint. Then it deletes the temp dir.

> [!TIP]
> **The key idea:** if a reader might copy it or search it, it is markdown. Everything else may be a picture.

<picture><img src="docs/assets/readme/divider.svg" alt="" width="100%"></picture>

## The parts

Stdlib Python scripts render and verify; the references tell the agent how to write and draw.

<picture><img src="docs/assets/readme/architecture.svg" alt="brief.json feeds markdown and SVG renderers; verify lints the README and every SVG" width="100%"></picture>

### 1. readmeflow.py (CLI)

Source: `scripts/readmeflow.py` | Touches: `init`, `render`, `verify`, `--root`

**What it does.** The one command-line entry point. Creates the temp brief, renders, and verifies the brief, SVGs, and final `README.md`.

**Why it matters.** Deterministic checks catch stale renders, broken links, and unsafe SVGs without putting the model on workflow rails.

**How it works.**

- `verify` fails when any rendered file differs from what the brief produces.
- Runs `svglint` on every local SVG the README references, generated or hand-written.
- Lints `README.md` for ASCII, placeholders, links, verbatim commands, and `body.md`.
- Deletes the temp dir once every check passes.

### 2. mdbody.py (Markdown body)

Source: `scripts/mdbody.py`

**What it does.** Turns the brief into the README body: markdown sections plus `<picture>` tags for the hero, flow, dividers, and visuals.

**Why it matters.** Readers can select, copy, and Ctrl+F every sentence, and images no longer link to the raw SVG.

**How it works.**

- Steps, terms, parts, tables, and principles render as plain markdown and GFM tables.
- Key idea, closing note, and untested commands use GitHub alerts.
- Places each `visuals[]` item at its `after` slot.
- Deletes stale generated SVGs and old card files; never touches `kind: file` SVGs.

### 3. svgrecipes.py and svgkit.py (Visuals)

Source: `scripts/svgrecipes.py` | Touches: `flow`, `graph`, `bars`, `loop`, `layers`, `compare`

**What it does.** Draws the hero, divider, and data-driven diagrams from short specs, on a shared palette and primitive kit.

**Why it matters.** The agent can add diagrams without hand-placing curves or colors, and custom SVGs reuse the same look.

**How it works.**

- Literal hex colors; dark mode repeats only color rules inside a media query.
- Every animation stops under `prefers-reduced-motion`; the rest state is the final picture.
- `svgkit` exposes `node`, `edge`, `bar`, and `svg_doc` for freeform `kind: file` visuals.

### 4. svglint.py (SVG lint)

Source: `scripts/svglint.py`

**What it does.** Checks any SVG against the invariants GitHub and Qt SVG viewers need.

**Why it matters.** Free rein for the agent's diagrams stays safe: a bad SVG fails `verify` instead of shipping.

**How it works.**

- Valid XML, ASCII, `viewBox`, `width="100%"`, `role`, title, and desc.
- No `var()`, scripts, external references, or `clipPath` outside `defs`.
- At most 80 words of text; motion needs a reduced-motion guard.

### 5. references/ (Specs and examples)

Source: `references/visuals.md` | Touches: `design.md`, `template.md`, `visuals.md`, `style.md`, `examples/`

**What it does.** Documents the brief schema, layout, recipes, lint rules, voice, and reusable example SVGs.

**Why it matters.** Keeps `SKILL.md` short while giving the model exact schema and drawing context on demand.

**How it works.**

- `visuals.md` maps what the reader needs to see to a recipe kind.
- `examples/` holds one lint-clean SVG per recipe plus a freeform `svgkit` script.

<picture><img src="docs/assets/readme/divider.svg" alt="" width="100%"></picture>

## Quick reference

Commands and visual kinds.

### Commands

| Command | What it does |
|---|---|
| `readmeflow.py init` | Write a fresh temp `brief.json` skeleton and print the brief and body paths. |
| `readmeflow.py render` | Validate `brief.json`, write SVGs under `assets`, and write `body.md`. |
| `readmeflow.py verify` | Check brief, render, SVGs, and `README.md`; delete the temp dir on pass. |
| `svglint.py FILE.svg` | Lint a hand-written SVG before it goes in the README. |

Pass `--root DIR` when running outside the target repository root.

### Visual kinds

| kind | Shows |
|---|---|
| `flow` | Linear pipeline |
| `graph` | Which part feeds which |
| `loop` | A cycle that repeats until a condition |
| `layers` | What sits on top of what |
| `compare` | Before and after |
| `bars` | Measured numbers, with a cited `source` |
| `file` | Anything else, written by the agent and linted |

<picture><img src="docs/assets/readme/divider.svg" alt="" width="100%"></picture>

## Design principles

Rules enforced by the renderer and verifier.

- **Words are markdown** (`copyable`): Anything a reader might copy or search renders as markdown. SVG text is capped at 80 words.
- **Pictures do not link** (`unlinked`): Images are wrapped in `<picture>`, which GitHub leaves unlinked. A bare image would open the raw SVG.
- **Never edit generated files** (`derived`): SVGs and `body.md` are regenerated from `brief.json`. `verify` fails if files drift from the brief.
- **Commands from source** (`verbatim`): Install, first-run, and removal commands appear word for word. Unrun commands get an untested warning.
- **Renders everywhere** (`qt-safe`): No CSS variables or loose clip paths, so KDE Dolphin and Gwenview thumbnails render the light palette.

<picture><img src="docs/assets/readme/divider.svg" alt="" width="100%"></picture>

## Getting started

### 1. Install

**Requires:** Python 3.9+

Clone the repo and symlink `readme` into your agent skills directory.

```bash
git clone git@github.com:sij0sh/agent-skills.git
cd agent-skills
ln -s "$PWD/readme" ~/.agents/skills/readme
ln -s "$PWD/readme" ~/.claude/skills/readme
```

### 2. First run

In the agent, invoke `/readme`. To initialize a temp brief directly:

```bash
python3 ~/.agents/skills/readme/scripts/readmeflow.py init
```

```text
brief: /tmp/readme-skill-8781bfcbbc5a/brief.json
body: /tmp/readme-skill-8781bfcbbc5a/body.md
```

### 3. Uninstall

Removes the skill symlinks. Generated READMEs and SVGs stay in your repos.

```bash
rm ~/.agents/skills/readme ~/.claude/skills/readme
```

<sub>Derived from `SKILL.md`, `scripts/`, `references/`, and `tests/`.</sub>
