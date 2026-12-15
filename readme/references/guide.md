# README Guide

## Layout

1. **Hero & pitch:** `<picture><img src="docs/assets/readme/hero.svg" alt="<project>" width="100%"></picture>`, optional badges (0-4), then 1-2 concrete sentences on what it does and why it matters.
2. **Visual proof (directly under pitch):** One high-signal image or clean comparison proving the core claim, with an optional 1-sentence italic caption.
3. **`## Why <project>`:** 2-4 crisp bullets (or short prose) explaining the architectural/user thesis, foundational dependencies, and concrete payoff, plus an optional scannable benchmark table. Add **Trade-offs** or **Alternatives** only when genuinely non-obvious.
4. **`## Quick start`:** `**Requires:** ...` (optional), `### Install`, `### First run` (command + expected output), and collapsible `<details><summary>Uninstall</summary>` when relevant.
5. **Optional trailing sections:** `## Reference` (1-2 compact GFM tables + `<details>` for secondary details), `## Troubleshooting` (real setup traps), `## Status & docs` (stability note + verified links to `docs/`).

## Proof Patterns

Pick the format that makes the core claim obvious in 5 seconds:

- **UI / web / desktop / TUI screenshot:** Capture a realistic "wow" state (never an empty or login screen), crop OS/browser chrome, target ~`1200x720`, keep PNG/WebP <= 500 KB (GIF <= 2 MB) and width >= 400px.
- **Structural or before/after comparison (CLIs, extensions, libraries):** When contrasting structured output against a baseline (e.g. schema vs prose, diff vs raw), render real repo/benchmark excerpts as a clean HTML side-by-side card via headless Chrome (`google-chrome --headless=new --window-size=1240,760 --screenshot=...`) and trim dead space. Capture both light (`proof.png`) and dark (`proof-dark.png`) matching `hero.svg`'s palette (`#ffffff`/`#e5e7eb`/`#1d4ed8` light; `#161b22`/`#30363d`/`#6ea8fe` dark) and embed with `<picture>`:
  ```html
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/assets/readme/proof-dark.png">
    <img src="docs/assets/readme/proof.png" alt="Specific description of what the image shows" width="100%">
  </picture>
  ```
- **Benchmarks:** Use a compact GFM table with plain-English names, only the claim-bearing metrics, and a column stating what each probe tests. Explicitly map any internal report labels (e.g. arm codes) in a short italic note.
- **Terminal output:** Use a `text` code fence only when 6-15 lines of self-contained output prove the value without needing footnotes to decode internal harness scripts.

## Style & Guardrails

- **ASCII only:** Straight quotes, plain hyphens (`-`), `->` instead of Unicode arrows, no em/en dashes, no emojis.
- **Short README:** Target 250-450 visible prose words (code fences, tables, HTML, headings, and `<details>` are excluded). Link `docs/` instead of writing module tours.
- **Concrete voice:** Name mechanisms, defaults, and measured outcomes; target <= 20 words per sentence. Cut promotional adjectives ("powerful", "seamless", "robust") and AI contrast slogans ("Not X. Not Y. Just Z.").
- **Copyable fences:** Quick-start shell blocks carry a language tag and never prefix lines with `$ `.
- **Unlinked images:** Wrap every non-badge image in `<picture>` so GitHub does not turn it into a raw-file link.
- **Minimal alerts:** Use `> [!WARNING]` only for commands that could not be safely verified. Never stack alerts.
