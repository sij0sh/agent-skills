# README template

101 explainer rendered as GitHub-safe SVG cards (hero, key terms, pipeline, parts, output, reference, principles), followed by plain-markdown Install, Getting started, and Uninstall.

`svgcards.py render` writes everything above `## Install` to a temporary `body.md` (which `readmeflow.py` deletes automatically after `verify` passes). Paste `body.md` verbatim; never hand-edit it. Change the brief and re-render instead.

````markdown
![{title}](docs/assets/readme/hero.svg)

<p align="center">

[Key terms](#key-terms) - [How it works](#how-it-works) - [The parts](#the-parts) - [What the README gets](#what-the-readme-gets) - [Quick reference](#quick-reference) - [Design principles](#design-principles) - [Install](#install) - [Getting started](#getting-started) - [Uninstall](#uninstall)

</p>

## Key terms

![Key terms](docs/assets/readme/terms.svg)

## How it works

![Pipeline: a -> b -> c](docs/assets/readme/how.svg)

## The parts

![Part 1: ...](docs/assets/readme/part-1.svg)

## {output.heading, default "What you get"}     (optional)
## Quick reference                               (optional, one svg per table)
## Design principles                             (optional)

--- end of body.md; written by hand below ---

## Install

{Prerequisite only if it blocks setup: OS, runtime version, account, API key.}

```bash
{install.command}
```

## Getting started

```bash
{first_use.command}
```

```text
{first_use.expected}
```

{One sentence: what just happened, in the terms defined above.}

## Uninstall

```bash
{removal.command}
```

{What remains (config, data, account) only if verified.}

<sub>{explainer.footer}</sub>
````

## Section rules

| Section | Source field | Rule |
|---|---|---|
| Hero | `title`, `tag`, `lead` | Always. What it is + one key guarantee. No hype. |
| Key terms | `terms` | Always. Every term later cards use without defining. |
| How it works | `how` | Always. Steps in run order; `key_idea` = the one insight. |
| The parts | `parts.items` | Always. One card per real module; `file` must exist. |
| What you get | `output` | Optional. Table of what the user/system ends up with. |
| Quick reference | `reference.tables` | Optional. Triggers, defaults, commands, config, env vars. |
| Design principles | `principles` | Optional. Rules enforced by code/tests; `tag` = invariant id or short label. |
| Install | brief `install` | Skip when `install.na`. Exact copyable command. |
| Getting started | brief `first_use` | Always. One immediate win, real output. Hosted app: click path. |
| Uninstall | brief `removal` | Skip when `removal.na`. Plugins: disable/remove. |
| Footer | `footer` | Optional. Which files the explainer was derived from. |

## Placement

- Headings stay markdown so anchors and the nav line work.
- Install / Getting started / Uninstall are plain markdown: commands must stay copyable.
- Small project: fewer parts, drop optional sections. Never pad.
