<picture><img src="docs/assets/readme/hero.svg" alt="readme" width="100%"></picture>

[![Python 3.9+](https://img.shields.io/badge/python-3.9%2B-blue)](https://www.python.org/)

Write concise, scannable GitHub READMEs directly in Markdown, backed by one Qt-safe `hero.svg` banner and deterministic verification. No temp files, no rigid JSON template lock.

```text
$ python3 scripts/readmeflow.py verify

PASS: README.md (words=216, images=0, svgs=1)
```

*Deterministic verification checks ASCII, links, `<picture>` images, raster size/width, SVG safety, copyable commands, and prose word budget.*

## Why readme

- **Flexible Markdown, deterministic checks:** The agent writes Markdown directly instead of fighting a JSON-to-Markdown compiler, so `## Why` can use clear value pillars and benchmark tables while scripts enforce objective quality gates.
- **High-signal proof over raw dumps:** Guides the agent to pick claim-bearing metrics, plain-English labels, and light/dark visual comparisons rather than opaque internal command output.
- **Zero fluff by default:** Keeps visible prose under 450 words, drops obvious Trade-offs/Alternatives filler unless genuinely useful, and verifies install commands against live code.

## Quick start

**Requires:** Python 3.9+ (standard library only)

### Install

Symlink the skill into your agent skills directory.

```bash
ln -s "$PWD" ~/.agents/skills/readme
```

### First run

Invoke `/readme` in your agent, or generate a hero banner and verify directly:

```bash
python3 ~/.agents/skills/readme/scripts/readmeflow.py hero --project demo --tagline "Short value line."
python3 ~/.agents/skills/readme/scripts/readmeflow.py verify
```

```text
docs/assets/readme/hero.svg
PASS: README.md (words=216, images=0, svgs=1)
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
| `readmeflow.py hero --project NAME --tagline TEXT [--tag LABEL]` | Render Qt-safe `hero.svg`, clean legacy v0.1 SVGs, and lint with `svglint`. |
| `readmeflow.py verify [--target README.md]` | Check ASCII, placeholders, local links, `<picture>` wrapping, raster headers, SVG lint, heading order, `$`-free fences, and word budget. |

Pass `--root DIR` when running outside the target repository.

## Troubleshooting

- **`verify` fails with non-ASCII:** Replace curly quotes, em dashes, or emojis with plain ASCII (`-`, `->`, straight quotes).
- **`verify` flags unwrapped images:** Wrap content images in `<picture><img ...></picture>` so GitHub does not turn them into raw-file links.

## Status & docs

Active (0.3.0) - Python 3.9+ stdlib only; no runtime dependencies.

- [Skill definition](SKILL.md)
- [Layout, proof, and style guide](references/guide.md)
- [CLI entry point](scripts/readmeflow.py)
