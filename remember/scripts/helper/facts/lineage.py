"""Transient `lineage`: one row per raw recorded entry on its exact parent chain.

Built from the reader's `record_ancestry` (every readable record, including records that
emitted no event row) so a branch walk never relies on `events` alone. Each row carries
the root..entry totals a resume boundary needs: depth, cumulative bytes, open tool-call
balance and compactions crossed. `cut_kind` marks protocol-valid cut points:

- `clean_stop`: assistant turn that ended normally with no open tool call on its chain.
- `tool_turn_end`: tool result that closes the last open call (a resumer appends a stop turn).

`is_compaction` flags the compaction entry itself; `logical_parent_id` is the pre-compaction
entry a harness that restarts the chain at a compaction (Claude Code `logicalParentUuid`) names.
Recordings without recorded parent ids get a linear chain in event order (`ancestry_basis`).
"""

GRAIN = "one recorded entry on its parent chain; join events USING(recording_id, event_id)"
COLUMNS = {
    "recording_id": "TEXT", "entry_id": "TEXT", "parent_id": "TEXT", "event_id": "TEXT",
    "lane": "TEXT", "order": "INTEGER", "depth": "INTEGER", "record_bytes": "INTEGER",
    "cumulative_bytes": "INTEGER", "open_tool_calls": "INTEGER", "compactions": "INTEGER",
    "role": "TEXT", "stop_reason": "TEXT", "entry_type": "TEXT", "cut_kind": "TEXT",
    "is_compaction": "INTEGER", "logical_parent_id": "TEXT", "tool_results": "INTEGER",
    "ancestry_status": "TEXT", "ancestry_basis": "TEXT", "timestamp": "TEXT",
}
CLEAN_STOPS = {"stop", "end_turn", "stop_sequence"}
COMPACTION_TYPES = {"compaction", "compact_boundary", "compacted", "ContextCompaction", "compaction/summary"}


def ancestry(recording):
    """Message id -> parent over every readable record, plus event rows and record refs.

    The reader keeps a record-level index because a profile may emit no event for a
    record (an empty assistant error, for example); a branch position must still walk it.
    """
    by_id, record_refs = {}, {}
    for event in recording["events"]:
        identity = event.get("external_message_id")
        if identity:
            by_id.setdefault(identity, []).append(event)
    indexed = recording.get("record_ancestry") or {}
    if indexed:
        parent = {identity: item.get("parent") for identity, item in indexed.items()}
        record_refs = {identity: item.get("ref") for identity, item in indexed.items() if item.get("ref")}
        return parent, by_id, set(recording.get("record_conflicts") or ()), record_refs
    parent, conflicts = {}, set()
    for identity, events in by_id.items():
        recorded = {event.get("external_parent_id") for event in events}
        if len(recorded) > 1:
            conflicts.add(identity)
        else:
            parent[identity] = next(iter(recorded))
    return parent, by_id, conflicts, record_refs


def branch(leaf, parent, conflicts):
    """Recorded ancestry from root through leaf, or (None, reason) when it cannot be proven."""
    if not leaf:
        return None, "no_leaf"
    seen, order, current = set(), [], leaf
    while current is not None:
        if current in seen:
            return None, "cycle"
        if current in conflicts:
            return None, "ambiguous"
        if current not in parent:
            return None, "missing_ancestry"
        seen.add(current)
        order.append(current)
        current = parent[current]
    order.reverse()
    return order, "complete"


def _from_events(events):
    """Fallback entry facts when the profile records no ancestry fields."""
    role = next((e.get("role") for e in events if e.get("kind") in ("user_message", "assistant_message")), None)
    if role is None and any(e.get("kind") == "tool_result" for e in events):
        role = "tool"
    ref = (events[0].get("ref") or {}) if events else {}
    return {"bytes": ref.get("length"), "role": role, "stop_reason": None,
            "entry_type": events[0].get("native_type") if events else None,
            "tool_call_ids": [e["call_id"] for e in events if e.get("kind") == "tool_call" and e.get("call_id")],
            "tool_result_ids": [e["call_id"] for e in events if e.get("kind") == "tool_result" and e.get("call_id")]}


def _linear(recording):
    """Entry order and parents for a recording without recorded parent ids."""
    parent, entries, previous = {}, {}, None
    for event in recording["events"]:
        identity = event.get("external_message_id") or event.get("message_id") or event.get("event_id")
        if identity in entries:
            continue
        entries[identity] = None
        parent[identity] = previous
        previous = identity
    return parent


def is_compaction(info, events):
    """The entry is a compaction (Pi `compaction`, Claude Code `compact_boundary`, Codex `compacted`, DSH `compaction/summary`)."""
    return bool(info.get("entry_type") in COMPACTION_TYPES or info.get("entry_subtype") in COMPACTION_TYPES
                or any(e.get("native_subtype") in COMPACTION_TYPES or e.get("native_type") in COMPACTION_TYPES
                       or e.get("purpose") in ("compaction", "compaction_summary")
                       for e in events))


