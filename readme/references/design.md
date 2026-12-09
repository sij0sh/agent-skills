# Design

SVG cards rendered by `scripts/svgcards.py` from the brief. Do not edit generated SVGs; change the brief and re-render.

## Why SVG

GitHub README HTML strips `<style>`, `class`, `id`, inline `style`, `<script>`. A linked `.svg` keeps its own `<style>`, `@keyframes`, and media queries. So: cards as SVG; headings, section intros, and commands as markdown. Each SVG carries `<title>` and `<desc>` with the section's text for screen readers.

## Tokens

| Token | Light | Dark | Use |
|---|---|---|---|
| surface / inset / border | `#ffffff` / `#f0f2f6` / `#e5e7eb` | `#161b22` / `#1f2630` / `#30363d` | cards, recessed boxes, strokes |
| ink / muted | `#111827` / `#4b5563` | `#e6edf3` / `#9ba5b1` | headings, body |
| accent (+soft, border) | `#1d4ed8` | `#6ea8fe` | top bar, step labels, WHW labels, callouts, code |
| teal | `#0f766e` | `#2dd4bf` | source-file pills, closing callout, first-run bar |
| amber | `#b45309` | `#f0b45a` | principle tag pills, `untested` pill |
| radii | 12 / 10 / 8 / 6 | | card / callout / inset / table head |

No canvas: the SVG root is transparent and cards sit directly on GitHub's page (light `#ffffff`, dark `#0d1117`). Dark palette switches on `prefers-color-scheme: dark`. Flow animation stops under `prefers-reduced-motion`.

## Components

| Section | Component | Fields | Caps (chars / items) |
|---|---|---|---|
| hero | card, accent top bar, optional tag pill, title, lead | `tag`, `title`, `lead[]` | 40, 90, 240 x 1-2 |
| how | animated flow chips, step cards (2 or 3 col), accent callout | `how.intro` (markdown), `how.steps[{name,body}]`, `how.key_idea` | 180; 16, 200; 2-6; 200 |
| terms | 2-col card grid | `terms[{q,a}]` | 40, 180; 2-8 |
| part-N | numbered card, teal badge/file pill, tool pills; What + Why side by side, How full width | `parts.items[{name,file,badge?,tools[],what,how[],why}]` | 48, 48, 48, 40 x 0-8, 220, 140 x 1-4, 220; 1-12 |
| output | table card + note | `output{heading,intro,columns,rows,note}` | 60, 180, 2-5 cols, 1-14 rows, 240/cell, 320 |
| reference-N | table card per table | `reference{intro,tables[{title,columns,rows,note}]}` | 1-4 tables |
| principles | 2-col cards, amber tag pill, teal callout | `principles{intro,items[{tag,name,body}],closing}` | 30, 48, 200; 2-12; 200 |
| start-* | compact action card: number badge, title, prereq/untested pills, note | brief `install`, `first_use`, `removal` `{note, prereq, lang}` | note 200, prereq 40 |

- Width fixed: viewBox 880, `width="100%"`. Height grows with text.
- Section `intro` renders as markdown under the heading, not in the SVG.
- Step names: short lowercase verbs (`extract`, `record`); they label flow chips.
- Inline: `` `code` `` -> mono accent, `**bold**` -> bold. Nothing else.
- Odd item counts leave an empty grid cell; fine.

## Constraints

- No JS, no external fonts or images, no `foreignObject`.
- No CSS custom properties (`var(--x)`): Qt SVG (KDE Dolphin, Gwenview), many thumbnailers and SVG-Tiny renderers drop them and paint black. Colors are literal hex; dark = color rules repeated inside `@media`, which those renderers ignore (show light).
- `<clipPath>` (and any non-rendered element) goes inside `<defs>`: Qt SVG otherwise paints its shape black. Clip `rx` matches the card it clips.
- Only opaque cards: no text directly on the transparent root.
- `<title>` + `<desc>` carry the full text for screen readers.
- Text overflow: shorten the field. Widths are estimated, not measured; check 1-2 cards in a browser.
