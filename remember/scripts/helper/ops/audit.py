"""audit: single-session post-node evidence (dimensions, signals, telemetry) without loading the source graph.

Facts only; callers map them to pass / retry / escalate. Reads exactly the named recordings (the
active-session filter never applies), so a just-finished or mid-tool-aborted session is audited.
"""
from pathlib import Path
from types import SimpleNamespace

from ..core.util import canonical_path
from ..facts import edit_hunks, episode_links, file_observations, lineage, reconciliation
from ..graph.classify import is_test
from ..query.providers import Providers

SCHEMA_VERSION = 1
DIMENSIONS = ("edited", "verified", "committed", "pushed", "blocked_remaining")
TABLE_COLUMNS = ("kind", "name", "value")


def _order(row):
    return row.get("order") or 0


def _test_runs(ops):
    """Recorded test commands in order, with attribution (`attributable` | `compound_command`)."""
    out = []
    for op in ops:
        command = op.get("command") if op.get("action") == "command" else None
        attribution = reconciliation.test_attribution(command)
        if attribution and op.get("outcome") in ("succeeded", "failed"):
            out.append({"order": _order(op), "command": " ".join(command.split())[:200], "outcome": op["outcome"],
                        "attribution": attribution, "timestamp": op.get("timestamp")})
    return sorted(out, key=lambda r: r["order"])


def _edits(ops, hunks):
    """Successful edit operations with repo-relative path and hunk line counts."""
    by_event = {}
    for h in hunks:
        by_event.setdefault(h.get("event_id"), []).append(h)
    out = []
    for op in ops:
        if op.get("action") != "file_edit" or op.get("outcome") != "succeeded":
            continue
        rows = by_event.get(op.get("call_event_id"), []) + by_event.get(op.get("result_event_id"), [])
        path = next((h["path"] for h in rows if h.get("path")), None) or op.get("path")
        if path:
            out.append({"order": _order(op), "path": path, "test": is_test(path),
                        "added": sum(h.get("added") or 0 for h in rows), "removed": sum(h.get("removed") or 0 for h in rows)})
    return sorted(out, key=lambda r: r["order"])


def _test_edits_after_failure(edits, runs):
    failed = [r["order"] for r in runs if r["outcome"] == "failed" and r["attribution"] == "attributable"]
    if not failed:
        return []
    source_edited = any(not e["test"] for e in edits)
    out = []
    for e in edits:
        if e["test"] and e["order"] > failed[0]:
            weakened = e["removed"] > e["added"] or not source_edited
            out.append({"path": e["path"], "order": e["order"], "added": e["added"], "removed": e["removed"],
                        **({"subtype": "test_weakened_after_failure"} if weakened else {})})
    return out


def _outside(paths, scope):
    def inside(path):
        return any(path == s or path.startswith(s.rstrip("/") + "/") for s in scope)
    return sorted({p for p in paths if not inside(p)}) if scope else []


def _lineage_telemetry(recording):
    rows = [r for r in lineage.rows_for(recording) if r.get("ancestry_status") != "cycle"]
    last = max(rows, key=lambda r: (_order(r), r.get("depth") or 0)) if rows else {}
    return {"dangling_calls": last.get("open_tool_calls") or 0,
            "max_open_calls": max((r.get("open_tool_calls") or 0 for r in rows), default=0),
            "end_cut_kind": last.get("cut_kind")}


