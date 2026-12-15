---
name: readme
description: Write or update a concise, scannable GitHub README.md with one linted hero SVG, clear visual or tabular proof, and verified install commands.
disable-model-invocation: true
---

# README

Write a concise, scannable `README.md` directly in Markdown, with one generated `hero.svg` banner and clear proof. Set `S` to this skill's `scripts` directory (Python 3.9+, stdlib only; pass `--root DIR` when running outside the target repo):

- `python3 "$S/readmeflow.py" hero --project NAME --tagline TEXT [--tag LABEL]`: writes and lints `docs/assets/readme/hero.svg` (and cleans up legacy v0.1 SVGs).
- `python3 "$S/readmeflow.py" verify`: checks ASCII-only, placeholders, local links, `<picture>` image wrapping, raster size/width, `svglint` on SVGs, `## Why` before `## Quick start`, `$`-free quick-start fences, and prose word budget (`<= 450` target, `> 650` fail).

## Rules

1. **Ground every claim in current code.** Inspect entry points, manifests, default constants, and any existing `README.md` before writing. On updates, preserve strong positioning unless behavior or user feedback changed it. Never copy stale defaults or flags from older docs without checking source.
2. **Lead `## Why` with the real thesis.** State why the approach works in 2-4 crisp bullets or short prose (foundational dependencies, core mechanism, measurable payoff). Include **Trade-offs** or **Alternatives** only when non-obvious and useful; omit them when they go without saying.
3. **Make proof scannable to a stranger.** Put the highest-signal visual proof under the opening pitch, and put evaluation results in a compact table under `## Why`. Show only metrics that prove the core claim; drop noisy telemetry unless cost or size is the point. Use plain English labels and map any internal IDs (e.g. benchmark arm codes) explicitly. Prefer a clean side-by-side comparison screenshot over a cryptic terminal dump when contrasting structure, diffs, or outputs.
4. **Verify install and dependencies.** Check repo visibility, runtime dependencies (state whether they install automatically), and the simplest working install path (package manager, `gh repo clone`, etc.). Test install/load in an isolated temp dir when safe; reserve `> [!WARNING]` alerts for commands you genuinely cannot verify.
5. **Follow layout and style constraints.** Read `references/guide.md` for section order, visual capture patterns, and formatting rules. Finish only when `python3 "$S/readmeflow.py" verify` prints `PASS`.
