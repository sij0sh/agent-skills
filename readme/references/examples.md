# Examples: weak -> better

Drawn from the `readme` skill itself. Illustrative; verify every name and number against the real project.

## Lead

Weak: `"readme is a powerful, seamless documentation solution for modern AI workflows."`

Weak (table of contents): `"readme writes a README that explains key terms, how it works, each part, plus Install and Uninstall."`

Better:
```json
"lead": [
  "**readme** is an agent skill that writes a project's `README.md`. Words stay copyable markdown; diagrams and banners are animated SVG.",
  "The model decides how to inspect and draft the content. Deterministic scripts render the SVGs and refuse to pass until the brief and README check out."
]
```
Says what it does, how, and one guarantee. No adjectives, no section list.

## Key term

Weak: `{"q": "What is a \"step check\"?", "a": "The check component."}`

Better:
```json
{"q": "Verification check", "a": "Code that runs on `verify`. It lints the brief, SVGs, and README and deletes the temp dir on pass."}
```
Noun label; answer = definition + why it matters, 1-2 sentences.

## Step

Weak: `{"name": "Validation", "body": "Data is validated efficiently."}`

Better:
```json
{"name": "render", "body": "Run `readmeflow.py render` against the temp brief. Writes the SVG visuals and `body.md` after validating caps and ASCII."}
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
  "name": "Brief initializer and verifier",
  "file": "scripts/readmeflow.py",
  "tools": ["init", "render", "verify", "--root"],
  "what": "Initializes the temp brief, renders the body and visuals, and verifies the finished README.",
  "how": [
    "`init` writes a fresh `brief.json` skeleton in an OS temp dir.",
    "`verify` checks brief fields, part paths, render freshness, `svglint` on every README SVG, and README lint.",
    "Non-ASCII characters and broken local links are listed and refused.",
    "Deletes the temp run directory once `verify` passes."
  ],
  "why": "Deterministic checks catch stale SVGs, broken links, and unverified claims without putting the model on workflow rails."
}
```
What = job. How = thresholds/order/guards from code, front-loaded. Why = failure prevented.

## Principle

Weak: `{"tag": "quality", "name": "Reliable", "body": "The system is reliable."}`

Better:
```json
{"tag": "verbatim", "name": "Never invent a command", "body": "Commands come from the repo and are rendered word for word. Commands that could not be run get an untested warning."}
```
Tag = real invariant id or short label; body = the rule, then what happens on failure.

## Key idea callout

Weak: `"**Note:** this is very important."`

Better: `"**The key idea:** let the model draft one JSON brief and let deterministic scripts render and verify the README."`

One punchy sentence the whole design hangs on.

## Getting started (brief fields)

Weak:
```json
"first_use": {"command": "run it", "expected": "it works", "note": "Run the skill and enjoy!"}
```

Better:
```json
"first_use": {
  "command": "python3 ~/.agents/skills/readme/scripts/readmeflow.py init",
  "expected": "brief: /tmp/readme-skill-.../brief.json\nbody: /tmp/readme-skill-.../body.md",
  "lang": "bash",
  "note": "In the agent, ask for `/readme`. To initialize a temp brief directly:"
}
```
Real command, real output, a note on what the command does. `render` turns it into a numbered `###` step plus copyable fences.

## Visual

Weak (prose in a picture; repeats the steps list):
```json
{"name": "overview", "after": "how", "kind": "flow", "alt": "diagram",
 "spec": {"steps": ["The agent reads", "It writes the brief", "Then it renders"]}}
```

Better (shows a shape the text cannot: fan-out then fan-in):
```json
{"name": "architecture", "after": "parts", "kind": "graph", "alt": "Brief feeds render and custom SVGs; verify checks both",
 "spec": {"columns": [[{"id": "brief", "label": "brief.json", "note": "agent writes"}],
                      [{"id": "render", "label": "render", "note": "recipes"}, {"id": "custom", "label": "custom SVG", "note": "svgkit"}],
                      [{"id": "verify", "label": "verify", "note": "svglint"}]],
          "edges": [["brief", "render"], ["brief", "custom"], ["render", "verify"], ["custom", "verify"]]}}
```
Noun labels, alt says what it shows, adds structure the markdown cannot.

