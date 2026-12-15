# Style

Applies to every field in `brief.json`, `hero.svg`, captions, and alt text.

## Voice

- **Concrete over descriptive.** Name the mechanism, latency, constraint, or file. Cut promotional adjectives ("powerful", "seamless", "modern", "robust", "lightweight").
- **Short sentences.** Target <= 20 words per sentence. Split compound clauses.
- **Short README.** Aim for 250-450 prose words (excluding code fences, tables, and `<details>`). `verify` warns above 450 and fails above 650. Offload architecture tours to `docs/`.
- **Evidence only.** Commands, flags, defaults, paths, and numbers must come from the repo or a live run. Mark unrun commands in `unverified`.

## Strict Formatting Rules

- **ASCII only.** Straight quotes, plain hyphens (`-`), no em/en dashes, no curly quotes, no emojis, no Unicode arrows (use `->`).
- **No AI slop.** No contrast slogans ("Not X. Not Y. Just Z."), no rhetorical questions, no dramatic fragments, no generic praise.
- **Copyable commands.** Quick-start code fences carry a language tag and never prefix lines with `$`.
- **Unlinked images.** Every image renders inside `<picture>` so GitHub does not turn it into a raw-file link.
- **Minimal alerts.** Reserve GitHub alerts (`> [!WARNING]`) for untested commands. Do not stack alerts.
- **No internal module tours.** Do not list every file or class in the README; link to `docs/` instead.
