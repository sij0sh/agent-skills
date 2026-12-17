---
name: inspector
description: Generate and incrementally maintain an offline simple terms HTML codebase report (interactive capability map, blast radius, click-to-expand file blurbs, and per-commit Vibe-Commit Build Log) backed by deterministic scanning and optional remember forensics.
disable-model-invocation: true
---

# Inspector

Compile one offline `docs/report.html` a non-technical reader can scan: a
System Map, a Build Log of simple terms commit receipts, and stacked
click-to-expand file appendices. Scripts own measurement, flags, and HTML;
you own simple terms synthesis. Never cross the two.

Set `S` to this skill's absolute `scripts` directory (Python 3.11+ stdlib
only; run from repo root or pass `--root DIR`).

- Read `references/narrative-guide.md` when writing map prose, receipt prose, or flag watchouts.
- Read `references/contracts.md` when checking artifact schemas, strict validation, or receipt ownership.
- Read `references/scanner-and-renderer.md` when diagnosing scan metrics, remember coverage, or rendering.
- Open `references/example-pi-graft-narrative.json` when drafting a map and `references/example-receipt-draft.json` when drafting a receipt.

## Full Snapshot Workflow (initial setup or structural refresh)

1. **Scan.** Never estimate LoC, blast radius, or churn by hand.
   ```bash
   python3 "$S/reportflow.py" scan

```

Prints temp `facts.json` path, provider (`remember` or `fallback_regex`),
and `stale_blurbs` count. Stop if `facts.files` is empty.

2. **Read strategically.** Read temp `facts.json`, `README.md`, `facts.entries`,
the top 3-5 highest-blast-radius files, and any file listed as stale.
3. **Draft committed blueprints.**
* `docs/report-data/map.json`: partition 100% of `facts.files` into 4-8
human-job capabilities (`entry | core | integration | foundation`),
backed `flows[]`, `takeaways[]`, and `glossary[]`.
* `docs/report-data/files.json`: one hash-keyed blurb entry per file in
`facts.files` and `facts.referenceFiles` (`blobSha` must match
`facts.json`; `pieces[].symbol` must match `facts.files[].symbols` for
scripts and be `null` for non-scripts).


4. **Verify and render.** Fix JSON (never `facts.json`) until exit 0.
```bash
python3 "$S/reportflow.py" verify

```


Validates all files under `--strict`, writes `docs/report.html`, and
deletes the OS temp run dir on pass.

## Fast Per-Commit Workflow (right alongside `git commit`)

1. **Prep packet.**
```bash
python3 "$S/reportflow.py" prep-commit --rev HEAD

```


Writes temp `commit-packet.json` using `remember --include-current` (or
fallback diff) and lists `mapSync` changes, `staleBlurbs`, and triggered
Watch-Out flags.
2. **Synthesize only the delta.** Read temp `commit-packet.json` and the
commit diff:
* Update `docs/report-data/map.json` only if `mapSync` lists added,
deleted, or renamed product files.
* Refresh `docs/report-data/files.json` only for paths in `staleBlurbs`.
* Write a small temp receipt draft JSON (`kind` and `narrative` only; the
script injects deterministic `metrics` and `evidence`). Every flag in
`metrics.flags` must have a matching `narrative.watchouts[]` item with
both `plain` and `pushback`.


3. **Append and verify.**
```bash
python3 "$S/reportflow.py" append --draft /path/to/draft.json
python3 "$S/reportflow.py" verify

```


To collapse a feature branch into one milestone receipt:
```bash
python3 "$S/reportflow.py" rollup --since BASE_SHA --draft /path/to/draft.json
python3 "$S/reportflow.py" verify

```



## Invariants

* ASCII-only across all JSON files; zero backticks, file extensions, symbol
names, or measured digits in simple terms prose fields.
* Every flow arrow in `map.json` must have a real edge in `facts.edges`.
* Every deterministic flag in `commit-packet.json` must be addressed 1:1 in
`narrative.watchouts[]` with a copyable `pushback` prompt.
* Never hide partial coverage: fallback or partial `remember` scans remain
badged in `docs/report.html`.
