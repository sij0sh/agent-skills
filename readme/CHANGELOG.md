# Changelog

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
