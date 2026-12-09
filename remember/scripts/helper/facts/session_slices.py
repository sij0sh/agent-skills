"""Transient `session_slices`: each leaf chain of a recording cut at its compactions.

A slice is a fixed span, never a scored cut point:

- no compaction: root .. leaf
- compactions c1..cN: root .. parent(c1), c1 .. parent(c2), ..., cN .. leaf

The leaf is wherever the recording stops, so an aborted session ends at its last recorded
entry (`end_kind = aborted` when that entry is not a protocol-valid cut). Chains follow
`lineage` parents, stitched across a harness's compaction restart through
`logical_parent_id`. Sibling /tree branches each get their own chain; a span shared by
several chains (a compacted segment before the branch point, or entries a fork copied
into a later recording) is emitted once per independent session, and a slice whose span
is wholly inside a longer slice from the same start is dropped.
"""
import hashlib
import os
import time

BYTES_PER_TOKEN = 3.6
CLOSED_IDLE_SECONDS = 3600  # a recording untouched this long is finished
CONVERSATION_ROLES = {"user", "assistant"}
GRAIN = "one compaction-bounded span of one leaf chain; members via lineage USING(recording_id)"
COLUMNS = {
    "slice_id": "TEXT", "recording_id": "TEXT", "session": "TEXT", "independent_session": "TEXT",
    "harness": "TEXT", "leaf_entry_id": "TEXT", "index": "INTEGER",
    "start_entry_id": "TEXT", "end_entry_id": "TEXT", "start_kind": "TEXT", "end_kind": "TEXT",
    "start_order": "INTEGER", "end_order": "INTEGER", "start_timestamp": "TEXT", "end_timestamp": "TEXT",
    "lane": "TEXT", "entries": "INTEGER", "bytes": "INTEGER", "est_tokens": "INTEGER",
    "ancestry_basis": "TEXT", "closed": "INTEGER",
}


def slice_id(independent, start, end):
    return "slice:" + hashlib.sha1(f"{independent}\x00{start}\x00{end}".encode()).hexdigest()[:12]


def _up(by_id, entry):
    row = by_id[entry]
    parent = row.get("parent_id")
    if parent is None and row.get("is_compaction"):
        parent = row.get("logical_parent_id")  # the chain restarted at the compaction
    return parent if parent in by_id else None


def chain(by_id, leaf):
    """Entry ids root..leaf (stitched across compaction restarts)."""
    out, seen, current = [], set(), leaf
    while current is not None and current not in seen:
        seen.add(current)
        out.append(current)
        current = _up(by_id, current)
    out.reverse()
    return out


def _end_kind(row, aborted_after=()):
    if row["entry_id"] in aborted_after:
        return "aborted"
    if row.get("cut_kind") in ("clean_stop", "tool_turn_end"):
        return row["cut_kind"]
    return "aborted"


def _idle(recording_id, now):
    try:
        return now - os.stat(recording_id).st_mtime >= CLOSED_IDLE_SECONDS
    except OSError:
        return True  # not a file (or gone): nothing more will be appended


def is_closed(recording_id, last_slice, now=None):
    """True when a slice span is immutable (compaction-ended, or recording idle/missing)."""
    if not last_slice:
        return True
    return _idle(recording_id, time.time() if now is None else now)


def spans(rows):
    """([(leaf, [[entry ids of one slice], ...])], rows by entry, aborted_after) for one recording."""
    by_id = {row["entry_id"]: row for row in rows if row.get("ancestry_status") == "complete"}
    if not by_id and rows:
        # Recover truncated/crashed recordings whose root parent is missing by walking non-cycle entries.
        by_id = {row["entry_id"]: row for row in rows if row.get("ancestry_status") != "cycle"}
    aborted_after = set()
    for row in rows:
        if row["entry_id"] not in by_id:
            parent = row.get("parent_id") or row.get("logical_parent_id")
            if parent in by_id:
                aborted_after.add(parent)
    children = {}
    for entry in by_id:
        parent = _up(by_id, entry)
        if parent is not None:
            children.setdefault(parent, []).append(entry)
    out = []
    for leaf in sorted((e for e in by_id if e not in children), key=lambda e: (by_id[e].get("order") or 0, e)):
        if _side_record(by_id, children, leaf):
            continue
        entries = chain(by_id, leaf)
        if not any(by_id[e].get("role") in CONVERSATION_ROLES for e in entries):
            continue  # a session header or other metadata-only record is not a conversation
        cuts = [i for i, e in enumerate(entries) if i and by_id[e].get("is_compaction")]
        bounds = [0, *cuts, len(entries)]
        parts = [_trim(by_id, entries[a:b]) for a, b in zip(bounds, bounds[1:])]
        out.append((leaf, [part for part in parts if part]))
    return out, by_id, aborted_after


