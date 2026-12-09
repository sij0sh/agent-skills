---
name: readme
description: Write or rewrite a project README.md as an explainer (how it works, key terms, parts What/How/Why, reference, principles, getting started) rendered as GitHub-safe SVG cards.
disable-model-invocation: true
---

# README

From the project root, drive the run with `scripts/readmeflow.py` in this skill's directory:

1. `python3 <skill-dir>/scripts/readmeflow.py start`. It replaces any unfinished run.
2. Do the printed step, then run the printed `done` command.
3. Repeat until the script prints `DONE`. Then report as it says.
   Steps: inspect -> outline -> render (`scripts/svgcards.py render`) -> draft -> verify.
4. Lost the current step (e.g. after compaction): `status`.
