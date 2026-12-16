# Contracts: files, schemas, and validation

Schemas are canonical under `schemas/` (JSON Schema Draft 2020-12). Never edit
`facts.json` or `commit-packet.json` to satisfy narrative files; validators and
scripts own measurements and flags, the agent owns prose only.

## Files and lifecycle

| Artifact | Location | Owner | Lifecycle |
| --- | --- | --- | --- |
| `facts.json` | OS temp dir | `scan_facts.py` | Regenerated on `scan`, `prep-commit`, `render`, `verify`; removed on passing `render --strict` / `verify` |
| `commit-packet.json` | OS temp dir | `commit_delta.py` | Written by `prep-commit`; removed with temp dir |
| `map.json` | `docs/report-data/map.json` | Agent, validated | Committed; update only when files are added, removed, or regrouped |
| `files.json` | `docs/report-data/files.json` | Agent, validated | Committed; one hash-keyed simple terms entry per product and reference file |
| `ledger.jsonl` | `docs/report-data/ledger.jsonl` | `append` / `rollup` scripts | Committed append-only; one compact JSON object per line |
| `report.html` | `docs/report.html` | `render_html.py` | Committed offline output; System Map + Build Log tabs |

## `facts.json` (`schemas/facts.v2.schema.json`)

Scanner output. Adds `provenance` and typed `edges[].kind` to the former facts.
Field formulas live in `scanner-and-renderer.md`.

```jsonc
{
  "schema": "inspector.facts/2",
  "generatedAt": "ISO-8601",
  "provenance": { "provider": "remember|fallback_regex", "status": "ok|partial",
                  "headSha": "sha|null", "snapshotId": "snapshot:...|null",
                  "gapsCount": 0, "parsersUnavailable": [] },
  "repo": { "name": "...", "version": "x|null", "description": "...", "churnWindowDays": 90 },
  "totals": { "files": 0, "lines": 0, "layers": { "product|tests|tooling|docs|schemas|config": { "files": 0, "lines": 0, "effectiveLoc": 0 } } },
  "entries": ["declared or zero-inbound product files"],
  "externalDeps": ["sorted package names, stdlib excluded"],
  "files": [{ "path": "...", "lines": 0, "effectiveLoc": 0, "churn90d": 0,
              "blobSha": "40-hex git blob hash", "symbols": [{"name": "x", "kind": "function", "line": 1, "endLine": 2}],
              "inDegree": 0, "outDegree": 0, "blastCount": 0, "blastPct": 0,
              "affectedEntries": [], "exclusiveFiles": [], "testFiles": [],
              "hasInlineTests": false, "fragility": 0.0 }],
  "referenceFiles": [{ "path": "schemas/x.schema.json", "layer": "schemas", "kind": "schema",
                       "lines": 0, "churn90d": 0, "blobSha": "40-hex", "referencedBy": [] }],
  "edges": [{ "from": "product file", "to": "product file", "kind": "IMPORTS|CALLS_STATIC|REFERENCES" }],
  "tests": [{ "path": "...", "lines": 0, "effectiveLoc": 0, "isHelper": false,
              "targets": ["product files"], "primaryTarget": "product file|null" }]
}
```

`docs/report.html` is excluded from scans so rendering cannot change its own
input totals.

## `map.json` (`schemas/map.v1.schema.json`)

Committed capability partition. Hard caps (schema enforced):

- `title` 3-90 chars; `summary` 20-420 chars; 1-8 capabilities, 24 flows max,
  1-5 takeaways (15-220 chars), 8 glossary terms max.
- Capability `id` `^[a-z][a-z0-9_]{1,39}$`; `name` 3-48; `job` 10-220;
  `trigger`/`handoff` 10-180; `if_it_fails` 10-220; `files` non-empty unique.
- `layer`: `entry|core|integration|foundation`; `category`:
  `core|safety|integration|foundation`.
- Flow `label` 3-48 chars; flow direction is importer -> imported.

Prose fields (`summary`, `job`, `trigger`, `handoff`, `if_it_fails`,
`takeaways`) are simple terms: no backticks, no source-file extensions, no
measured digits, ASCII only.

## `commit-packet.json` (`schemas/commit-packet.v1.schema.json`)

Ephemeral deterministic handoff written by `prep-commit`. Agent reads it plus the
commit diff; never hand-edit it. Highlights:

- `rev`, `parentRev`, `date`, `branch`, `subject`, `sessionId`
- `coverage`: `remember_full` | `remember_partial` | `fallback_regex`;
  `coverageNotes[]`
- `trivial`: true when product changed lines < 20 and no flags, cross edges, or
  new dependencies
