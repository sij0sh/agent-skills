"""Episode extraction and branch-lane projection for ``trace``."""
from ..facts import message_segments, reconciliation
from ..ingest import cite
from ..ingest.reader import message_graph


def _key(ref):
    return (ref.get("offset"), ref.get("item", 0)) if isinstance(ref, dict) else None


def _find(recording, ref):
    wanted = _key(ref)
    if not wanted or not recording:
        return None
    return next((event for event in recording["events"]
                 if (event["ref"]["offset"], event["ref"].get("item", 0)) == wanted), None)


def _mid(event):
    return event.get("message_id") or event.get("external_message_id") or \
        f"{event['ref']['offset']}:{event['ref'].get('item', 0)}"


def _order(event):
    return event.get("order") or 0


def _request(target, recording, graph):
    """(request event, basis) for the anchor; unsupported lineage is explicitly unassigned."""
    if target.get("kind") == "user_message":
        if target.get("request_origin") == "human":
            return target, "self"
        return target, "self_" + (target.get("request_origin") or "unknown")
    chosen = _find(recording, target.get("request_ref"))
    if chosen is None or chosen.get("kind") != "user_message":
        return None, "unresolved"
    basis = target.get("request_basis") or "recorded_ancestry"
    if basis not in ("recorded_ancestry", "recorded_turn"):
        return None, f"unresolved_{basis}"
    ancestor, status = graph["is_ancestor"](_mid(chosen), _mid(target))
    if status in ("missing", "cycle", "ambiguous"):
        return None, f"unresolved_ancestry_{status}"
    if not ancestor and chosen is not target:
        return None, "request_not_ancestor"
    return chosen, basis


def _exchange(recording, target, request, graph):
    """Events in the anchor's exchange, or an explicitly unassigned ancestry fragment."""
    events = recording["events"]
    if request is not None:
        wanted = _key(request.get("ref"))
        selected = [event for event in events if _key(event.get("request_ref")) == wanted]
        if not any(event is request for event in selected):
            selected.append(request)
        return selected, "human_exchange" if request.get("request_origin") == "human" else "delegated_exchange"
    target_id = _mid(target)
    ancestors = set(graph["chain"](target_id)[0])
    selected, seen = [], set()
    for event in events:
        message = _mid(event)
        if message == target_id or message in ancestors or target_id in graph["chain"](message)[0]:
            identity = (event["ref"]["offset"], event["ref"].get("item", 0))
            if identity not in seen:
                seen.add(identity)
                selected.append(event)
    return selected, "unassigned_fragment"


def _lanes(selected, request, graph):
    groups = {}
    for event in selected:
        groups.setdefault(event.get("branch") or _mid(event), []).append(event)
    request_mid = _mid(request) if request else None
    lanes = []
    for lane, group in groups.items():
        group.sort(key=lambda event: (_order(event), event["ref"].get("item", 0)))
        parent, parent_status = graph["parent"](_mid(group[0]))
        if request_mid and lane == request_mid:
            role = "request"
        elif parent_status == "ok" and request_mid and parent == request_mid:
            role = "agent_candidate"
        elif parent_status == "ok" and parent:
            role = "fork"
        else:
            role = "branch"
        lanes.append({"lane": lane, "lane_role": role, "events": len(group),
                      "first_order": _order(group[0]), "last_order": _order(group[-1]),
                      "ref": group[0]["ref"],
                      "request_ref": next((event.get("request_ref") for event in group
                                           if event.get("request_ref")), None),
                      "events_by_id": group})
    lanes.sort(key=lambda item: (item["first_order"], item["lane"]))
    # Parallel assistants can both hang directly under one request; the first recorded
    # one is the main agent lane, later siblings are forks rather than merged agents.
    main_agent = next((lane for lane in lanes if lane["lane_role"] == "agent_candidate"), None)
    for lane in lanes:
        if lane["lane_role"] == "agent_candidate":
            lane["lane_role"] = "agent" if lane is main_agent else "fork"
    return lanes


