---
name: readme
description: Write or rewrite a project README.md as an explainer (how it works, key terms, parts What/How/Why, reference, principles, getting started) in copyable markdown, with animated GitHub-safe SVG banners and diagrams.
disable-model-invocation: true
---

# README

Render a project `README.md` from a temporary JSON brief: words as markdown, pictures as linted SVG. Verify the output deterministically.

Set `S` to this skill's absolute `scripts` directory (Python 3.9+; run from project root or pass `--root DIR`):
- `python3 "$S/readmeflow.py" init`: creates a fresh temp `brief.json` skeleton and prints its path and `body.md`'s path.
- `python3 "$S/readmeflow.py" render`: validates `brief.json`, renders the hero, flow, and `visuals[]` SVGs under `assets`, and writes `body.md` (never hand-edit generated SVGs or `body.md`).
- `python3 "$S/readmeflow.py" verify`: checks `brief.json`, render freshness, `svglint` on every SVG the README uses, and `README.md` (ASCII, placeholders, links/images, verbatim `body.md` and commands, heading order). Deletes the temp dir on pass.

Prose rules live in `references/explainer.md` (canonical). Schema, caps, layout, and voice details live in `references/design.md`, `references/template.md`, `references/style.md`, and `references/examples.md`. Diagrams: `references/visuals.md` (recipes, freeform `kind: "file"` via `svgkit`, `references/examples/`). Record any commands you cannot safely run in `brief.json`'s `unverified` list before the final render.
