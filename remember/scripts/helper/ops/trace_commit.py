"""Commit-anchored trace assembly for ``trace``."""
import json
import re

from ..core.util import digest
from ..facts import message_segments, reconciliation
from .trace_episode import _find, episode


def _commit_fact(providers, sha):
    row = next((item for item in providers.tables.get("commits", []) if item.get("sha") == sha), None)
    if row:
        return {"sha": row.get("sha"), "subject": row.get("subject"),
                "committed_at": row.get("committed_at"), "author_name": row.get("author_name"),
                "basis": "git_log"}
    root = providers.resolver.repo(providers.store.root)
    if not root:
        return {"sha": sha, "subject": None, "committed_at": None, "author_name": None,
                "basis": "recorded_only", "git": "unavailable"}
    exists = providers.resolver.run(root, "cat-file", "-e", sha + "^{commit}")
    if exists is None:
        return None
    text = providers.resolver.run(root, "show", "-s", "--format=%H%x1f%s%x1f%cI%x1f%an", sha)
    parts = (text or "").strip().split("\x1f")
    return {"sha": parts[0] if parts and re.fullmatch(r"[0-9a-f]{40}", parts[0]) else sha,
            "subject": parts[1] if len(parts) > 1 else None,
            "committed_at": parts[2] if len(parts) > 2 else None,
            "author_name": parts[3] if len(parts) > 3 else None, "basis": "git_show"}


def _commit_changes(providers, sha):
    return [row for row in providers.tables.get("changes", []) if row.get("sha") == sha]


def _related(providers, commit_sha, changed_paths, witness_recordings, max_related=5):
    """Bounded noncausal context: recordings whose exact repository paths overlap the commit."""
    if not changed_paths:
        return [], 0
    rows, seen, omitted = [], set(), 0
    recordings = {item.get("file"): item for item in providers.recordings}
    for operation in providers.tables.get("operations", []):
        if operation.get("path_location") != "repository":
            continue
        recording_id = operation.get("recording_id")
        if recording_id in witness_recordings:
            continue
        path = providers.repo_path(operation)
        if path not in changed_paths:
            continue
        identity = (recording_id, operation.get("lane"))
        if identity in seen:
            continue
        seen.add(identity)
        if len(rows) >= max_related:
            omitted += 1
            continue
        recording = recordings.get(recording_id)
        # The operation's own request, not the lane's first one.
        request = _find(recording, operation.get("request_ref"))
        if request is not None and request.get("request_origin") != "human":
            request = None
        rows.append({"section": "related", "relation": "related_context", "basis": "path_overlap",
                     "recording_id": recording_id, "lane": operation.get("lane"),
                     "path": path, "path_raw": operation.get("path_raw"),
                     "operation_id": operation.get("operation_id"), "action": operation.get("action"),
                     "ref": operation.get("call_ref") or operation.get("result_ref"),
                     "request_ref": request.get("ref") if request else None,
                     "request": message_segments.prose(request)[:300] if request else None,
                     "meaning": "shared path; not proof of authorship or contribution"})
    return rows, omitted


