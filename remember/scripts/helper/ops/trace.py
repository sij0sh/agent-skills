"""Branch-aware trace episodes over shared recording, operation, checkpoint and Git facts.

A trace answers: what was requested, what was attempted, what was observed, what a
summary claimed and which evidence its coverage did not include. It does not decide
that a task is complete, and it never lets one branch borrow another branch's
request, result or state. All projections are invocation-local.
"""
import json
import re

from ..ingest import cite
from ..facts import episode_links
from ..core import continuations
from ..core.util import digest
from .trace_commit import _commit_changes, _commit_fact, _related, commit_trace  # noqa: F401
from .trace_episode import (  # noqa: F401
    _commit_rows,
    _conclusion_rows,
    _exchange,
    _find,
    _gap,
    _key,
    _lanes,
    _later_gap,
    _mid,
    _operation_rows,
    _order,
    _request,
    episode,
)

MAX_DEEPEN = 2
MAX_WIDEN = 3
MAX_RELATED = 5
MAX_LINKS = 8
SHA = re.compile(r"(?:git:)?[0-9a-fA-F]{40}")


def _trace_ref(base_argv, ref, purpose, effect="expansion"):
    argv = list(base_argv)
    value = json.dumps(ref, separators=(",", ":"))
    replaced = False
    for index in range(1, len(argv)):
        if not argv[index].startswith('-'):
            argv[index] = value
            replaced = True
            break
    if not replaced:
        argv.insert(1, value)
    argv = continuations.replace_option(argv, '--offset', None)
    return continuations.encode(argv, None, purpose, effect)


def _human_requests(recording):
    events = [event for event in recording["events"]
              if event.get("kind") == "user_message" and event.get("request_origin") == "human"
              and (event.get("text") or "").strip()]
    return sorted(events, key=_order)


def _deepen(base_argv, store, data):
    items, seen, omitted = [], set(), 0

    def add(ref, purpose):
        nonlocal omitted
        if not isinstance(ref, dict):
            return
        if len(items) >= MAX_DEEPEN:
            omitted += 1
            return
        identity = _key(ref)
        if identity in seen:
            return
        seen.add(identity)
        argv = ['show', json.dumps(ref, separators=(",", ":")), '--repo', store.root,
                '--cache', str(store.path.parent)]
        items.append(continuations.encode(argv, None, purpose, "expansion"))

    if data["request"] is not None:
        add(data["request"].get("ref"), "Re-read the recorded human request")
    for row in data["rows"]:
        if row.get("section") == "operation":
            add(row.get("call_ref"), "Expand the tool call and its submitted arguments")
            add(row.get("result_ref"), "Expand the recorded tool result")
    for checkpoint in data["checkpoints"]:
        add(checkpoint.get("publication_ref"), "Re-read the original checkpoint claim")
        add(checkpoint.get("boundary_ref"), "Expand the resolved coverage boundary")
    if data["witnesses"]:
        sha = next((w.get("sha") for w in data["witnesses"] if w.get("sha")), None)
        if sha:
            if len(items) < MAX_DEEPEN:
                argv = ['show', sha, '--repo', store.root, '--cache', str(store.path.parent)]
                items.append(continuations.encode(argv, None, "Read the committed diff", "expansion"))
            else:
                omitted += 1
    return items, omitted


def _widen(base_argv, recording, data, extra=()):
    items, seen, omitted = [], set(), 0

    def add(ref, purpose):
        nonlocal omitted
        if not isinstance(ref, dict):
            return
        if len(items) >= MAX_WIDEN:
            omitted += 1
            return
        identity = _key(ref)
        if identity in seen:
            return
        seen.add(identity)
        items.append(_trace_ref(base_argv, ref, purpose))

    request = data["request"]
    if request is not None:
        requests = _human_requests(recording)
        at = next((index for index, event in enumerate(requests) if event is request), None)
        if at is not None:
            if at:
                add(requests[at - 1].get("ref"), "Trace the previous human exchange in this recording")
            if at + 1 < len(requests):
                add(requests[at + 1].get("ref"), "Trace the next human exchange in this recording")
    for lane in data["lanes"]:
        if lane.get("lane_role") == "fork":
            add(lane.get("ref"), "Trace a separate fork lane under the same request")
    for checkpoint in data["checkpoints"]:
        for ref in checkpoint.get("coverage_gap", {}).get("refs") or []:
            add(ref, "Trace evidence after this checkpoint's coverage boundary")
    for ref, purpose in extra:
        add(ref, purpose)
    return items, omitted


