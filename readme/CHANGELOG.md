# Changelog

## 0.3.2 - 2026-12-17

- Reject unmatched `</details>` and unclosed `<details>` blocks in README linting.
- Accept `--root` after the `hero` and `verify` subcommands.

## 0.3.1 - 2026-12-16

- Simplify the README quick start around the shared package install.
- Use simple terms labels in skill guidance.

## 0.3.0 - 2026-12-15

- Drop the `brief.json` -> `mdbody.py` -> verbatim `body.md` JSON-to-Markdown compiler (`mdbody.py`, `schema.py`, `test_mdbody.py`) so agents write flexible, high-signal Markdown directly while deterministic scripts own `hero.svg` rendering and objective README linting.
- Replace `init`/`render`/`verify` with stateless `hero` and `verify` subcommands in `readmeflow.py`, adding `<picture>` image-wrap checks and `$`-free Quick start fence checks alongside ASCII, placeholders, local links, raster header/size/width, `svglint`, heading order, and prose word budget.
- Make Trade-offs and Alternatives optional (omit when obvious), add guidance for multi-pillar `## Why` sections, scannable simple terms benchmark tables (claim-bearing metrics only), headless-Chrome side-by-side comparison screenshots, and live install verification.
- Consolidate the four reference docs into one concise `references/guide.md` and simplify `SKILL.md` per `semantic-instructions`.

## 0.2.0 - 2026-12-15

- Stateless `init`/`render`/`verify` flow: `init` extracts prior pitch and `## Why` into temp `brief.json`, `verify` enforces positioning evidence, proof artifact, word budget, and deletes the temp dir on pass.
- Replace v0.1 SVG diagram engine with one Qt-safe `hero.svg` (`hero_svg.py`); delete `svgkit.py`, `svgrecipes.py`, `svgtext.py`, `svgvalidate.py`, and legacy diagram references/examples.
- Add 7-dimension README layout (`schema.py`, `mdbody.py`): hero pitch, image or terminal proof, Why with trade-offs/alternatives, Quick start, optional Reference/Troubleshooting/Status & docs.
- Add raster proof validation (PNG/GIF/WebP/JPEG headers, width, size) and `<picture>` dark/light support; rewrite references (`positioning.md`, `proof.md`, `template.md`, `style.md`) and tests.
- Re-render own README and remove legacy `v0.1.x` SVG assets.

## 0.1.10 - 2026-12-10

- Add `references/explainer.md` as canonical prose rules (behavior-changing modules for parts, optionals only when relevant, unrun commands in `unverified`). `SKILL.md` points to it; `template.md`/`style.md`/`examples.md` kept as layout/voice details.

## 0.1.9 - 2026-12-10

- Hybrid README: prose, steps, terms, parts, tables, principles, and Getting started render as markdown (copyable, Ctrl+F). SVG only for the hero (tag, title, `tagline`), optional `divider.svg` (`chrome.dividers`), the How it works flow, and visuals.
- Images emitted as `<picture><img></picture>`: GitHub leaves them unlinked. The 0.1.4 `<a><img></a>` was still rewritten to link the raw SVG (verified via the GitHub `/markdown` API).
- `brief.visuals[]`: data-driven recipes `flow`, `graph`, `bars` (needs `source`), `loop`, `layers`, `compare`, placed by `after` slot; `kind: "file"` for agent-authored SVGs (never overwritten).
- New `svgkit.py` (palette, `svg_doc`, `node`/`edge`/`bar` primitives), `svgrecipes.py`, `svglint.py` (XML, ASCII, root attrs, no `var()`/scripts/external refs, clipPath in defs, reduced-motion, dark palette, 80-word cap, overflow warning). `verify` lints every SVG the README references.
- `render` moves into `readmeflow.py`; `svgcards.py` -> `mdbody.py`; `svgblocks.py` removed. Render deletes legacy card SVGs.
- Key idea / closing / untested -> GitHub alerts (`TIP`, `NOTE`, `WARNING`).
- Dark-mode overrides carry color declarations only (fixes mono font lost in dark); bars rest at final width for static renderers.
- New `references/visuals.md` and `references/examples/` (one lint-clean SVG per recipe + `custom_timeline.py` freeform `svgkit` example).
- Re-render own README with a compare and an architecture graph.

## 0.1.8 - 2026-12-10

