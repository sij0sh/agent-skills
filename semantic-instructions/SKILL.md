---
name: semantic-instructions
description: Use when creating, editing, reviewing, or simplifying instructions for AI agents (prompts, SKILL.md, AGENTS.md, agent definitions, workflow/eval instructions).
disable-model-invocation: true
---

Write the shortest instruction set that achieves the intended outcome. Keep only sentences that supply context, constraints, formats, or safety boundaries the agent cannot infer on its own.

State the goal and completion condition, and leave the method to the agent unless order or technique matters. Check sufficiency: ensure no concrete edge case can satisfy the wording literally while missing the intended outcome or a non-inferable constraint. Before finalizing, review each sentence analyzing impact if removed, then remove any that would have little to no impact on intended outcome.