def _cut(info, events, open_calls):
    role, stop = info.get("role"), info.get("stop_reason")
    calls, results = info.get("tool_call_ids") or [], info.get("tool_result_ids") or []
    if role == "assistant" and not calls and open_calls == 0:
        if stop in CLEAN_STOPS:
            return "clean_stop"
        # Profiles without a stop reason: a text-only assistant entry closing every call.
        if stop is None and any(e.get("kind") == "assistant_message" for e in events):
            return "clean_stop"
    if results and open_calls == 0:
        return "tool_turn_end"
    return None


def rows_for(recording):
    """Lineage rows for one recording, in recorded order."""
    events = recording.get("events") or []
    recording_id = events[0].get("recording_id") if events else str(recording.get("file") or "")
    indexed = recording.get("record_ancestry") or {}
    by_id = {}
    for event in recording["events"]:
        identity = event.get("external_message_id") or (None if indexed else event.get("message_id") or event.get("event_id"))
        if identity:
            by_id.setdefault(identity, []).append(event)
    if indexed:
        parent, _, conflicts, _ = ancestry(recording)
        basis = "recorded"
    else:
        parent, conflicts, basis = _linear(recording), set(), "linear"
    infos = {}
    for identity in parent:
        events = by_id.get(identity, [])
        info = dict(indexed.get(identity) or {})
        if "role" not in info:
            fallback = _from_events(events)
            info = {**fallback, **{k: v for k, v in info.items() if v is not None}}
        infos[identity] = info
    done = {}

    def compute(identity):
        # Iterative root-first walk; memoized so every entry is computed once.
        stack, seen = [], set()
        current = identity
        while current is not None and current in parent and current not in done:
            if current in seen:
                for item in stack:
                    done[item] = {"status": "cycle"}
                return
            seen.add(current)
            stack.append(current)
            current = parent.get(current)
        for item in reversed(stack):
            up = parent.get(item)
            base = done.get(up) if up is not None else None
            info, events = infos.get(item, {}), by_id.get(item, [])
            if item in conflicts:
                status = "conflict"
            elif up is not None and up not in parent:
                status = "missing_ancestry"
            elif base is not None and base.get("status") != "complete":
                status = base.get("status") or "missing_ancestry"
            else:
                status = "complete"
            base = base or {}
            first = events[0] if events else {}
            size = info.get("bytes") or 0
            prior = base.get("open") or 0
            if info.get("role") == "user" and not info.get("tool_result_ids"):
                prior = 0  # a new human prompt abandons calls that never got a recorded result
            if (info.get("role") == "assistant" and info.get("stop_reason") in CLEAN_STOPS
                    and not info.get("tool_call_ids")):
                # The harness declared the turn finished; a parallel result recorded on a
                # sibling record (Claude Code) is not on this chain but was delivered.
                prior = 0
            open_calls = max(0, prior + len(info.get("tool_call_ids") or []) - len(info.get("tool_result_ids") or []))
            compaction = is_compaction(info, events)
            done[item] = {
                "status": status, "depth": (base.get("depth", -1) + 1), "compaction": compaction,
                "bytes": (base.get("bytes") or 0) + size, "open": open_calls,
                "compactions": (base.get("compactions") or 0) + (1 if compaction else 0),
                "lane": first.get("lane") or base.get("lane"),
                "order": first.get("order") if first.get("order") is not None else base.get("order"),
                "timestamp": first.get("timestamp") or base.get("timestamp"),
                "event_id": first.get("event_id"), "size": size, "events": events,
            }

    rows = []
    for identity in parent:
        if identity not in done:
            compute(identity)
        state, info = done[identity], infos.get(identity, {})
        if state.get("status") == "cycle":
            rows.append({"recording_id": recording_id, "entry_id": identity, "parent_id": parent.get(identity),
                         "ancestry_status": "cycle", "ancestry_basis": basis, "role": info.get("role"),
                         "entry_type": info.get("entry_type")})
            continue
        rows.append({
            "recording_id": recording_id, "entry_id": identity, "parent_id": parent.get(identity),
            "event_id": state["event_id"], "lane": state["lane"], "order": state["order"],
            "depth": state["depth"], "record_bytes": state["size"], "cumulative_bytes": state["bytes"],
            "open_tool_calls": state["open"], "compactions": state["compactions"],
            "role": info.get("role"), "stop_reason": info.get("stop_reason"), "entry_type": info.get("entry_type"),
            "cut_kind": _cut(info, state["events"], state["open"]) if state["status"] == "complete" else None,
            "ancestry_status": state["status"], "ancestry_basis": basis, "timestamp": state["timestamp"],
            "is_compaction": 1 if state["compaction"] else 0, "logical_parent_id": info.get("logical_parent"),
            "tool_results": len(info.get("tool_result_ids") or ()),
        })
    return rows


def build(recordings):
    rows, coverage = [], {"recordings": 0, "recorded": 0, "linear": 0, "incomplete_entries": 0}
    for recording in recordings:
        found = rows_for(recording)
        rows.extend(found)
        coverage["recordings"] += 1
        coverage["recorded" if recording.get("record_ancestry") else "linear"] += 1
        coverage["incomplete_entries"] += sum(row.get("ancestry_status") != "complete" for row in found)
    coverage["complete"] = coverage["incomplete_entries"] == 0
    return rows, coverage
