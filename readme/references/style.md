# Style

Applies to README text, every `explainer` field, visual labels, and alt text.

## Voice: plain and direct

- **Teach to a wide audience** Reader is new to the project. Explain what it is, how it works, why each piece exists.
- **How it works first.** Keep `how` readable in plain language without undefined jargon. `terms` comes right after to unpack concepts before the deep-dive `parts` cards.
- **What / How / Why.** What = job in one breath. How = mechanism as bullets (thresholds, order, files). Why = the failure it prevents or the cost it saves.
- **Name the code.** Parts point at real files; tools/hooks/commands use their real names in `code`.
- **Numbers only from source.** Thresholds, caps, sizes from code, config, docs, or a real run. Never invent.

## Text rules

- **No AI slop.** No em/en dashes, curly quotes, symbols, emojis. No contrast slogans ("Not X. Not Y. Just Z."), staged rhetorical questions, dramatic fragments, generic praise.
- **Max ~20 words per sentence.** Split compound sentences; do not chain clauses with semicolons or colons.
- **One idea per field.** 1-2 sentences per field; caps in `svgvalidate.LIMITS` enforce it.
- **No table of contents in `lead`.** Say what the project does, how, and its core guarantee. Never list the README's sections; the nav bar does that.
- **Noun-first terms.** Term label is the noun (`brief.json`, `Step check`), not `What is "the brief"?`, so readers scan down the left edge.
- **Commands first.** Copyable blocks, no `$` prompts, language on every fence. Verified output.
- **Inline markup in fields:** `` `code` `` and `**bold**` only. No links, no nested markup.
- **Visual labels are nouns or short verb phrases.** No sentences inside SVGs; the explanation goes in the markdown next to it.
- **Alt text says what the picture shows**, not what it is: `brief feeds render and custom SVGs; verify checks both`, not `architecture diagram`.
- **Tagline: one line, no period stack.** It sits under the title in the hero; the lead does the explaining.