def _gap(recording, checkpoint, graph, witnesses=()):
    """Covered-boundary to publication interval on the publication's supported branch."""
    publication = next((event for event in recording["events"]
                        if event.get("event_id") == checkpoint.get("publication_event_id")), None)
    if publication is None:
        return {"status": "publication_not_found", "messages": None, "operations": None, "refs": []}
    if checkpoint.get("boundary_status") != "resolved" or checkpoint.get("boundary_order") is None:
        return {"status": checkpoint.get("boundary_status") or "unresolved", "messages": None,
                "operations": None, "refs": []}
    chain, status = graph["chain"](_mid(publication))
    if status in ("missing", "cycle", "ambiguous"):
        return {"status": f"unresolved_ancestry_{status}", "messages": None, "operations": None, "refs": []}
    coverage_end = checkpoint.get("coverage_end_id")
    if coverage_end not in chain:
        return {"status": "boundary_not_on_publication_branch", "messages": None, "operations": None, "refs": []}
    path = set(chain) | {_mid(publication)}
    path_branches = {event.get("branch") for event in recording["events"] if _mid(event) in path}
    lower, upper = checkpoint["boundary_order"], checkpoint.get("order") or 0
    events = [event for event in recording["events"]
              if _mid(event) in path and lower < _order(event) < upper]
    messages = {_mid(event) for event in events}
    operations = {event.get("event_id") for event in events
                  if event.get("kind") in ("tool_call", "command", "file_read", "file_edit")}
    commits = [{"witness_id": item.get("witness_id"), "sha": item.get("sha"),
                "recorded_sha": item.get("recorded_sha"), "confidence": item.get("confidence"),
                "failed": item.get("failed"), "branch": item.get("branch"),
                "order": item.get("order")}
               for item in witnesses
               if item.get("order") is not None and lower < item["order"] < upper
               and item.get("branch") in path_branches
               and (item.get("sha") or item.get("confidence") == "recorded")]
    return {"status": "observed", "messages": len(messages), "operations": len(operations),
            "refs": [event["ref"] for event in events[:2]], "commits": commits[:4],
            "lower_order": lower, "upper_order": upper}


def _later_gap(selected, checkpoint):
    if checkpoint.get("boundary_status") != "resolved":
        return {"status": "unresolved_boundary", "messages": None, "operations": None, "refs": []}
    lane, after = checkpoint.get("lane"), checkpoint.get("order") or 0
    events = [event for event in selected if event.get("lane") == lane and _order(event) > after]
    messages = {_mid(event) for event in events}
    operations = {event.get("event_id") for event in events
                  if event.get("kind") in ("tool_call", "command", "file_read", "file_edit")}
    return {"status": "observed", "messages": len(messages), "operations": len(operations),
            "refs": [event["ref"] for event in events[:2]]}


def _operation_rows(operations, witnesses, by_ref=None):
    from .investigate import _failure_excerpt
    by_operation, by_witness = {}, {}
    for row in operations:
        by_operation.setdefault(row.get("operation_id"), []).append(row)
    for witness in witnesses:
        by_witness.setdefault(witness.get("operation_id"), []).append(witness)
    rows = []
    for operation_id, group in by_operation.items():
        base = group[0]
        paths, locations = [], []
        for item in group:
            if item.get("path") and item["path"] not in paths:
                paths.append(item["path"])
                locations.append(item.get("path_location"))
        unique = {}
        for witness in by_witness.get(operation_id, []):
            unique[witness.get("witness_id")] = witness
        reason = None
        if base.get("outcome") == "failed" and by_ref:
            result_ev = by_ref.get(_key(base.get("result_ref")))
            if result_ev:
                detail = message_segments.visible(result_ev.get("text") or "")
                if detail:
                    reason = _failure_excerpt(detail)
        row = {"section": "operation", "operation_id": operation_id,
               "lane": base.get("lane"), "branch": base.get("branch"), "order": base.get("order"),
               "timestamp": base.get("timestamp"), "tool": base.get("tool"),
               "action": base.get("action"), "pairing": base.get("pairing"),
               "outcome": base.get("outcome"), "interpretation": base.get("interpretation"),
               "basis": base.get("basis"), "ref": base.get("call_ref") or base.get("result_ref"),
               "paths": paths[:8],
               "path_locations": locations[:8], "command": (base.get("command") or "")[:300] or None,
               "call_ref": base.get("call_ref"),
               "result_ref": base.get("result_ref"),
               "commits": [{"witness_id": w.get("witness_id"), "sha": w.get("sha"),
                            "recorded_sha": w.get("recorded_sha"), "basis": w.get("basis"),
                            "confidence": w.get("confidence"), "resolution": w.get("resolution"),
                            "failed": w.get("failed"), "subject": w.get("subject")}
                           for w in unique.values()]}
        if reason:
            row["reason"] = reason
        rows.append(row)
    rows.sort(key=lambda row: (row.get("order") or 0, row.get("operation_id") or ""))
    return rows


