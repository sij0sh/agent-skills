# Examples: weak -> better

Drawn from the `readme` skill itself. Illustrative; verify every name and number against the real project.

## Lead

Weak: `"readme is a powerful, seamless documentation solution for modern AI workflows."`

Weak (table of contents): `"readme writes a README that explains key terms, how it works, each part, plus Install and Uninstall."`

Better:
```json
"lead": [
  "**readme** is an agent skill that writes a project's `README.md`. Each section renders as an SVG card that keeps its design on GitHub.",
  "The agent never decides when it is finished. A script hands out one step at a time and refuses to advance until that step's check passes."
]
```
Says what it does, how, and one guarantee. No adjectives, no section list.

## Key term

Weak: `{"q": "What is a \"step check\"?", "a": "The check component."}`

Better:
```json
{"q": "Step check", "a": "Code that runs on `done`. It advances the workflow or prints what is still missing."}
```
Noun label; answer = definition + why it matters, 1-2 sentences.

## Step

Weak: `{"name": "Validation", "body": "Data is validated efficiently."}`

Better:
```json
{"name": "outline", "body": "Fill `explainer` in the temp brief. Checked against field caps, ASCII, and that each part's file exists."}
```
Short verb name; body names the mechanism and the artifact.

## Part (What / How / Why)

Weak:
```json
{"name": "Flow", "file": "scripts/", "what": "Helper script.", "how": ["Various checks."], "why": "Code quality."}
```

Better:
```json
{
  "name": "Workflow state machine",
  "file": "scripts/readmeflow.py",
  "tools": ["start", "status", "done", "--root"],
  "what": "Drives a run step by step. On `done` it runs the step's check before moving on.",
  "how": [
    "Fixed order: inspect, outline, render, draft, verify.",
    "`start` writes a brief skeleton in an OS temp dir.",
    "Each check names every missing field at once.",
    "Non-ASCII characters in the brief are listed and refused."
  ],
  "why": "An agent left alone declares victory early. Hard checks turn \"done\" into something testable."
}
```
What = job. How = thresholds/order/guards from code, front-loaded. Why = failure prevented.

## Principle

Weak: `{"tag": "quality", "name": "Reliable", "body": "The system is reliable."}`

Better:
```json
{"tag": "verbatim", "name": "Never invent a command", "body": "Commands come from the repo and are rendered word for word. Commands that could not be run get an `untested` pill."}
```
Tag = real invariant id or short label; body = the rule, then what happens on failure.

## Key idea callout

Weak: `"**Note:** this is very important."`

Better: `"**The key idea:** the agent fills one temporary JSON brief and a script gates every step."`

One punchy sentence the whole design hangs on.

## Getting started (brief fields)

Weak:
```json
"first_use": {"command": "run it", "expected": "it works", "note": "Run the skill and enjoy!"}
```

Better:
```json
"first_use": {
  "command": "python3 ~/.agents/skills/readme/scripts/readmeflow.py start",
  "expected": "STEP: INSPECT\nRead the project before writing. Cover what exists:",
  "lang": "bash",
  "note": "In the agent, ask for `/readme`; it runs the workflow itself. To see step 1 directly:"
}
```
Real command, real output, a note on what the command does. `render` turns it into a card plus copyable fences.