- `mapSync`: `addedFiles`, `deletedFiles`, `renamedFiles`, `touchedCapabilities`,
  `unassignedFiles`
- `metrics`: `locAdded`, `locDeleted`, `locDelta`, `filesChanged`,
  `blastDeltaPct`, `capabilityDeltas[]`, `newCrossEdges[]`, `newDeps`,
  `reversibility` (`easy|moderate|hard`), `reversibilityReasons`, `flags[]`,
  `coverage`
- `triggeredFlags[]`: deterministic `flag`, `severity`, `witness`, `refs`
- `sessionContext`: `userPrompts`, `verifiedOutcome` (`succeeded|failed|mixed|unknown`),
  `signals`, `revisions`, `scars`, `evidenceRefs`

## Agent draft (input to `append` / `rollup`)

```jsonc
{
  "kind": "feature",           // feature | fix | refactor | chore | revert
  "narrative": {
    "headline": "5-90 chars",
    "summary": "15-260 chars",
    "capabilities": ["existing map capability ids"],
    "what_changed": ["8-160 chars each; 1-5 items"],
    "strengths": ["8-180 chars each; up to 3"],
    "watchouts": [{
      "flag": "COUPLING_JUMP", // triggered flags + optional ADVISORY
      "severity": "high",      // high | med | low
      "plain": "15-220 chars",
      "pushback": "15-220 chars"
    }]
  }
}
```

`append` takes only `kind` and `narrative` and injects `metrics` and `evidence`
from the packet; trivial packets are tagged `chore`.

## `ledger.jsonl` (`schemas/ledger-entry.v1.schema.json`)

One JSON object per line:

```jsonc
{
  "schema": "inspector.ledger-entry/1",
  "entryType": "commit|rollup",
  "rev": "40-hex", "includedRevs": ["40-hex"], "date": "ISO-8601",
  "branch": "main|null", "sessionId": "uuid|null", "kind": "feature|fix|refactor|chore|revert",
  "metrics": { "locDelta": 0, "filesChanged": 0, "blastDeltaPct": 0,
               "newDeps": [], "reversibility": "easy|moderate|hard",
               "flags": [], "coverage": "..." },
  "narrative": { "headline": "...", "summary": "...", "capabilities": ["id"],
                 "what_changed": [], "strengths": [], "watchouts": [] },
  "evidence": { "files": [], "sessionRefs": [] }
}
```

A rollup entry covers a commit range; renderers hide member commit cards whose
rev appears in any rollup `includedRevs` while keeping every SHA in evidence.

## Strict validation matrix (`validate.py`)

Errors are fatal; under `--strict`, warnings (simple terms firewall) are fatal
too.

1. **Schema and ASCII:** `facts.json`, `map.json`, and every ledger entry pass
   their schema and contain zero non-ASCII code points.
2. **Complete file partition:** every `facts.files[].path` appears in exactly one
   capability; no unknown, deleted, duplicate, or unassigned files.
3. **Real edge backing:** every `map.flows[]` arrow matches a real capability pair
   derived from `facts.edges`.
4. **Simple terms firewall:** regex rejects backticks, source-file extensions,
   and measured digits in map prose (`summary`, 4-question cards, `takeaways`)
   and ledger prose (`headline`, `summary`, `what_changed`, `strengths`,
   `watchouts[].plain`).
5. **1:1 anti-sycophancy coverage:** each flag in `metrics.flags` has a matching
   `watchouts[]` entry with the exact flag id, non-empty `plain`, and non-empty
   `pushback`; `ADVISORY` cannot substitute; missing flags fail.
6. **Git reachability (non-fatal):** historical ledger revisions checked with
   `git cat-file -e`; unreachable SHAs from rebases or squashes badge as
   `squashed` rather than failing the render.

Invalid narrative capability ids (not in `map.json`) are also rejected.


## `files.json` (`schemas/files.v1.schema.json`)

Committed hash-gated simple terms blurbs keyed by repository path. Every path in
`facts.files[]` and `facts.referenceFiles[]` needs one entry whose `blobSha`
matches `facts.json`.

- Product scripts use `kind: "script"` and may anchor pieces to a real `symbol`
  from `facts.files[].symbols`.
- Non-script entries use `schema | config | doc` (or `declarative`) and must set
  `pieces[].symbol` to `null`; pieces describe key rules or sections.
- Prose fields (`role`, `blurb`, `whyItExists`, `pieces[].label/does/why`, and
  optional `ifChangedCarelessly`) follow the same ASCII-only, no-backticks,
  no-file-extensions, no-measured-digits firewall as map and ledger prose.
- Stale hashes fail `--strict`; prep-commit lists changed or new paths under
  `commit-packet.json.staleBlurbs`.
