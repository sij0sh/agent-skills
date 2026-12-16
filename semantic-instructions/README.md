<picture><img src="docs/assets/readme/hero.svg" alt="semantic-instructions: minimal agent instructions" width="100%"></picture>

A two-paragraph skill that drafts the shortest instructions an agent needs: prompts, `SKILL.md`, `AGENTS.md`, agent definitions. Use its output as a base, then tune it by hand.

<picture><img src="docs/assets/readme/rails-vs-minimal.svg" alt="Verbose prompt rails versus minimal instructions" width="100%"></picture>

## Why semantic-instructions

- **LLMs write poor agent instructions.** Asked to instruct another agent, models pad with defensive advice, numbered checklists, and bold-label bullets. They also struggle to tell universal knowledge from project-specific facts.
- **Less is more.** Frontier models already carry planning and verification loops in their own reasoning. Redundant steps override those loops, dilute real constraints, and teach the agent to mirror bloated prose. Extra instructions can lower quality, not just waste tokens.
- **A base, not a final answer.** The skill strips a draft down to goal, completion condition, and context the agent cannot infer. You know which facts are genuinely non-obvious; finish by hand-editing before you commit.

| Verbose habit | What it costs | Minimal alternative |
|---|---|---|
| Step-by-step workflow | Overrides the model's own reasoning, wastes turns | Goal + completion condition; order only when it matters |
| Restated baseline skills | Buries the real constraints | Only context the agent cannot infer |
| Bold-label bullets, slogans | Agent mirrors the same AI prose | Plain sentences in the register you want back |
| Rules matching default behavior | Tokens with no effect | Delete any rule whose removal changes nothing |

## Quick start

**Requires:** nothing beyond your agent. No scripts.

### Install

Installed with the rest of [agent-skills](../README.md#install); the sync hook keeps the copy current.

### First run

The skill is manual-only (`disable-model-invocation: true`), so it adds no context until called:

```text
/semantic-instructions tighten AGENTS.md
```

Review the diff, then edit the result by hand.

## Reference

The entire skill body, from `SKILL.md`:

```text
Write the shortest instruction set that achieves the intended outcome. Keep only
sentences that supply context, constraints, formats, or safety boundaries the
agent cannot infer on its own.

State the goal and completion condition, and leave the method to the agent unless
order or technique matters. Before finalizing, review each sentence analyzing
impact if removed, then remove any that would have little to no impact on
intended outcome.
```

Pair it with deterministic scripts for objective checks (lint, links, AST); keep prose for judgment only.

<sub>Derived from `SKILL.md` and `VERSION` (0.1.3).</sub>
