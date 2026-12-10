# Explainer prose

Canonical prose rules for the README explainer. Layout skeleton stays in `template.md`; field caps stay in `svgvalidate.LIMITS` and are enforced by `verify`. When they conflict, this file wins on wording, `template.md` wins on order, the validator wins on numbers.

Goal: newcomer understands what it is, how it works, and how to run it without reading source. Done = `verify` passes with `body.md` pasted verbatim.

Order: Hero (title/tag/tagline + 2-sentence `lead`) > How it works > Key terms > The parts > optional What-you-get / Quick-reference / Principles > Getting-started > `footer`. Hero, Parts, Getting-started always; rest `null` omits. Include optionals only when relevant; never pad thin sections.

- `lead`: what it is, how, one guarantee. Never a section list.
- `how`: steps in run order, short verb names; `key_idea` = one sentence the design hangs on.
- `terms`: noun labels only; define concepts `parts` relies on.
- `parts`: one `###` per behavior-changing module (files that change together for one observable behavior). `file` = primary entry point and must exist; `tools` = entry commands it touches. What = job in one breath. How = mechanism bullets with real names, order, thresholds. Why = failure or cost prevented.
- `principles`: only rules enforced by code/tests; `tag` = invariant id. `reference`: only existing triggers, defaults, commands, env vars. `output`: only what user actually ends up with. Omit any of the three when not relevant.
- Getting-started commands verbatim from repo, fenced with lang, no `$`. Any command not actually run goes in `unverified` before render.
- Style: 1-2 sentences per field, ~20 words max per sentence. Name real files/tools/commands in `code`. Numbers only from code, config, or a real run. `code` and `**bold**` only inside fields; no links.
- Tone: plain, direct. No adjectives, slogans (`Not X. Just Y.`), rhetorical questions, praise, em dashes, emoji, curly quotes. ASCII only.
- Labels/alt: SVG labels are nouns or short verb phrases, also present in surrounding markdown. Alt says what the picture shows.
