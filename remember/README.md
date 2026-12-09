![remember](docs/assets/readme/hero.svg)

<p align="center">

[Key terms](#key-terms) - [How it works](#how-it-works) - [The parts](#the-parts) - [Quick reference](#quick-reference) - [Design principles](#design-principles) - [Install](#install) - [Getting started](#getting-started) - [Uninstall](#uninstall)

</p>

## Key terms

![Key terms](docs/assets/readme/terms.svg)

## How it works

![Pipeline: parse -> load -> build -> answer -> deliver -> drop](docs/assets/readme/how.svg)

## The parts

![Part 1: Command runtime](docs/assets/readme/part-1.svg)

![Part 2: Recording ingest](docs/assets/readme/part-2.svg)

![Part 3: Git history](docs/assets/readme/part-3.svg)

![Part 4: Source graph](docs/assets/readme/part-4.svg)

![Part 5: Facts](docs/assets/readme/part-5.svg)

![Part 6: SQL engine](docs/assets/readme/part-6.svg)

![Part 7: Investigate](docs/assets/readme/part-7.svg)

![Part 8: Result delivery](docs/assets/readme/part-8.svg)

![Part 9: Checkpoint](docs/assets/readme/part-9.svg)

![Part 10: Historic slices](docs/assets/readme/part-10.svg)

## Quick reference

![Which operation](docs/assets/readme/reference-1.svg)

![Budgets](docs/assets/readme/reference-2.svg)

![Configuration](docs/assets/readme/reference-3.svg)

## Design principles

![Design principles](docs/assets/readme/principles.svg)

## Install

Needs Python 3.11+ and Git. Clone where your harness discovers skills (`~/.claude/skills/remember` for Claude Code):

```bash
git clone git@github.com:sij0sh/remember.git ~/.agents/skills/remember
```

Optional extras, in a venv outside the skill directory (an update replaces that folder):

```bash
python3 -m venv ~/.venvs/remember
~/.venvs/remember/bin/python -m pip install -r ~/.agents/skills/remember/requirements.txt
```

- `requirements.txt`: tree-sitter for Rust, Go, TS/JS and shell.
- `requirements-ml.txt`: dense retrieval and reranking for `slices`; point at it with `--ml-python` or `$REMEMBER_ML_PYTHON`.
- dsh `.jsonl.zstd` recordings on Python 3.11-3.13: `pip install zstandard`.

Claude Code deletes transcripts after 30 days unless `cleanupPeriodDays` is raised. Git history remains.

## Getting started

From the repository you want to inspect:

```bash
python3 ~/.agents/skills/remember/scripts/remember.py map --format table --no-primer
```

```text
ok | map | 30 of 214 rows | transient
gaps: {"count": 14084, "incomplete": 0, "query": "SELECT * FROM gaps"}
TRUNCATED: More computed rows exist; follow next. Coverage is reported separately.
kind       path                                   name
directory  .                                      .
directory  .agents                                .agents
file       .agents/design/decisions.md            decisions.md
...
```

`map` captured the source into a snapshot and listed it; `transient` means nothing else was kept. Next, ask about a goal:

```bash
python3 ~/.agents/skills/remember/scripts/remember.py investigate graph cache snapshot --path scripts/helper/graph/store.py --format table
```

Follow any returned ref with `show REF --format table` or `trace REF --format table`. `remember.py describe` lists commands and tables. Agent workflow: [SKILL.md](SKILL.md).

### Tests

```bash
python3 -m unittest discover -s tests
ruff check .
```

Tests use disposable repositories and need no network. Parser tests skip without the tree-sitter extras; `ruff` is in `requirements-dev.txt`.

## Uninstall

```bash
rm -rf ~/.agents/skills/remember ~/.cache/remember ~/.venvs/remember
```

Adjust paths if you used another skill location, `XDG_CACHE_HOME` or `--cache`. With default settings, remember writes nothing into the repositories it reads.

## Reference

- [Runtime and SQL](references/runtime.md)
- [Graph tools](references/graph.md)
- [History tools](references/history.md)
- [Setup and limits](references/reader.md)
- [Architecture](references/architecture.md)
- [Issues](https://github.com/sij0sh/remember/issues)

<sub>Derived from SKILL.md, references/*.md, settings.json, requirements*.txt and scripts/helper/.</sub>
