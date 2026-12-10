# Design

Hybrid README: markdown for words, SVG for pictures. `readmeflow.py render` writes both from the brief. Do not edit generated SVGs or `body.md`. Change the brief and re-render.

## The rule

If a reader might copy it, search it (Ctrl+F), or follow a link in it, it is markdown. Lead, steps, terms, parts, tables, principles, commands.

SVG is only for:
- **Chrome:** `hero.svg` (tag, title, tagline) and the optional `divider.svg` between sections.
- **Pictures:** `flow.svg` (How it works chips), `visuals[]` recipes, and agent-authored `kind: "file"` SVGs. See `visuals.md`.

Why SVG at all: GitHub strips `<style>`, `class`, `id`, and inline `style` from README HTML. A linked `.svg` keeps its own `<style>`, `@keyframes`, and media queries.

## Images are unlinked `<picture>`

`render` emits `<picture><img src alt width="100%"></picture>`. Checked against GitHub's `/markdown` API (2026-12):

| Markup | GitHub output |
|---|---|
| `<img>` | wrapped in `<a href="raw svg">`: click opens the file |
| `<a><img></a>` (0.1.4-0.1.8) | same: href-less `<a>` gets the raw-file href |
| `<a href="#x"><img></a>` | kept; still a link (pointer cursor) |
| `<picture><img></picture>` | no link: no pointer, no click-through |

A hand-written image in the README must use the same `<picture>` form.

## Tokens

| Token | Light | Dark | Use |
|---|---|---|---|
| surface / inset / border | `#ffffff` / `#f0f2f6` / `#e5e7eb` | `#161b22` / `#1f2630` / `#30363d` | cards, tracks, wires |
| ink / muted | `#111827` / `#4b5563` | `#e6edf3` / `#9ba5b1` | labels, notes |
| accent | `#1d4ed8` | `#6ea8fe` | hero bar, pulses, primary nodes |
| teal | `#0f766e` | `#2dd4bf` | second series, "after" panel |
| amber | `#b45309` | `#f0b45a` | warnings, "before" panel |
| neutral | `#4b5563` | `#9ba5b1` | plain nodes |

Classes in `svgkit.RULES`: `n-<tone>` (soft node), `f-`/`bar-<tone>` (solid fill), `pt-<tone>` (text), `s-<tone>` (pulse stroke), `card`, `track`, `wire`, `head`, `sig`, `grow`, `pulse`, `t m b mono mid end`.

The root is transparent. Cards sit on GitHub's page (light `#ffffff`, dark `#0d1117`).

## Constraints (enforced by `svglint.py`)

- Valid XML, ASCII only, at most 40 KB.
- Root has `viewBox="0 0 W H"`, `width="100%"`, `role="img"`, and `<title>` + `<desc>` as direct children.
- No `var(--x)`: Qt SVG (Dolphin, Gwenview) paints it black. Use literal hex. Dark = color declarations only, repeated in `@media (prefers-color-scheme: dark)`. Qt ignores that block and shows light.
- `<clipPath>` only inside `<defs>`: Qt paints it black elsewhere.
- No `<script>`, `<foreignObject>`, `<image>`, `on*` attributes, external `href`/`src`/`url()`/`@import`.
- Any animation needs `@media (prefers-reduced-motion: reduce)`.
- At most 80 words of `<text>`. Prose belongs in markdown.
- Warning only: estimated text overflow past the viewBox. Shorten the label.
- Static renderers (Qt, thumbnails, camo snapshots) show the CSS rest state. It must be the final picture: no `fill-mode: both` from an empty state, no delays that start hidden.
