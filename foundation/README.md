![foundation: stateless guardrails for agent-built codebases](docs/assets/readme/hero.svg)

<p align="center">

[Key terms](#key-terms) - [How it works](#how-it-works) - [The parts](#the-parts) - [Quick reference](#quick-reference) - [Design principles](#design-principles) - [Install](#install) - [Getting started](#getting-started)

</p>

## Key terms

![Key terms](docs/assets/readme/terms.svg)

## How it works

![Pipeline: audit -> propose -> wire -> verify](docs/assets/readme/how.svg)

## The parts

![Part 1: Conviction checker](docs/assets/readme/part-1.svg)

![Part 2: Topology checker and map compiler](docs/assets/readme/part-2.svg)

![Part 3: Templates](docs/assets/readme/part-3.svg)

![Part 4: Foundation record](docs/assets/readme/part-4.svg)

## Quick reference

![The 7 convictions](docs/assets/readme/reference-1.svg)

## Design principles

![Design principles](docs/assets/readme/principles.svg)

## Install

Scripts need only Python 3.9+ (stdlib). `mise` installs the pinned dev toolchain (Python, `ruff`, `gitleaks`) used to verify this repo. Untested here: run `mise trust` first if mise refuses the config.

```bash
mise install
```

## Getting started

```bash
python3 scripts/check_convictions.py --root .
```

```text
Convictions (/path/to/foundation)
----------------------------------------------------------------
[PASS] runtime-parity
[PASS] hexagonal-boundaries
[PASS] topology-budgets
[NA  ] derived-maps
       - Non-cellular layout; root.map.json not required.
[PASS] static-hygiene
[PASS] secrets-hygiene
[PASS] tamper-resistance
----------------------------------------------------------------
PASS
```

The checker scored this repo against all seven convictions; `derived-maps` is NA because the layout is not cellular. Exit code is 0 when nothing fails, 1 otherwise. Point `--root` at any repo; add `--json` for a `convictions.check/1` envelope.

More commands:

```bash
# Regenerate repo.map/1 indexes for a cellular repository
python3 scripts/topology.py --root /path/to/repo --write

# Verify this repository (lint, tests, secrets, convictions)
mise install && mise run check
```

<sub>Derived from SKILL.md, README.md, mise.toml, .agents/foundation.json, scripts/check_convictions.py, scripts/topology.py and assets/.</sub>
