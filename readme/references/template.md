# README template

`readmeflow.py render` writes the whole README body to a temporary `body.md`. Paste it verbatim and never hand-edit it. `readmeflow.py verify` deletes it on pass. Change the brief and re-render instead.

Layout. `{vis:slot}` = the `visuals[]` with `after: slot`, in brief order. `<divider>` appears only with `chrome.dividers`.

````markdown
<picture><img src="docs/assets/readme/hero.svg" alt="{title}" width="100%"></picture>

{lead[0]}

{lead[1]}

{vis:hero}

<p align="center">

[How it works](#how-it-works) - [Key terms](#key-terms) - [The parts](#the-parts) - ... - [Getting started](#getting-started)

</p>

<divider>
## How it works

{how.intro}

<picture><img src="docs/assets/readme/flow.svg" alt="Pipeline: a -> b -> c" width="100%"></picture>

{vis:how}

1. **a** - {body}
2. **b** - {body}

> [!TIP]
> {how.key_idea}

## Key terms
{vis:terms}
- **{q}**: {a}

## The parts

{parts.intro}

{vis:parts}

### 1. {name} ({badge})

Source: `{file}` | Touches: `{tool}`, `{tool}`

{vis:part-1}

**What it does.** {what}

**Why it matters.** {why}

**How it works.**

- {how[]}

## {output.heading, default "What you get"}   (optional; GFM table; {vis:output})
## Quick reference                             (optional; ### {table.title} + GFM table each; {vis:reference})
## Design principles                           (optional; - **name** (`tag`): body; > [!NOTE] closing; {vis:principles})

## Getting started

{vis:start}

### 1. Install

**Requires:** {install.prereq}

{install.note}

> [!WARNING]                                  (only when listed in `unverified`)
> Untested: this command was not run while writing this README.

```bash
{install.command}
```

### 2. First run
...```text {first_use.expected}```

### 3. Uninstall
...

--- end of body.md; written by hand below ---

{preserved `keep` content, if any}

<sub>{explainer.footer}</sub>
````

## Section rules

| Section | Source field | Rule |
|---|---|---|
| Hero | `title`, `tag`, `tagline`, `lead` | Always. SVG = tag + title + optional one-line tagline. `lead` = markdown under it: what it is, how, one guarantee. |
| How it works | `how` | Optional (`null` omits). Steps in run order; short verb names label the flow chips; `key_idea` = the one insight. |
| Key terms | `terms` | Optional (`null` omits). Noun labels; unpack concepts the parts rely on. |
| The parts | `parts.items` | Always. One `###` per real module; `file` must exist. `badge` adds a label to the heading. |
| What you get | `output` | Optional. Table of what the user/system ends up with. |
| Quick reference | `reference.tables` | Optional. Triggers, defaults, commands, config, env vars. |
| Design principles | `principles` | Optional. Rules enforced by code/tests; `tag` = invariant id or short label. |
| Getting started | brief `install`, `first_use`, `removal` | Always. Steps skipped when `na`; auto-numbered. Keys in `unverified` get a warning alert. |
| Visuals | brief `visuals[]`, `chrome` | Optional. See `visuals.md`. Use 0-3; each must teach something the text cannot show at a glance. |
| Footer | `footer` | Optional. Which files the explainer was derived from. |

## Placement

- Headings, intros, and all copyable text are markdown: anchors, nav, copy, and Ctrl+F work.
- Every image is `<picture><img ...></picture>`, which GitHub does not link. See `design.md`.
- Commands are markdown fences, so GitHub's copy button works.
- Small project: fewer parts, drop optional sections, no visuals beyond the hero. Never pad.
