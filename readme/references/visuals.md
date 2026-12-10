# Visuals

Pictures that explain what text cannot show at a glance: topology, flow, cycles, layering, before/after, real numbers. Optional. 0-3 per README. Every label in a picture must also appear in the markdown around it.

## Declaring one

`brief.visuals[]`, at most 8:

```json
{"name": "architecture", "after": "parts", "kind": "graph", "alt": "Brief feeds render and custom SVGs; verify checks both",
 "spec": {...}, "source": "only for bars"}
```

- `name`: lowercase slug, written to `<assets>/<name>.svg`. Not `hero`, `divider`, `flow`, or an old card name (`part-1`, `terms`, ...).
- `after`: the slot it renders in.
  - `hero`: after the lead.
  - `how`, `terms`, `parts`, `output`, `reference`, `principles`, `start`: under that section's intro.
  - `part-N`: under part N's source line.
- `alt`: what the picture shows, at most 120 chars.
- `kind`: a recipe below, or `file`.
- `chrome: {"dividers": true}` adds the animated `divider.svg` above every `##`.

## Recipes (`kind` + `spec`)

Real outputs live in `examples/`. Specs for each are in `../tests/fixtures/visuals.json`. `tone` is optional: `accent`, `teal`, `amber`, or `neutral`.

| kind | Use for | spec | caps |
|---|---|---|---|
| `flow` | linear pipeline | `{"steps": ["a", "b"]}` | 2-6 steps, 16 chars |
| `graph` | fan-out/fan-in topology, components and data paths | `{"columns": [[{"id","label","note?","tone?"}], ...], "edges": [["from","to"]]}` | 2-5 columns, 1-4 nodes each, label 24, note 28, edges 0-12 left to right |
| `bars` | real measured numbers | `{"unit": "%", "max?": 100, "items": [{"label","value","tone?"}]}` + visual-level `source` | 2-8 items, label 28. `source` = file or command the numbers came from |
| `loop` | cycles, retry/feedback loops, state machines | `{"items": [{"label","note?","tone?"}], "center?": "caption"}` | 3-6 items, label 18 |
| `layers` | stacks, precedence, architecture tiers (top first) | `{"items": [{"label","note?","tone?"}]}` | 2-6, label 24, note 80 |
| `compare` | before -> after, without -> with | `{"before": {"title","items":[]}, "after": {...}}` | title 32, 1-5 items of 60 |

`How it works` already renders `flow.svg` from `how.steps`. Do not add a `flow` visual that repeats it.

## Freeform (`kind: "file"`)

When no recipe fits (timeline, sequence diagram, matrix, map), write `<assets>/<name>.svg` yourself before `render`. `render` never overwrites or deletes it. `verify` runs `svglint` on it.

Fastest path: copy `examples/custom_timeline.py`, change the data, and run it. It imports `svgkit`:
- `svg_doc(title, desc, w, h, ctx)`: root with palette, dark mode, and reduced motion.
- `node`: box with label and note.
- `edge`: wire, pulse, and arrow.
- `arc_edge`, `bar`, `rect`, `label`, `para`, `pill`, `accent_edge`.
- `fit`: shrinks font size until text fits.

Hand-written SVG is fine too. Lint it with `python3 "$S/svglint.py" FILE.svg`.

Rules (`design.md` has the full list):
- Width 880 (`viewBox="0 0 880 H"`), `width="100%"`.
- Palette classes from `svgkit`, never raw colors.
- Labels are nouns or short verb phrases, never sentences.
- Motion: at most one looping effect per picture, 3-6 s, subtle (pulse along a wire, highlight walk, one-time grow). The rest state must be the finished picture.
- Check one render in a browser, light and dark. Text widths are estimated.

## Picking one

| The reader needs to see... | kind |
|---|---|
| what runs in what order | `flow` (usually `how` already covers it) |
| which part talks to which | `graph` |
| that it repeats until a condition | `loop` |
| what sits on top of what | `layers` |
| what changes when you adopt it | `compare` |
| how much (measured) | `bars` |
| anything else | `file` |
