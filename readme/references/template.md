# README Template (7 Dimensions)

`readmeflow.py render` writes `hero.svg` and the complete README body to `/tmp/.../body.md`. Paste `body.md` into `README.md` verbatim. Never hand-edit `hero.svg` or `body.md`; edit `brief.json` and re-render.

## Rendered Layout

````markdown
<picture><img src="docs/assets/readme/hero.svg" alt="{project}" width="100%"></picture>

[![CI](...)](...) [![License](...)](...)       (optional; 0-4 badges)

{pitch}

<picture>                                       (proof.kind == "image"; dark source optional)
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/readme/proof-dark.png">
  <img src="docs/assets/readme/proof.png" alt="{proof.alt}" width="100%">
</picture>

*{proof.caption}*                               (optional)

-- OR (proof.kind == "terminal") --

```text
$ {proof.command}

{proof.output}
```

## Why {project}

{positioning.problem} {positioning.value}

**Trade-offs**

- {positioning.trade_offs[]}

**Alternatives**

- **{name}** - {choose_if}

## Quick start

**Requires:** {start.prereq}                    (optional)

### Install                                     (omitted when install.na is set)

{start.install.note}

```bash
{start.install.command}
```

### First run

{start.first_use.note}

```bash
{start.first_use.command}
```

```text
{start.first_use.expected}
```

<details>                                       (omitted when removal.na is set)
<summary>Uninstall</summary>

{start.removal.note}

```bash
{start.removal.command}
```

</details>

## Reference                                    (optional; 1-2 GFM tables + <details> blocks)

### {table.title}

| Col | Col |
|---|---|
| ... | ... |

<details>
<summary>{more.summary}</summary>

{more.markdown}

</details>

## Troubleshooting                              (optional; 1-5 items)

- **{symptom}:** {fix}

## Status & docs                                (optional)

{status}

- [{label}]({path})

<sub>{footer}</sub>                             (optional)
````

## Section Rules

| Dimension | Section | Rule |
|---|---|---|
| 1. Opening pitch | `hero.svg` + badges + `pitch` | Always. Only SVG in the README. No adjectives, no tech-stack lead. |
| 2. Visual proof | `proof` | Directly under `pitch`, above first `##`. Real screenshot or real command output. |
| 3. Motivation | `## Why {project}` | Always. Problem + value, 1-3 trade-offs, 1-3 named alternatives. |
| 4. Quick start | `## Quick start` | Always. Verbatim commands, no `$` in copyable fences. Unrun commands get `> [!WARNING]`. |
| 5. Reference | `## Reference` | Optional. Compact tables for flags/config/env vars. Secondary setup goes in `<details>`. |
| 6. Edge cases | `## Troubleshooting` | Optional. Real setup traps grounded in code/runtime errors. |
| 7. Health | `## Status & docs` | Optional. Stability/scope note plus verified links to `docs/`, `CHANGELOG.md`, `LICENSE`. |