def _compact(value):
    """Drop empty counters only; completeness and nonzero evidence stay visible."""
    if isinstance(value, dict):
        found = {}
        for key, item in value.items():
            if key in ("complete", "state", "error", "scope", "source", "meaning"):
                found[key] = item
                continue
            if item in (0, None, [], {}, ""):
                continue
            found[key] = _compact(item)
        return found
    if isinstance(value, list):
        return [_compact(item) for item in value]
    return value


def _package_dimensions(dimensions, scope_note):
    return {"scope": scope_note, **dimensions}


def _reconciliation_summary(data):
    """Small, page-independent view of checkpoint coverage and defensible comparisons."""
    checkpoints = []
    prepared = {row.get("checkpoint_id"): row for row in data["rows"]
                if row.get("section") == "checkpoint"}
    for checkpoint in data["checkpoints"]:
        row = prepared.get(checkpoint.get("checkpoint_id"), {})
        gap, later = row.get("coverage_gap") or {}, row.get("publication_gap") or {}
        checkpoints.append({"checkpoint_id": checkpoint.get("checkpoint_id"),
                            "publication_event_id": checkpoint.get("publication_event_id"),
                            "lane": checkpoint.get("lane"), "order": checkpoint.get("order"),
                            "boundary_status": checkpoint.get("boundary_status"),
                            "boundary_order": checkpoint.get("boundary_order"),
                            "coverage_gap": {"status": gap.get("status"), "messages": gap.get("messages"),
                                             "operations": gap.get("operations"),
                                             "commits": [item.get("sha") or item.get("recorded_sha")
                                                         for item in gap.get("commits") or []]},
                            "publication_gap": {"status": later.get("status"),
                                                "messages": later.get("messages"),
                                                "operations": later.get("operations")}})
    comparisons = [{"relation": row.get("relation"), "reason": row.get("reason"),
                    "dimension": row.get("dimension"), "checkpoint_id": row.get("checkpoint_id"),
                    "claim": row.get("claim"), "observation_value": row.get("observation_value"),
                    "observation_order": row.get("observation_order"),
                    "boundary_order": row.get("boundary_order")}
                   for row in data["comparisons"]]
    return {"checkpoints": checkpoints[:6], "checkpoints_omitted": max(0, len(checkpoints) - 6),
            "comparisons": comparisons[:6], "comparisons_omitted": max(0, len(comparisons) - 6),
            "meaning": "checkpoint claims and gaps; comparisons are scope-checked, never latest-wins"}