def _conclusion_rows(selected):
    """Compact assistant findings and final conclusion for the traced exchange."""
    from .investigate import FINDING, clip_span
    assistants = [e for e in sorted(selected, key=lambda ev: (_order(ev), ev["ref"].get("item", 0)))
                  if e.get("kind") == "assistant_message" and len(message_segments.prose(e)) >= 20]
    if not assistants:
        return []
    picked = []
    seen = set()
    for ev in reversed(assistants):
        spans = message_segments.prose_spans(ev)
        for _, raw in spans:
            m = FINDING.search(raw)
            if m:
                text, _, _ = clip_span(raw, m)
                picked.append((ev, text))
                seen.add(_key(ev["ref"]))
                break
        if picked:
            break
    final = assistants[-1]
    if _key(final["ref"]) not in seen:
        picked.append((final, message_segments.prose(final)[:300]))
    picked.sort(key=lambda pair: (_order(pair[0]), pair[0]["ref"].get("item", 0)))
    return [{"section": "conclusion", "lane": ev.get("lane"), "branch": ev.get("branch"),
             "order": ev.get("order"), "text": text, "ref": ev.get("ref"),
             "cite": cite.token(ev["ref"])} for ev, text in picked]


def _commit_rows(witnesses):
    groups = {}
    for witness in witnesses:
        key = (witness.get("sha") or witness.get("recorded_sha") or witness.get("witness_id"),
               witness.get("confidence"), witness.get("failed"))
        groups.setdefault(key, []).append(witness)
    rows = []
    for (sha, confidence, failed), group in groups.items():
        first = group[0]
        rows.append({"section": "commit", "sha": sha, "recorded_sha": first.get("recorded_sha"),
                     "subject": first.get("subject"), "basis": first.get("basis"),
                     "confidence": confidence, "resolution": first.get("resolution"),
                     "failed": failed, "witnesses": len(group),
                     "recordings": sorted({w.get("recording_id") for w in group if w.get("recording_id")}),
                     "refs": [{"witness_id": w.get("witness_id"), "ref": w.get("ref")}
                              for w in group[:1]]})
    return rows