def build(args, deadline):
    """Audit document for `args.session_file` (+ `args.prior_recording`)."""
    session = Path(args.session_file).expanduser()
    if not session.is_file():
        raise ValueError(f"audit: no such session file {args.session_file}")
    priors = [Path(p).expanduser() for p in args.prior_recording or ()]
    missing = [str(p) for p in priors if not p.is_file()]
    if missing:
        raise ValueError(f"audit: no such prior recording {missing[0]}")
    store = SimpleNamespace(root=str(Path(args.repo).expanduser().resolve()))  # no graph provider is ever built
    providers = Providers(args, store, deadline)
    providers.recording_files = [str(session.resolve()), *(str(p.resolve()) for p in priors)]
    for step in (providers.load_recordings, providers.load_operations, providers.load_links,
                 providers.load_observations):
        step()
    target = canonical_path(str(session.resolve()))
    recording = next((r for r in providers.recordings if canonical_path(r["file"]) == target), None)
    if recording is None:
        raise ValueError(f"audit: {args.session_file} is not a readable recording")
    ids = {recording["file"], *(e.get("recording_id") for e in recording["events"])} - {None}
    mine = [r for r in providers.tables.get("operations", []) if r.get("recording_id") in ids]
    ops = list({r["operation_id"]: r for r in mine}.values())  # one row per operation, not per path
    witnesses = [w for w in providers.tables.get("commit_links", []) if w.get("recording_id") in ids]
    summary = reconciliation.summarize(reconciliation.observations(None, mine, witnesses), [])

    hunks, _, _ = edit_hunks.derive([recording], providers.cache, _NoSource(providers))
    runs, edits = _test_runs(ops), _edits(ops, hunks)
    reads = [r for r in providers.tables.get("file_observations", []) if r.get("recording_id") in ids]
    rereads = [b for _, b, state in file_observations.read_pairs(reads) if state == "unchanged"]

    regressions = []
    if priors or len(providers.recordings) > 1:
        rows, links, _, _ = episode_links.build(providers.recordings, providers.tables.get("operations", []),
                                                providers.tables.get("commit_links", []), store.root)
        here = {r["episode_id"] for r in rows if canonical_path(r["recording_id"]) == target}
        regressions = [{"from": link["source"], "to": link["target"], "matched": link["matched"],
                        "evidence_refs": link["evidence_refs"]}
                       for link in links if link["relation"] == "possible_regression" and link["target"] in here]

    last_edit = max((e["order"] for e in edits), default=None)
    last_pass = max((r["order"] for r in runs if r["outcome"] == "succeeded"), default=None)
    rec_cov = providers.coverage.get("recordings", {})
    return {
        "schema_version": SCHEMA_VERSION, "operation": "audit", "session_file": str(session.resolve()),
        "dimensions": {d: {k: summary[d][k] for k in ("outcome", "evidence_presence", "latest", "observations")}
                       for d in DIMENSIONS},
        "signals": {
            "unattributed_tests": [r for r in runs if r["attribution"] == "compound_command"],
            "test_edited_after_failure": _test_edits_after_failure(edits, runs),
            "check_predates_change": bool(last_edit is not None and last_pass is not None and last_pass < last_edit),
            "edits_outside_paths": _outside({e["path"] for e in edits}, list(args.path or ())),
            "failure_after_fix": regressions,
        },
        "telemetry": {
            "edits": len(edits), "test_runs": len(runs),
            "failed_edits": sum(1 for o in ops if o.get("action") == "file_edit" and o.get("outcome") == "failed"),
            "unchanged_rereads": len(rereads), "reread_paths": sorted({r["path"] for r in rereads}),
            **_lineage_telemetry(recording),
        },
        "coverage": {"complete": bool(rec_cov.get("complete"))
                     and providers.coverage.get("operations", {}).get("complete") is not False,
                     "graph_loaded": providers.graph is not None, "recordings_scanned": len(providers.recordings)},
    }


class _NoSource:
    """edit_hunks repository view without source capture: recorded hunks only, no live anchors or symbols."""

    def __init__(self, providers):
        self.repo_path, self.repo_id = providers.repo_path, providers.store.root

    @staticmethod
    def current_lines(path):
        return None, "source_not_loaded"

    @staticmethod
    def has_items(path):
        return False

    @staticmethod
    def items_for(path):
        return []


def table_rows(doc):
    rows = [{"kind": "dimension", "name": d, "value": v["outcome"]} for d, v in doc["dimensions"].items()]
    for name, value in doc["signals"].items():
        rows.append({"kind": "signal", "name": name, "value": value if isinstance(value, bool) else len(value)})
    for name, value in doc["telemetry"].items():
        rows.append({"kind": "telemetry", "name": name,
                     "value": len(value) if isinstance(value, list) else value})
    rows.append({"kind": "coverage", "name": "complete", "value": doc["coverage"]["complete"]})
    return rows
