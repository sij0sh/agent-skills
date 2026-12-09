# 101 examples: weak -> better

Drawn from the `readme` skill itself. Illustrative; verify every name and number against the real project.

## Lead

Weak: `"readme is a powerful, seamless documentation solution for modern AI workflows."`

Better:
```json
"lead": [
  "**readme** is an agent skill that writes a project's `README.md` as a 101 explainer: key terms, how the project works, what each part does and why, plus Install, Getting started and Uninstall. Sections render as SVG cards that keep their design on GitHub.",
  "The agent never decides when it is finished. A script hands out one step at a time and refuses to advance until that step's check passes."
]
```
Says what it does, how, and one guarantee. No adjectives.

## Key term

Weak: `{"q": "Step check", "a": "The check component."}`

Better:
```json
{"q": "What is a \"step check\"?", "a": "Code that runs on `done` and either advances the workflow or prints what is still missing. The agent cannot skip it."}
```
Question form; answer = definition + why it matters.

## Step

Weak: `{"name": "Validation", "body": "Data is validated efficiently."}`

Better:
```json
{"name": "outline", "body": "Fill `explainer` in the temp brief: lead, terms, steps, parts with What/How/Why, optional output, reference and principles. Checked against field caps, ASCII, and that each part's file exists."}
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
  "what": "Drives a run step by step. It prints the current step's instructions, and on `done` runs that step's check before moving on. When `verify` passes it deletes the temp run directory and prints what to report.",
  "how": [
    "Steps run in fixed order: inspect, outline, render, draft, verify.",
    "`start` writes a brief skeleton in an OS temp dir and replaces any unfinished run.",
    "Each check names every missing field at once, e.g. `install` needs exactly one of `command` or `na`.",
    "The brief must be ASCII; non-ASCII characters are listed and refused."
  ],
  "why": "An agent left alone declares victory early: it skips reading the project, invents commands, or forgets a section. A script with hard checks turns \"done\" into something that can be tested."
}
```
What = job. How = thresholds/order/guards from code. Why = failure prevented.

## Principle

Weak: `{"tag": "quality", "name": "Reliable", "body": "The system is reliable."}`

Better:
```json
{"tag": "verbatim", "name": "Never invent a command", "body": "Install, first use and removal commands come from the repo and must appear in the README word for word. Commands that could not be run are marked untested."}
```
Tag = real invariant id or short label; body = the rule + what happens on failure.

## Key idea callout

Weak: `"**Note:** this is very important."`

Better: `"**The key idea:** the agent fills one temporary JSON brief and a script gates every step; when `verify` passes, the temp files disappear and only the README and SVGs remain."`

One insight the whole design hangs on.

## Getting started

Weak:
````markdown
## Getting started
Run the skill and enjoy!
````

Better:
````markdown
## Getting started

```bash
python3 ~/.agents/skills/readme/scripts/readmeflow.py start
```

```text
STEP: INSPECT
Read the project before writing. Cover what exists:
```

`start` wrote the temporary brief skeleton and printed step 1. Each `done` checks a step and prints the next, until `DONE`.
````
Real command, real output, one sentence linking back to the terms above.
