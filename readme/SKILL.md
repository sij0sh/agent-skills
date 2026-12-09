---
name: readme
description: Write or rewrite a project README.md as an explainer (how it works, key terms, parts What/How/Why, reference, principles, getting started) rendered as GitHub-safe SVG cards. Invoke explicitly when a README is wanted; skip for small doc edits.
disable-model-invocation: true
---

# README

Write one README through a script-gated pipeline: the agent supplies content, the script refuses to advance until each step's check passes.

Set `S` to this skill's absolute `scripts` directory. Run from the project root, or add `--root DIR`. Use Python 3.9+ (`python` or `py -3` on Windows).

## When to use (and when to skip)

- Use for a new or rewritten `README.md` with runnable install and first-use commands.
- Skip for a typo or one-section fix; edit the file directly.

## Workflow

1. `python3 "$S/readmeflow.py" start`. It replaces any unfinished run.
2. Do the printed step, then run the printed `done` command.
3. Repeat until the script prints `DONE`. Then report as it says.
   Steps: inspect -> outline -> render (`python3 "$S/svgcards.py" render`) -> draft -> verify.
4. Lost the current step (e.g. after compaction): `python3 "$S/readmeflow.py" status`.

## Rules

- **Script owns the state.** Never edit the run's `workflow.json`, generated SVGs, or `body.md` by hand; change the brief and re-render.
- **Never invent a command.** Commands come from the repo; any not run goes in `unverified`.
- **Sandbox safety.** Run install and first use only when safe: no system-wide install, network side effects, or secrets.
