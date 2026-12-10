---
name: readme
description: Write or rewrite a project README.md as an explainer (how it works, key terms, parts What/How/Why, reference, principles, getting started) rendered as GitHub-safe SVG cards.
disable-model-invocation: true
---

# README

Render a project `README.md` as GitHub-safe SVG cards from a temporary JSON brief and verify the output deterministically.

Set `S` to this skill's absolute `scripts` directory (Python 3.9+; run from project root or pass `--root DIR`):
- `python3 "$S/readmeflow.py" init`: creates a fresh temp `brief.json` skeleton and prints its path and `body.md`'s path.
- `python3 "$S/svgcards.py" render`: validates `brief.json`, renders SVGs under `assets`, and writes `body.md` (never hand-edit generated SVGs or `body.md`).
- `python3 "$S/readmeflow.py" verify`: checks `brief.json`, rendered SVGs, and `README.md` (ASCII, placeholders, links/images, verbatim `body.md` and commands, heading order) and deletes the temp dir on pass.

Schema, caps, layout, and voice rules live in `references/design.md`, `references/template.md`, `references/style.md`, and `references/examples.md`. Record any commands you cannot safely run in `brief.json`'s `unverified` list before the final render.