def event_trace(args, store, providers, deadline, base_argv):
    """Trace one event/citation ref; its own recording is read first."""
    ref = cite.ref_argument(args.ref, getattr(args, "max_record_bytes", 2 * 1024 * 1024))
    if (not isinstance(ref.get("file"), str) or not ref["file"]
            or not isinstance(ref.get("sha256"), str) or not ref["sha256"]
            or not isinstance(ref.get("item", 0), int) or ref.get("item", 0) < 0):
        raise ValueError("Valid event refs need a file, sha256 and a nonnegative integer item")
    providers.recording_files = [ref["file"]]
    providers.load({"recordings", "operations", "checkpoints", "commit_links"})
    recording = next((item for item in providers.recordings
                      if item.get("file") == ref["file"]), None)
    if recording is None:
        raise ValueError("Referenced recording not found within scan bounds")
    target = _find(recording, ref)
    if target is None:
        raise ValueError("Referenced event not found within scan bounds")
    if target["ref"]["sha256"] != ref["sha256"]:
        raise ValueError("Source changed at this ref; search again")
    data = episode(recording, target, providers.tables.get("operations", []),
                   providers.tables.get("checkpoints", []), providers.tables.get("commit_links", []))
    coverage = {name: _compact({key: value for key, value in item.items() if key != "gaps"})
                for name, item in providers.coverage.items()}
    coverage.update(_compact(data["coverage"]))
    links, link_refs = _link_rows(providers, recording, data["request"])
    data["rows"] = data["rows"] + links
    coverage["episodes"] = _compact({k: v for k, v in providers.coverage.get("episodes", {}).items()})
    deepen, deepen_omitted = _deepen(base_argv, store, data)
    widen, widen_omitted = _widen(base_argv, recording, data, link_refs)
    deepen_items, widen_items = _unique(deepen), _unique(widen)
    partial = any(item.get("complete") is False for item in coverage.values())
    document = {"operation": "trace", "status": "partial" if partial else "ok",
                "anchor": {"kind": "event", "recording_id": recording.get("file"),
                           "event_id": target.get("event_id"), "ref": target.get("ref"),
                           "session": recording.get("session"), "harness": recording.get("harness")},
                "lanes": [{"lane": lane["lane"], "lane_role": lane["lane_role"],
                           "events": lane["events"], "first_order": lane["first_order"],
                           "last_order": lane["last_order"]} for lane in data["lanes"]],
                "dimensions": _package_dimensions(data["dimensions"],
                                                  "one anchor exchange; lane/branch-scoped evidence"),
                "reconciliation": _reconciliation_summary(data),
                "results": data["rows"], "coverage": coverage,
                "scope": {"repo": store.root, "retention": "transient", "frontier": data["frontier"],
                          "ordering": "physical order inside each branch lane; lanes are not merged",
                          "meaning": "evidence and claims, not a verified task verdict"},
                "next": deepen_items[:MAX_DEEPEN] + widen_items[:MAX_WIDEN],
                "next_omitted": {"deepen": max(deepen_omitted, len(deepen_items) - MAX_DEEPEN),
                                 "widen": max(widen_omitted, len(widen_items) - MAX_WIDEN)}}
    return document, digest([data["rows"], data["dimensions"], coverage])


def _link_rows(providers, recording, request):
    """(section "link" rows, widen refs) for the anchor request's episode (D141).

    Chronological where ordering is known; links with unknown ordering follow, flagged."""
    if request is None:
        return [], []
    providers.load({"episodes"})
    lookup = providers.episodes
    episode_id = episode_links.episode_for(lookup, recording.get("file"), request.get("ref"))
    if episode_id is None:
        return [], []
    rows, extra = [], []
    for link in providers.tables.get("episode_links", []):
        if episode_id not in (link["source"], link["target"]):
            continue
        later = link["source"] == episode_id
        other_id = link["target"] if later else link["source"]
        other = lookup["by_id"].get(other_id)
        ref = other.request["ref"] if other is not None else None
        if other_id == episode_id:
            ref = None
        rows.append({"section": "link", "episode_id": episode_id, "relation": link["relation"],
                     "strength": link["strength"], "basis": link["basis"], "matched": link["matched"],
                     "direction": "later" if later else "earlier", "target_episode": other_id,
                     "target": ref, "timestamp": other.request.get("timestamp") if other is not None else None,
                     "ordering_basis": link["ordering_basis"], "response": link["response"],
                     "alternatives": link["alternatives"], "evidence_refs": link["evidence_refs"],
                     "meaning": "candidate relation via shared features; not causal proof"})
    rows.sort(key=lambda r: (r["ordering_basis"] == "unknown", r["timestamp"] or ""))
    for row in rows:
        if row["ordering_basis"] == "unknown":
            row["ordering_unknown"] = True
        if isinstance(row["target"], dict):
            extra.append((row["target"], f"Trace the {row['relation'].replace('_', ' ')} episode"))
    return rows[:MAX_LINKS], extra


def _unique(items):
    found, seen = [], set()
    for item in items:
        ref = item.get("ref") if isinstance(item, dict) else None
        if ref in seen:
            continue
        seen.add(ref)
        found.append(item)
    return found


def build(args, store, providers, deadline, base_argv):
    """(document, signature) for one trace invocation."""
    if isinstance(args.ref, str) and SHA.fullmatch(args.ref.strip()):
        args.ref = args.ref.strip()
        return commit_trace(args, store, providers, deadline, base_argv)
    return event_trace(args, store, providers, deadline, base_argv)