def _side_record(by_id, children, leaf):
    """A tool result recorded beside a sibling that carries the conversation on (parallel tool calls).

    Claude Code splits one assistant message into chained records (thinking -> call A -> call B)
    and hangs each result off its own call, so the fork can sit on any assistant record above."""
    if not by_id[leaf].get("tool_results"):
        return False
    current = _up(by_id, leaf)
    while current is not None and by_id[current].get("role") == "assistant":
        if len(children.get(current, ())) > 1:
            return True
        current = _up(by_id, current)
    return False


def _trim(by_id, entries):
    """Drop trailing records with no role (system/metadata after the last turn); keep a compaction start."""
    end = len(entries)
    while end > 1 and by_id[entries[end - 1]].get("role") is None:
        end -= 1
    return entries[:end]


def build(lineage_rows, sessions, now=None):
    """(rows, members {slice_id: [entry ids]}, coverage)."""
    now = time.time() if now is None else now
    meta = {row["recording_id"]: row for row in sessions}
    by_recording = {}
    for row in lineage_rows:
        by_recording.setdefault(row["recording_id"], []).append(row)
    # Earliest recording first so a fork copy never displaces the original span.
    order = sorted(by_recording, key=lambda r: ((meta.get(r) or {}).get("started_at") or "~", r))
    rows, members, seen = [], {}, set()
    for rec in order:
        info = meta.get(rec) or {}
        independent = info.get("independent_session") or info.get("session") or rec
        idle = _idle(rec, now)
        leaves, by_id, aborted_after = spans(by_recording[rec])
        for leaf, parts in leaves:
            for index, entries in enumerate(parts):
                start, end = by_id[entries[0]], by_id[entries[-1]]
                sid = slice_id(independent, entries[0], entries[-1])
                if sid in seen:
                    continue
                seen.add(sid)
                last = index == len(parts) - 1
                size = sum(by_id[e].get("record_bytes") or 0 for e in entries)
                rows.append({
                    "slice_id": sid, "recording_id": rec, "session": info.get("session"),
                    "independent_session": independent, "harness": info.get("harness"),
                    "leaf_entry_id": leaf, "index": index,
                    "start_entry_id": entries[0], "end_entry_id": entries[-1],
                    "start_kind": "compaction" if start.get("is_compaction") else "root",
                    "end_kind": _end_kind(end, aborted_after) if last else "compaction",
                    "start_order": start.get("order"), "end_order": end.get("order"),
                    "start_timestamp": start.get("timestamp"), "end_timestamp": end.get("timestamp"),
                    "lane": end.get("lane"), "entries": len(entries), "bytes": size,
                    "est_tokens": int(size / BYTES_PER_TOKEN), "ancestry_basis": end.get("ancestry_basis"),
                    "closed": 1 if (not last or idle) else 0,
                })
                members[sid] = entries
    rows, dropped = _drop_subsumed(rows, members)
    for sid in dropped:
        members.pop(sid, None)
    coverage = {"recordings": len(by_recording), "slices": len(rows), "subsumed": len(dropped),
                "compaction_bounded": sum(r["end_kind"] == "compaction" for r in rows), "complete": True}
    return rows, members, coverage


def _drop_subsumed(rows, members):
    """Drop a slice whose span lies inside a longer slice of the same independent session and start."""
    groups = {}
    for row in rows:
        groups.setdefault((row["independent_session"], row["start_entry_id"]), []).append(row)
    dropped = set()
    for group in groups.values():
        if len(group) < 2:
            continue
        sets = {row["slice_id"]: set(members[row["slice_id"]]) for row in group}
        for row in group:
            mine = sets[row["slice_id"]]
            if any(other["slice_id"] != row["slice_id"] and other["slice_id"] not in dropped
                   and len(sets[other["slice_id"]]) > len(mine) and row["end_entry_id"] in sets[other["slice_id"]]
                   for other in group):
                dropped.add(row["slice_id"])
    return [row for row in rows if row["slice_id"] not in dropped], dropped


def ancestors(by_id, entry):
    """Every entry on root..entry, as a set (for Git anchors and dirty paths at the slice end)."""
    return set(chain(by_id, entry))
