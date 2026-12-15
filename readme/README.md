<picture><img src="docs/assets/readme/hero.svg" alt="readme" width="100%"></picture>

[![Python 3.9+](https://img.shields.io/badge/python-3.9%2B-blue)](https://www.python.org/)

Render a concise GitHub README.md centered on user problem, trade-offs, and real proof. Deterministic scripts check positioning evidence, proof images, word budget, and hero SVG safety.

```text
$ python3 scripts/readmeflow.py verify

PASS: README.md (words=197, proof=terminal, unverified=0)
```

*Deterministic verification checks positioning, proof, SVG safety, and word budget.*

## Why readme

Hand-written READMEs drift into stale module tours, while LLM rewrites silently overwrite project positioning on every update. Keeps READMEs under 450 prose words with a Qt-safe hero SVG, verified visual proof, and stateless prior-positioning continuity.

**Trade-offs**

- Targets GitHub-flavored Markdown with strict section order rather than freeform narrative docs.
- Generates only the opening hero SVG; relies on real screenshots or terminal output for proof.

**Alternatives**

- **Hand-written README.md** - Choose when your project needs custom marketing layout or long-form essays.
- **Sphinx / MkDocs** - Choose when you need multi-page API documentation rather than a single landing page.

## Quick start

**Requires:** Python 3.9+ (standard library only)

### Install

Symlink the skill into your agent skills directory.

```bash
ln -s "$PWD" ~/.agents/skills/readme
```

### First run

Invoke `/readme` in your agent, or initialize a brief directly:

```bash
python3 ~/.agents/skills/readme/scripts/readmeflow.py init
```

```text
brief: /tmp/readme-skill-.../brief.json
body: /tmp/readme-skill-.../body.md
```

<details>
<summary>Uninstall</summary>

Generated READMEs stay in your repos.

```bash
rm ~/.agents/skills/readme
```

</details>

## Reference

### Commands

| Command | Effect |
|---|---|
| `readmeflow.py init` | Extract prior positioning and write temp `brief.json`. |
| `readmeflow.py render` | Validate brief; write `hero.svg` and temp `body.md`. |
| `readmeflow.py verify` | Check brief, proof, SVG safety, word budget, and README; clean temp dir. |

Pass `--root DIR` when running outside the target repository.

<details>
<summary>Run against another directory</summary>

Pass `--root DIR` to run from outside the target repo:

```bash
python3 scripts/readmeflow.py --root /path/to/repo init
```

</details>

## Troubleshooting

- **verify fails with non-ASCII:** Replace curly quotes, em dashes, or emojis with plain ASCII in brief.json and re-render.

## Status & docs

Active - Python 3.9+ stdlib only; no runtime dependencies.

- [Skill definition](SKILL.md)
- [CLI entry point](scripts/readmeflow.py)

<sub>Derived from SKILL.md and scripts/.</sub>