- Replace the five-step `start`/`status`/`done` state machine with stateless `init` and `verify`; `verify` checks the brief, rendered SVGs, and README, then removes the temp dir.
- Trim `SKILL.md` to the purpose, three commands, and pointers to the reference docs.

## 0.1.7 - 2026-12-09

- `how` and `terms` are optional in the brief (`null` omits the section from validate, render, and lint); `the parts` and `getting started` stay required.
- `parts.items[].badge` overrides the teal pill text on part cards; `file` still names the source module.
- Re-render `remember` and `foundation` READMEs without `how`/`terms`, using part badges.

## 0.1.6 - 2026-12-09

- Align `SKILL.md` with sibling skills: purpose line, `$S` scripts path, When to use, Rules.

## 0.1.5 - 2026-12-09

- Split `svgcards.py` into `svgtext.py`, `svgblocks.py`, `svgvalidate.py` (400 LoC budget); per-skill tooling moved to monorepo root.

## 0.1.4 - 2026-12-09

- Images emitted as `<a><img ...></a>` so GitHub no longer opens the raw SVG on click; lint checks `<img src>` targets.
- Drop the outer `.canvas` frame (`PAD` 2, transparent root); terms become a flat 2-col card grid; part cards: What + Why side by side, How full width.
- Section intros move out of SVGs into markdown under the heading; `PART N - ...` kickers removed.
- `tag` optional; drop "101" framing from prompts, docs, fixture.
- Tighter field caps (lead 240 x 1-2, terms 40/180, intro 180, step 200, what/why 220, how 140 x 1-4, rule 200, callout 200); new style rules: ~20 words/sentence, no TOC lead, noun-first terms.
- `## Getting started` generated into `body.md`: compact `start-*.svg` action cards above copyable fences; replaces separate Install / Uninstall sections. Brief adds `lang`, `note`, `install.prereq`; keys in `unverified` get an `untested` pill; verify fails on stale render.
- `How it works` now precedes `Key terms`; lint enforces order.
- Fix callout clip radius mismatch; no trailing table rule after last row.
- Re-render own README and cards.

## 0.1.3 - 2026-12-09

- Fix cards rendering all black in Qt SVG (KDE Dolphin thumbnails, Gwenview): `svgcards.py` emits literal hex colors instead of CSS custom properties; dark mode repeats color rules inside `@media`.
- Fix black blocks over hero and callouts in Qt SVG: `<clipPath>` now inside `<defs>`.
- Re-render `docs/assets/readme/` cards. Add `test_no_css_custom_properties`; note the rule in `references/design.md`.

## 0.1.2 - 2026-12-09

- Add the project's own `README.md` and `docs/assets/readme/` cards, generated by the skill.
- Trim the `SKILL.md` description: drop the Install / Getting started / Uninstall clause.

## 0.1.1 - 2026-12-09

- README becomes a 101 explainer mirroring the explainer HTML design: hero, key terms, how it works, parts (What/How/Why), output, quick reference, principles. Adds only Install, Getting started, Uninstall.
- Add `scripts/svgcards.py`: renders `brief.explainer` to SVG cards (light + auto dark, animated flow with reduced-motion guard) and `.agents/readme/body.md` with a markdown twin per card behind an `md` toggle.
- Workflow now inspect, outline, render, draft, verify. Drop analyze, visual, make_visual; drop promise/problem/strengths/unique brief fields, promise lint, prose budget, `--visual`/`--skip`/`--long`.
- Verify lints body.md included verbatim; required headings Key terms, How it works, The parts, Getting started, Install/Uninstall unless `na`.
- Add `references/design.md`, `tests/test_svgcards.py`, `tests/fixtures/explainer.json`; rewrite `template.md`, `style.md`, `examples.md`; remove `visuals.md`, `visual-template.svg`.

## 0.1.0 - 2026-11-03

- Rename `readme-writer` to `readme`; README only.
- Convert to Workflow: `scripts/readmeflow.py` owns steps inspect, analyze, visual, make_visual, draft, verify; checks each step against `.agents/readme/brief.json`.
- Analyze step: fixed method for reader, problem, strengths, uniqueness, promise; evidence required.
- Verify step lints README: ASCII, placeholders, links, promise near top, sections, verbatim commands, 400-word prose budget.
- Add `references/visual-template.svg` and `references/style.md`; trim `template.md` and `visuals.md`.
- Add `tests/test_readmeflow.py`.
