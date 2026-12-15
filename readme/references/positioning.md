# Positioning: Problem, Value, Trade-offs, Alternatives

Spend the bulk of your thinking here before touching `brief.json`. A passable README lists what the author built; a great README lets a stranger decide in 30 seconds whether to adopt it or walk away.

## 1. Weigh `prior` First (Update Runs)

When `init` populates `brief.json`'s `prior` block from an existing `README.md`:

- Treat the existing pitch and `## Why` section as intentional, slow-changing repo identity, not rough draft copy to rewrite for style.
- Check recent commits, manifests, entry points, and tests against `prior`.
- **Default to preserving:** if the core problem, value, and trade-offs still hold, carry the existing wording forward (fixing only factual drift) and set `positioning.prior_decision` to `"preserved"`.
- **Reword only on real change:** if the repo pivoted, dropped a constraint, gained a major new capability, or the prior text was generic/missing key dimensions, revise carefully and state the exact code-backed reason in `positioning.prior_decision`.

## 2. Greenfield Analysis (New or Weak README)

Inspect entry points, manifests, tests, docs, and git log. Cite the real files you inspected in `positioning.evidence` (every path is verified on disk). Answer four questions with concrete specifics:

1. **User problem (`problem`):** What concrete friction, failure mode, or wasted effort happens without this project? Do not name the tech stack here.
2. **Concrete value (`value`):** What measurable or observable outcome does the user get? Cite real numbers, constraints, or guarantees from code or a real run. Never invent metrics.
3. **Deliberate trade-offs (`trade_offs`, 1-3 items):** What does this project explicitly refuse to do, leave out of scope, or trade away to achieve its value? Honest boundaries build trust faster than feature lists.
4. **Obvious alternatives (`alternatives`, 1-3 items):** Name the real tools, libraries, or built-in approaches a reader would already consider. For each, finish the sentence: "Choose `<name>` when..." (`choose_if`). Be fair; a reader who picks the alternative should still respect the repo.

## 3. Pitch Synthesis

Distill `problem` and `value` into:
- `tagline` (hero banner, <= 120 chars): one crisp line of user value.
- `pitch` (directly under hero, 1-2 sentences, <= 280 chars): what it does, for whom, and the concrete payoff. Never list internal modules or README sections.

## Weak vs. Better

- **Weak problem/value:** "A fast Rust and Bevy tool for procedural assets with a clean modular architecture."
- **Better problem/value:**
  - `problem`: "Hand-authoring 3D game props breaks down when a small team needs dozens of consistent variants."
  - `value`: "Compiles signed-distance-field specs into watertight meshes in under a second with deterministic seeds."
- **Weak trade-off:** "Currently early stage and may have bugs."
- **Better trade-off:** "Generates hard-surface and stylized props only; does not rig or skin organic characters."
- **Weak alternative:** "Unlike other tools, this one is simpler and faster."
- **Better alternative:** `{"name": "Blender geometry nodes", "choose_if": "Choose when you want interactive viewport sculpting and full PBR shader authoring."}`