def episode(recording, target, operations, checkpoints, witnesses):
    """One anchor exchange with branch lanes, checkpoint coverage and dimension evidence."""
    graph = message_graph(recording["events"])
    request, request_basis = _request(target, recording, graph)
    selected, scope = _exchange(recording, target, request, graph)
    lanes = _lanes(selected, request, graph)
    selected_ids = {event.get("event_id") for event in selected}
    operations = [row for row in operations if row.get("recording_id") == recording.get("file")
                  and (row.get("call_event_id") in selected_ids or row.get("result_event_id") in selected_ids)]
    operation_ids = {row.get("operation_id") for row in operations}
    gap_witnesses = [row for row in witnesses if row.get("recording_id") == recording.get("file")]
    witnesses = [row for row in gap_witnesses
                 if row.get("operation_id") in operation_ids or row.get("event_id") in selected_ids]
    frontier = max((_order(event) for event in selected), default=0)
    request_lane = request.get("lane") if request else None
    checkpoints = [row for row in checkpoints if row.get("recording_id") == recording.get("file")
                   and (row.get("publication_event_id") in selected_ids
                        or row.get("boundary_event_id") in selected_ids
                        or (row.get("lane") == request_lane and (row.get("order") or 0) <= frontier))]
    observations = reconciliation.observations(request, operations, witnesses, checkpoints)
    claims = [claim for checkpoint in checkpoints for claim in reconciliation.claims_for(checkpoint)]
    comparisons = [item for checkpoint in checkpoints
                   for item in reconciliation.compare(checkpoint, reconciliation.claims_for(checkpoint), observations)]
    dimensions = reconciliation.summarize(observations, claims)
    by_ref = {_key(event.get("ref")): event for event in selected if isinstance(event.get("ref"), dict)}
    rows = []
    if request is not None:
        rows.append({"section": "request", "lane": request.get("lane"), "branch": request.get("branch"),
                     "order": request.get("order"), "origin": request.get("request_origin"),
                     "basis": request_basis, "text": message_segments.prose(request)[:500] or None,
                     "ref": request.get("ref"), "cite": cite.token(request["ref"])})
    rows += _conclusion_rows(selected)
    rows += _operation_rows(operations, witnesses, by_ref)
    checkpoint_rows = []
    for checkpoint in sorted(checkpoints, key=lambda row: (row.get("order") or 0, row.get("checkpoint_id") or "")):
        claim_rows = reconciliation.claims_for(checkpoint)
        data = {"section": "checkpoint", "checkpoint_id": checkpoint.get("checkpoint_id"),
                "publication_event_id": checkpoint.get("publication_event_id"),
                "lane": checkpoint.get("lane"), "branch": checkpoint.get("branch"),
                "order": checkpoint.get("order"), "timestamp": checkpoint.get("timestamp"),
                "boundary_status": checkpoint.get("boundary_status"),
                "coverage_end_id": checkpoint.get("coverage_end_id"),
                "boundary_order": checkpoint.get("boundary_order"),
                "boundary_items": checkpoint.get("boundary_items"),
                "version": checkpoint.get("version"), "publication_ref": checkpoint.get("publication_ref"),
                "boundary_ref": checkpoint.get("boundary_ref"),
                "coverage_context": checkpoint.get("publication_event_id") not in selected_ids,
                "claims": claim_rows[:8], "claims_omitted": max(0, len(claim_rows) - 8),
                "coverage_gap": _gap(recording, checkpoint, graph, gap_witnesses),
                "publication_gap": _later_gap(selected, checkpoint)}
        checkpoint_rows.append(data)
    rows += checkpoint_rows
    rows += comparisons
    rows += _commit_rows(witnesses)
    rows += observations
    lineage_gaps = []
    ambiguous = sum(bool(event.get("message_ambiguous")) for event in recording["events"])
    unknown_ancestry = sum(event.get("ancestry_status") in ("missing", "cycle")
                           for event in recording["events"])
    if ambiguous:
        lineage_gaps.append({"section": "gap", "area": "lineage", "reason": "ambiguous_message_ids",
                             "count": ambiguous})
    if unknown_ancestry:
        lineage_gaps.append({"section": "gap", "area": "lineage", "reason": "unresolved_ancestry",
                             "count": unknown_ancestry})
    if request is None:
        lineage_gaps.append({"section": "gap", "area": "request", "reason": request_basis, "count": 1})
    for checkpoint in checkpoints:
        if checkpoint.get("boundary_status") != "resolved":
            lineage_gaps.append({"section": "gap", "area": "checkpoint",
                                 "reason": f"boundary_{checkpoint.get('boundary_status')}",
                                 "ref": checkpoint.get("publication_ref")})
    rows += lineage_gaps
    used_operations = {row.get("operation_id"): row for row in operations}
    unknown_outcomes = {op_id for op_id, row in used_operations.items()
                        if row.get("outcome") not in ("succeeded", "failed")}
    unpaired = {op_id for op_id, row in used_operations.items() if row.get("pairing") != "paired"}
    unresolved_witnesses = [row for row in witnesses
                            if not row.get("failed") and not row.get("sha")]
    unresolved_checkpoints = [row for row in checkpoints if row.get("boundary_status") != "resolved"]
    coverage = {
        "request": {"basis": request_basis, "scope": scope, "resolved": request is not None},
        "lineage": {"scanned_events": len(recording["events"]), "selected_events": len(selected),
                    "lanes": len(lanes), "ambiguous_message_ids": ambiguous,
                    "unresolved_ancestry": unknown_ancestry,
                    "off_branch_boundaries": sum(row.get("boundary_status") == "off_branch"
                                                 for row in checkpoints)},
        "operations": {"complete": not unknown_outcomes and not unpaired,
                       "used": len(used_operations), "unknown_outcomes": len(unknown_outcomes),
                       "unpaired": len(unpaired), "source": "episode-scoped operation facts"},
        "links": {"complete": not unresolved_witnesses, "used": len(witnesses),
                  "unresolved": len(unresolved_witnesses), "source": "episode-scoped witnesses"},
        "checkpoints": {"complete": not unresolved_checkpoints, "used": len(checkpoints),
                        "unresolved_boundaries": len(unresolved_checkpoints),
                        "source": "episode-scoped checkpoint boundaries"},
        "reconciliation": {"complete": True, "comparisons": len(comparisons),
                           "not_comparable": sum(item.get("relation") == "not_comparable"
                                                 for item in comparisons),
                           "unsupported_claims": sum(1 for row in checkpoints
                                                     if row.get("interpretation") != "structured")},
    }
    coverage["episode"] = {"complete": all(coverage[key]["complete"] for key in
                                           ("operations", "links", "checkpoints", "reconciliation")),
                           "operations": len(used_operations), "witnesses": len(witnesses),
                           "checkpoints": len(checkpoints)}
    if coverage["reconciliation"]["unsupported_claims"]:
        coverage["reconciliation"]["complete"] = False
    return {"request": request, "request_basis": request_basis, "scope": scope, "selected": selected,
            "lanes": lanes, "operations": operations, "witnesses": witnesses, "checkpoints": checkpoints,
            "observations": observations, "claims": claims, "comparisons": comparisons,
            "dimensions": dimensions, "rows": rows, "frontier": frontier,
            "coverage": coverage, "graph": graph}
