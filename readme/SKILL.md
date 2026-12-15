---
name: readme
description: Write or update a short, high-signal GitHub README.md centered on user problem, concrete value, trade-offs, obvious alternatives, a hero SVG banner, and real visual proof.
disable-model-invocation: true
---

# README

Render a concise `README.md` from a temporary JSON brief: markdown for words, one linted `hero.svg` banner for the opening pitch, and real visual or terminal proof. Stateless: all temp run files delete on `verify`.

Set `S` to this skill's absolute `scripts` directory (Python 3.9+; run from project root or pass `--root DIR`):

- `python3 "$S/readmeflow.py" init`: extracts any existing pitch and `## Why` section from `README.md` into `prior`, writes a fresh temp `brief.json` skeleton, and prints its path and `body.md`'s path.
- `python3 "$S/readmeflow.py" render`: validates `brief.json`, renders `hero.svg` under `assets`, and writes `body.md` (never hand-edit generated files).
- `python3 "$S/readmeflow.py" verify`: checks positioning evidence, proof artifact, prose word budget, `svglint` on `hero.svg` (and any local SVG), links, verbatim `body.md`, and commands. Deletes the temp dir on pass.

## Workflow Rules

1. **Invest heavily in positioning.** Read `references/positioning.md` before drafting `pitch` and `positioning`. Ground problem, concrete value, deliberate trade-offs, and named alternatives in real repo files (`positioning.evidence`).
2. **Weigh `prior` before rewording.** If `init` extracted `prior` from an existing `README.md`, treat it as slow-changing repo identity. Preserve it unless repo scope, behavior, or trade-offs genuinely changed, and record why in `positioning.prior_decision`.
3. **Show real proof above the fold.** Follow `references/proof.md`. For UI, web, desktop, game, or TUI repos, use computer use or browser automation to capture a cropped screenshot of the "wow" moment. For CLIs or libraries, run a real command and capture verbatim output.
4. **Stay short and deterministic.** Follow `references/template.md` and `references/style.md`. Keep prose under the word budget, tuck secondary snippets into `<details>`, link deep docs instead of writing module tours, and put any command you could not safely run in `brief.json`'s `unverified` list before the final render.
