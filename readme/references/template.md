# README template

Explainer rendered as GitHub-safe SVG cards (hero, how it works, key terms, parts, output, reference, principles, getting started).

`svgcards.py render` writes the whole README body to a temporary `body.md` (deleted by `readmeflow.py` after `verify` passes), including `## Getting started` with the brief's commands as copyable fences. Paste `body.md` verbatim; never hand-edit it. Change the brief and re-render instead.

````markdown
<a><img src="docs/assets/readme/hero.svg" alt="{title}" width="100%"></a>

<p align="center">

[How it works](#how-it-works) - [Key terms](#key-terms) - [The parts](#the-parts) - [What the README gets](#what-the-readme-gets) - [Quick reference](#quick-reference) - [Design principles](#design-principles) - [Getting started](#getting-started)

</p>

## How it works

{how.intro}

<a><img src="docs/assets/readme/how.svg" alt="Pipeline: a -> b -> c" width="100%"></a>

## Key terms

<a><img src="docs/assets/readme/terms.svg" alt="Key terms" width="100%"></a>

## The parts

{parts.intro}

<a><img src="docs/assets/readme/part-1.svg" alt="1. ..." width="100%"></a>

## {output.heading, default "What you get"}     (optional)
## Quick reference                               (optional, one svg per table)
## Design principles                             (optional)

## Getting started

<a><img src="docs/assets/readme/start-install.svg" alt="1. Install" width="100%"></a>

```bash
{install.command}
```

<a><img src="docs/assets/readme/start-use.svg" alt="2. First run" width="100%"></a>

```bash
{first_use.command}
```

```text
{first_use.expected}
```

<a><img src="docs/assets/readme/start-uninstall.svg" alt="3. Uninstall" width="100%"></a>

```bash
{removal.command}
```

--- end of body.md; written by hand below ---

{preserved `keep` content, if any}

<sub>{explainer.footer}</sub>
````

## Section rules

| Section | Source field | Rule |
|---|---|---|
| Hero | `title`, `tag`, `lead` | Always. What it is, how, one key guarantee. `tag` optional; never `101`. |
| How it works | `how` | Optional (`null` to omit). Steps in run order; plain language; `key_idea` = the one insight. |
| Key terms | `terms` | Optional (`null` to omit). Noun labels; unpack concepts the parts rely on. |
| The parts | `parts.items` | Always. One card per real module; `file` must exist. Optional `badge` overrides the teal pill text. |
| What you get | `output` | Optional. Table of what the user/system ends up with. |
| Quick reference | `reference.tables` | Optional. Triggers, defaults, commands, config, env vars. |
| Design principles | `principles` | Optional. Rules enforced by code/tests; `tag` = invariant id or short label. |
| Getting started | brief `install`, `first_use`, `removal` | Always. Generated. Install / Uninstall cards skipped when `na`; badges auto-number. `note` = what the command does (or what remains after removal); `install.prereq` = pill. Keys in `unverified` get an `untested` pill. |
| Footer | `footer` | Optional. Which files the explainer was derived from. |

## Placement

- Headings and section intros stay markdown: anchors, nav, and Ctrl+F work.
- Images use `<a><img ...></a>`: an href-less `<a>` stops GitHub from wrapping the image in a link to the raw SVG.
- Commands stay markdown fences so GitHub's copy button works.
- Small project: fewer parts, drop optional sections. Never pad.
