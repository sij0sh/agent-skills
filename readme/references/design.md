# Design

SVG cards rendered by `scripts/svgcards.py` from `brief.explainer`. Mirrors the explainer HTML design language. Do not edit generated SVGs; change the brief and re-render.

## Why SVG

GitHub README HTML strips `<style>`, `class`, `id`, inline `style`, `<script>`. A linked `.svg` keeps its own `<style>`, `@keyframes`, and media queries. So: cards as SVG, headings + commands as markdown. Each SVG carries `<title>` and `<desc>` with the section's text for screen readers.

## Tokens

| Token | Light | Dark | Use |
|---|---|---|---|
| bg / surface / inset | `#f6f7f9` / `#ffffff` / `#f0f2f6` | `#0d1117` / `#161b22` / `#1f2630` | canvas, cards, recessed boxes |
| ink / muted | `#111827` / `#4b5563` | `#e6edf3` / `#9ba5b1` | headings, body |
| accent (+soft, border) | `#1d4ed8` | `#6ea8fe` | top bar, step labels, WHW labels, callouts, code |
| teal | `#0f766e` | `#2dd4bf` | kickers, source-file pills, closing callout |
| amber | `#b45309` | `#f0b45a` | principle tag pills |
| radii | 12 / 8 / 6 | | card / inset / table head |

Dark palette switches on `prefers-color-scheme: dark` (follows the viewer's OS/browser setting). Flow animation stops under `prefers-reduced-motion`.

## Components

| Section | Component | Fields | Caps (chars / items) |
|---|---|---|---|
| hero | card, accent top bar, tag pill, title, lead | `tag`, `title`, `lead[]` | 40, 90, 600 x 1-3 |
| terms | 2-col inset grid | `terms[{q,a}]` | 70, 280; 2-8 |
| how | kicker + intro, animated flow chips, step cards (2 or 3 col), accent callout | `how.intro`, `how.steps[{name,body}]`, `how.key_idea` | 360; 16, 360; 2-6; 320 |
| part-N | numbered card, teal file pill, tool pills, What/How/Why boxes | `parts.items[{name,file,tools[],what,how[],why}]` | 48, 48, 40 x 0-8, 420, 220 x 1-6, 420; 1-12 |
| output | intro + table card + note | `output{heading,intro,columns,rows,note}` | 60, 360, 2-5 cols, 1-14 rows, 240/cell, 320 |
| reference-N | table card per table | `reference{intro,tables[{title,columns,rows,note}]}` | 1-4 tables |
| principles | 2-col cards, amber tag pill, teal callout | `principles{intro,items[{tag,name,body}],closing}` | 30, 48, 340; 2-12; 320 |

- Width fixed: viewBox 880, `width="100%"`. Height grows with text.
- Kickers auto-numbered: Part 1 - The process, Part 2 - The parts, ...
- Step names: short lowercase verbs (`extract`, `record`); they label flow chips.
- Inline: `` `code` `` -> mono accent, `**bold**` -> bold. Nothing else.
- Odd item counts leave an empty grid cell; fine.

## Constraints

- No JS, no external fonts or images, no `foreignObject`.
- No CSS custom properties (`var(--x)`): Qt SVG (KDE Dolphin, Gwenview), many thumbnailers and SVG-Tiny renderers drop them and paint black. Colors are literal hex; dark = color rules repeated inside `@media`, which those renderers ignore (show light).
- `<clipPath>` (and any non-rendered element) goes inside `<defs>`: Qt SVG otherwise paints its shape black.
- `<title>` + `<desc>` carry the full text for screen readers.
- Text overflow: shorten the field. Widths are estimated, not measured; check 1-2 cards in a browser.