def commit_trace(args, store, providers, deadline, base_argv):
    """Trace one commit through every bounded witness lane plus labeled path-overlap context."""
    from .trace import (
        MAX_DEEPEN,
        MAX_RELATED,
        MAX_WIDEN,
        _compact,
        _deepen,
        _package_dimensions,
        _trace_ref,
        _unique,
        _widen,
    )

    sha = args.ref.removeprefix("git:")
    providers.load({"commit_links", "operations", "checkpoints"})
    providers.load({"commits", "changes"})
    fact = _commit_fact(providers, sha)
    if fact is None:
        raise ValueError("Commit unavailable in the selected repository")
    witnesses_all = providers.tables.get("commit_links", [])
    witnesses = [row for row in witnesses_all
                 if row.get("sha") == sha or row.get("recorded_sha") == sha]
    archive_coverage, targeted_search = None, None
    if not witnesses:
        matches, search = providers.match_recordings(sha, fact.get("subject"))
        targeted_search = search
        if matches:
            archive_coverage = {name: _compact({key: value for key, value in item.items()
                                               if key != "gaps"})
                                for name, item in providers.coverage.items()}
            providers.reload_recordings(matches)
            witnesses_all = providers.tables.get("commit_links", [])
            witnesses = [row for row in witnesses_all
                         if row.get("sha") == sha or row.get("recorded_sha") == sha]
    by_recording = {}
    for witness in witnesses:
        by_recording.setdefault(witness.get("recording_id"), []).append(witness)
    recordings = {item.get("file"): item for item in providers.recordings}
    lanes_data, rows, deepen, widen, comparisons, observations, claims = [], [], [], [], [], [], []
    deepen_omitted = widen_omitted = 0
    witness_recordings = set(by_recording)
    witness_count = 0
    for recording_id, found in by_recording.items():
        recording = recordings.get(recording_id)
        if recording is None:
            continue
        exchanges = {}
        for witness in found:
            key = (json.dumps(witness.get("request_ref"), sort_keys=True)
                   if witness.get("request_ref") else witness.get("branch") or witness.get("event_id"))
            exchanges.setdefault(key, []).append(witness)
        for group in exchanges.values():
            target = _find(recording, group[0].get("ref"))
            if target is None:
                continue
            data = episode(recording, target, providers.tables.get("operations", []),
                           providers.tables.get("checkpoints", []), witnesses_all)
            witness_count += len(data["lanes"])
            for row in data["rows"]:
                row = dict(row)
                row.setdefault("lane_role", "commit_witness")
                rows.append(row)
            lanes_data.extend(data["lanes"])
            comparisons.extend(data["comparisons"])
            observations.extend(data["observations"])
            claims.extend(data["claims"])
            found_deepen, found_deepen_omitted = _deepen(base_argv, store, data)
            deepen.extend(found_deepen)
            deepen_omitted += found_deepen_omitted
            if data["request"] is not None:
                found_widen, found_widen_omitted = _widen(base_argv, recording, data)
                widen.extend(found_widen)
                widen_omitted += found_widen_omitted
    changed = _commit_changes(providers, sha)
    changed_paths = {row.get("path") for row in changed if row.get("path")}
    commit_in_window = any(row.get("sha") == sha for row in providers.tables.get("commits", []))
    related, omitted_related = _related(providers, sha, changed_paths, witness_recordings, max_related=MAX_RELATED)
    rows += related
    related_widen = [_trace_ref(base_argv, row["ref"],
                                "Trace the exchange sharing a changed path (not proof of contribution)")
                     for row in related if isinstance(row.get("ref"), dict)]
    rows = [{"section": "commit_fact", "sha": fact.get("sha"), "subject": fact.get("subject"),
             "committed_at": fact.get("committed_at"), "author_name": fact.get("author_name"),
             "basis": fact.get("basis"), "changed_paths": sorted(changed_paths)[:12],
             "changed_paths_total": len(changed_paths)}] + rows
    witness_shas = sorted({row.get("sha") for row in witnesses if row.get("sha")})
    dimensions = reconciliation.summarize(observations, claims)
    dimensions["committed"] = {"evidence_presence": "observed", "outcome": "succeeded",
                               "latest": {"observation_id": f"commit:{fact.get('sha')}", "value": fact.get("sha"),
                                          "outcome": "succeeded"},
                               "observations": 1, "claims": 0, "values": [fact.get("sha")]}
    for dimension in reconciliation.DIMENSIONS:
        if dimension == "committed":
            continue
        if dimensions[dimension]["evidence_presence"] == "observed":
            dimensions[dimension]["scope"] = "witness lanes; separate exchanges"
    coverage = {name: _compact({key: value for key, value in item.items() if key != "gaps"})
                for name, item in providers.coverage.items()}
    operation_rows = [row for row in rows if row.get("section") == "operation"]
    unknown_operations = [row for row in operation_rows if row.get("outcome") not in ("succeeded", "failed")]
    unpaired_operations = [row for row in operation_rows if row.get("pairing") != "paired"]
    checkpoint_rows = [row for row in rows if row.get("section") == "checkpoint"]
    unresolved_checkpoints = [row for row in checkpoint_rows if row.get("boundary_status") != "resolved"]
    coverage["operations"] = {"complete": not unknown_operations and not unpaired_operations,
                              "used": len(operation_rows), "unknown_outcomes": len(unknown_operations),
                              "unpaired": len(unpaired_operations), "source": "witness-lane operations"}
    coverage["checkpoints"] = {"complete": not unresolved_checkpoints, "used": len(checkpoint_rows),
                               "unresolved_boundaries": len(unresolved_checkpoints),
                               "source": "witness-lane checkpoint boundaries"}
    coverage["links"] = {"complete": bool(witnesses), "used": len(witnesses),
                         "unresolved": 0 if witnesses else 1, "source": "commit witnesses"}
    coverage["episode"] = {"complete": not omitted_related and bool(witnesses)
                           and coverage["operations"]["complete"] and coverage["checkpoints"]["complete"],
                           "witness_lanes": witness_count, "witness_recordings": len(by_recording),
                           "related_returned": len(related), "related_omitted": omitted_related,
                           "witness_shas": witness_shas[:4],
                           "commit_changes": "available" if commit_in_window else "outside_git_window",
                           "none_found_in_scanned_scope": not witnesses}
    if not commit_in_window:
        coverage["episode"]["complete"] = False
    if archive_coverage:
        archive_coverage["complete"] = all(item.get("complete", True)
                                           for item in archive_coverage.values())
        coverage["archive"] = archive_coverage
    if targeted_search is not None:
        targeted_search["complete"] = bool(targeted_search.get("complete", True))
        coverage["targeted_search"] = targeted_search
    coverage["reconciliation"] = {"complete": True, "comparisons": len(comparisons),
                                  "not_comparable": sum(item.get("relation") == "not_comparable"
                                                        for item in comparisons),
                                  "unsupported_claims": 0}
    if not witnesses:
        rows.append({"section": "gap", "area": "witness", "reason": "no_recording_witness_in_scanned_scope",
                     "sha": sha})
    partial = any(item.get("complete") is False for item in coverage.values())
    document = {"operation": "trace", "status": "partial" if partial else "ok",
                "anchor": {"kind": "commit", "sha": fact.get("sha"), "subject": fact.get("subject"),
                           "committed_at": fact.get("committed_at"), "basis": fact.get("basis")},
                "lanes": [{"lane": lane["lane"], "events": lane["events"],
                           "first_order": lane["first_order"], "last_order": lane["last_order"],
                           "lane_role": "commit_witness"} for lane in lanes_data],
                "dimensions": _package_dimensions(dimensions,
                                                  "commit fact plus separate witness lanes; related context is not contribution proof"),
                "reconciliation": {"checkpoints": [], "checkpoints_omitted": 0,
                                   "comparisons": [{key: row.get(key) for key in
                                                    ("relation", "reason", "dimension", "checkpoint_id",
                                                     "claim", "observation_value", "observation_order",
                                                     "boundary_order")} for row in comparisons[:6]],
                                   "comparisons_omitted": max(0, len(comparisons) - 6),
                                   "meaning": "witness-lane claims and gaps; related context is not a task verdict"},
                "results": rows, "coverage": coverage,
                "scope": {"repo": store.root, "retention": "transient",
                          "ordering": "witness lanes stay separate; path-overlap context is labeled",
                          "meaning": "witness presence proves a recorded commit result, not authorship of every change"},
                "next": _unique(deepen)[:MAX_DEEPEN] + _unique(related_widen + widen)[:MAX_WIDEN],
                "next_omitted": {
                    "deepen": max(deepen_omitted, len(_unique(deepen)) - MAX_DEEPEN),
                    "widen": max(widen_omitted, len(_unique(related_widen + widen)) - MAX_WIDEN)}}
    return document, digest([rows, dimensions, coverage])
