"""Bounded JSONL scan: profiles produce events; bytes stay in the source."""
import hashlib
import json
import re
from pathlib import Path

from . import antigravity
from .profiles import PROFILES, detected, field, first, interpret, matches, pointer, recorded_root, resolve_path, stamp
from ..core.util import content_text
from .records import records, safe_ref
from .reader_link import dedup_events, link_events


def _match_at(text, needle):
    if not text or not needle:
        return None
    try:
        found = re.search(re.escape(needle), str(text), re.IGNORECASE)
        return found.start() if found else None
    except re.error:
        return None


def ancestry_fields(spec, record, ref):
    """Cut-point facts for one raw record: byte size, role, stop reason, tool-call pair ids.

    `spec` is the profile's `correlation.ancestry_fields`: scalar fields are pointer lists; id
    lists are `{items, when, id}` (collect `id` from each item under `items` matching `when`)."""
    out = {"bytes": ref.get("length")}
    for name, item in (spec or {}).items():
        if isinstance(item, dict):
            items = pointer(record, item.get("items", ""))
            found = []
            for entry in items if isinstance(items, list) else [items] if items is not None else []:
                if isinstance(entry, str) and not item.get("id"):
                    value = entry
                elif isinstance(entry, dict) and matches(item.get("when", []), entry, record):
                    value = pointer(entry, item.get("id", ""))
                else:
                    continue
                if isinstance(value, str) and value:
                    found.append(value)
            out[name] = found
        else:
            value = first(item, record)
            out[name] = value if value is None or isinstance(value, (str, int, float, bool)) else None
    return out


def _native(record, key):
    if not isinstance(record, dict):
        return "unknown" if key == "type" else None
    payload = record.get("payload")
    return record.get(key) or (payload.get(key) if isinstance(payload, dict) else None) or ("unknown" if key == "type" else None)


def _plain(value):
    if isinstance(value, str):
        return value
    if isinstance(value, list):
        text = content_text(value)
        if text:
            return text
        return "\n".join(str(x.get("text")) if isinstance(x, dict) and isinstance(x.get("text"), str)
                          else _plain(x) for x in value if x is not None)
    if isinstance(value, dict):
        return json.dumps(value, ensure_ascii=True)
    return "" if value is None else str(value)


def _store_text(event, text, options, scope):
    """Store full text when the per-group budget allows; otherwise a centered preview."""
    full = _plain(text)
    needle = next((n for n in options.text if n.casefold() in full.casefold()), None)
    event["match_at"] = _match_at(full, needle)
    event["text_hash"] = hashlib.sha256(full.encode("utf-8")).hexdigest() if full else None
    if not full:
        event.update(text="", text_chars=0, text_start=0, text_omitted=0, text_state="absent")
        return
    size = len(full.encode("utf-8"))
    if scope["text_bytes_stored"] + size <= options.max_text_bytes:
        scope["text_bytes_stored"] += size
        event.update(text=full, text_chars=len(full), text_start=0, text_omitted=0, text_state="full")
        return
    scope["text_truncated_events"] += 1
    scope["text_bytes_omitted"] += size
    scope["text_complete"] = False
    from ..core.envelope import clip
    shown = clip(full, options.preview_chars, needle)
    event.update(shown, text_state="budget_omitted")


def message_graph(events):
    """Recorded message ancestry: duplicate-aware parents, nearest-first chains and cycle status.

    Message identity is the harness's original message ID. Items of one message share it.
    Two records claiming the same ID at different offsets are ambiguous, not one message.
    """
    by_id = {}
    for event in events:
        message_id = event.get("external_message_id")
        if message_id:
            by_id.setdefault(message_id, []).append(event)

    def offsets(message_id):
        return {event.get("ref", {}).get("offset") for event in by_id.get(message_id, [])}

    def ambiguous(message_id):
        return len(offsets(message_id)) > 1

    def parent(message_id):
        group = by_id.get(message_id) or []
        parents = {event.get("external_parent_id") for event in group if event.get("external_parent_id")}
        if len(parents) > 1:
            return None, "ambiguous"
        return (next(iter(parents)) if parents else None), "ok"

    cache = {}

    def chain(message_id):
        """Strict ancestor message IDs, nearest first; ('root'|'missing'|'cycle'|'ambiguous') status."""
        if message_id in cache:
            return cache[message_id]
        found, seen, current = [], set(), message_id
        while True:
            if not current or ambiguous(current):
                result = (found, "ambiguous") if current else (found, "root")
                break
            upstream, state = parent(current)
            if state != "ok":
                result = (found, "ambiguous")
                break
            if not upstream:
                result = (found, "root")
                break
            if upstream in seen:
                result = (found, "cycle")
                break
            seen.add(upstream)
            if upstream not in by_id:
                result = (found, "missing")
                break
            found.append(upstream)
            current = upstream
        cache[message_id] = result
        return result

    def is_ancestor(ancestor, message_id):
        """(True|False, status) for a strict ancestor; unsupported ancestry is never a negative proof."""
        ancestors, status = chain(message_id)
        return (ancestor in ancestors), status

    def end_event(message_id):
        """The last recorded content item of one unambiguous message, else None."""
        if not message_id or ambiguous(message_id):
            return None
        group = by_id.get(message_id) or []
        return max(group, key=lambda event: (event.get("order") or 0, event.get("ref", {}).get("item", 0))) if group else None

    return {"by_id": by_id, "offsets": offsets, "ambiguous": ambiguous, "parent": parent,
            "chain": chain, "is_ancestor": is_ancestor, "end_event": end_event}


def scan_file(path, options, scope, ranges=None):
    profile = None
    events = []
    root = None
    external_sid = version = parent_session = None
    sid = str(Path(path).absolute())
    if ranges:
        # A range scan deliberately skips bytes; do not call it complete.
        scope["scan_complete"] = False
        scope["range_scan"] = True
    if options.harness == "auto":
        from .discovery import header
        harness, hinted_root, _ = header(path, options.max_record_bytes, min(262144, options.max_scan_bytes))
        if harness:
            profile, root = PROFILES[harness], hinted_root
    elif options.harness in PROFILES:
        profile = PROFILES[options.harness]
    ag_meta_loaded = False

    def load_antigravity_meta():
        nonlocal ag_meta_loaded, root, external_sid, parent_session
        if ag_meta_loaded or not profile or profile["harness"] != "antigravity":
            return
        ag_meta_loaded = True
        meta = antigravity.session_metadata(path)
        root = root or meta["root"]
        external_sid = external_sid or meta["session"]
        parent_session = parent_session or meta["parent_session"]

    load_antigravity_meta()
    # Only small projections survive a record; payloads remain in the source.
    linear_parent = None
    # Recorded ancestry of every readable record, including records with no projected event
    # (for example an empty assistant error record). Citation labels are branch positions:
    # they need the full recorded chain, not only the rows a profile chose to emit.
    record_index, record_conflicts = {}, set()
    for ref, record, error in records(path, scope, options.max_record_bytes, options.max_scan_bytes, ranges):
        if scope["events_projected"] >= options.max_events:
            scope["scan_complete"] = False
            scope["event_limit_reached"] = True
            break
        if record is not None:
            harness = options.harness if options.harness != "auto" else detected(record)
            if profile is None and harness:
                profile = PROFILES[harness]
                load_antigravity_meta()
            root = root or recorded_root(record, profile and profile["harness"])
        local = 0
        record_parent = None
        if record is not None and profile and profile.get("correlation", {}).get("external_parent_id"):
            correlation = profile.get("correlation", {})
            identity = first(correlation.get("external_message_id", []), record)
            if identity:
                parent = first(correlation.get("external_parent_id", []), record)
                prior = record_index.get(identity)
                if prior is not None and (prior.get("parent") != parent or prior.get("offset") != ref.get("offset")):
                    record_conflicts.add(identity)
                else:
                    record_index.setdefault(identity, {"parent": parent, "ref": safe_ref(ref), "offset": ref.get("offset"),
                                                       **ancestry_fields(correlation.get("ancestry_fields"), record, ref)})
        if record is not None and profile and profile.get("ancestry"):
            ancestry = profile["ancestry"].get("linear")
            identity = first(profile.get("correlation", {}).get("external_message_id", []), record)
            if identity and (ancestry is True or matches(ancestry or [], record, record)):
                # A linear log records no parent ids: the previous message record is this one's parent.
                record_parent, linear_parent = linear_parent, identity
        def add(kind, text="", payload_pointer=None, **fields):
            nonlocal local
            if scope["events_projected"] >= options.max_events:
                scope["scan_complete"] = False
                scope["event_limit_reached"] = True
                return
            event_ref = dict(ref, item=local, pointer=fields.pop("pointer", ""))
            local += 1
            state = fields.pop("state", "present")
            text_state = fields.pop("text_state", None)
            origin = fields.pop("origin", None)
            channel = fields.pop("channel", "recorded")
            purpose = fields.pop("purpose", None)
            role = fields.pop("role", None)
            if role is None:
                role = "user" if kind == "user_message" else "assistant" if kind in (
                    "assistant_message", "summary", "reasoning", "checkpoint") else "system" if kind in (
                    "instruction", "config", "lifecycle", "capability", "usage", "context_change") else "tool"
            if origin is None:
                origin = "human" if kind == "user_message" else "assistant" if kind == "assistant_message" else (
                    "tool" if kind in ("tool_call", "tool_result", "command", "file_read", "file_edit") else
                    "system" if kind == "instruction" else "harness")
            e = {"kind": kind, "role": role, "origin": origin, "channel": channel,
                 "harness": profile["harness"] if profile else "unknown", "session": sid,
                 "state": state, "event_id": f"{Path(path).name}:{ref['line'] if ref['line'] is not None else ref['offset']}:{local}",
                 "recording_id": str(Path(path).absolute()),
                 "native_type": _native(record, "type"),
                 "native_subtype": _native(record, "subtype"),
                 "profile_version": profile.get("version") if profile else None,
                 "ref": event_ref, "order": ref["line"] if ref["line"] is not None else ref["offset"], **fields}
            if kind == "command" or (kind == "tool_call" and fields.get("operation") == "command"):
                # One row per shell invocation in every harness: a codex command, a pi/claude-code shell tool call.
                e["is_shell"] = True
            if purpose is not None:
                e["purpose"] = purpose
            if payload_pointer is not None:
                e["payload_pointer"] = payload_pointer
            if record and profile:
                correlation = profile.get("correlation", {})
                applies = matches(correlation.get("when", []), record, record)
                for key, specs in correlation.items():
                    if key != "when":
                        e[key] = first(specs, record) if applies else None
                e["timestamp"] = stamp(profile.get("timestamp", []), record)
                if record_parent and not e.get("external_parent_id"):
                    e["external_parent_id"] = record_parent
            needles = options.text or ()
            searchable = str(text) + "\n" + "\n".join(str(fields.get(k, "")) for k in ("path", "command", "tool"))
            e["_matched"] = any(n.casefold() in searchable.casefold() for n in needles)
            _store_text(e, text, options, scope)
            if text_state:
                e["text_state"] = text_state
            for name, value in list(e.items()):
                if name not in ("session", "ref", "text") and isinstance(value, str) and len(value) > 2048:
                    e[name] = value[:2048]
                    e[name + "_omitted_chars"] = len(value) - 2048
            if kind not in ("gap", "unknown"):
                scope["items_interpreted"] += 1
            events.append(e)
            scope["events_projected"] += 1
        if error:
            if error in ("malformed_record", "oversized_record"):
                scope["interpretation_gaps"] += 1
            add("gap", reason=error)
            continue
        if profile is None:
            scope["unknown_records"] += 1
            scope["interpretation_unsupported"] += 1
            add("unknown", reason="harness_not_recognized")
            continue
        session = profile["session"]
        if not external_sid and matches(session.get("when", []), record, record):
            external_sid = first(session.get("external_id", []), record)
            version = version or first(session.get("harness_version", []), record)
        if parent_session is None and session.get("parent") and matches(session.get("parent_when", []), record, record):
            # A recorded subagent or forked session: its requests may come from the parent, not a person.
            parent_session = first(session["parent"], record)
        before_items = scope["events_projected"]
        for rule, item, key, ptr in interpret(profile["records"], record, record):
            kind = rule["emit"]
            if kind == "boundary":
                add("boundary", reason="recorded_compaction_or_summary; contents_not_promoted", pointer=ptr)
                continue
            if kind == "ignore":
                scope["ignored_items"] += 1
                continue
            if kind == "unknown":
                scope["unknown_records"] += 1
                scope["interpretation_unsupported"] += 1
                add("unknown", reason="profile_does_not_interpret_item", pointer=ptr)
                continue
            text = field(rule.get("text"), item, key)
            if text is None and rule.get("text_fallback"):
                text = field(rule.get("text_fallback"), item, key)
            if not text and rule.get("json") is not None:
                spec = rule["json"]
                if isinstance(spec, dict):
                    data = {name: pointer(item, path) for name, path in spec.items()}
                elif isinstance(spec, list):
                    data = {path.strip("/").replace("/", "_"): pointer(item, path) for path in spec}
                else:
                    data = pointer(item, spec)
                text = json.dumps(data, ensure_ascii=True)
            kwargs = {"pointer": ptr}
            for name in ("call_id", "tool", "exit_code", "command", "target_id", "replacement",
                         "first_kept_id", "coverage_end_id"):
                val = field(rule.get(name), item, key)
                if val is not None:
                    kwargs[name] = val
            if rule.get("representation"):
                kwargs["representation"] = rule["representation"]
            if rule.get("coverage_end") is not None:
                kwargs["coverage_end_id"] = field(rule["coverage_end"], item, key)
            # Named scalar/list projections for one record (for example envelope
            # versions, producer ids and file lists that no event column owns).
            for name, spec in (rule.get("fields") or {}).items():
                val = field(spec, item, key)
                if val is not None:
                    kwargs[name] = val
            for name in ("origin", "channel", "purpose", "state", "text_state", "role"):
                if rule.get(name) is not None:
                    kwargs[name] = rule[name]
            kwargs["outcome"] = "failed" if rule.get("failed_when") and matches(rule["failed_when"], item, record) else (
                "succeeded" if rule.get("succeeded_when") and matches(rule["succeeded_when"], item, record) else "unknown")
            spec = rule.get("text")
            payload_ptr = ptr + (spec if isinstance(spec, str) else spec.get("pointer", "") if spec else "")
            if kind == "tool_call":
                data = field(rule.get("input"), item, key)
                tool = profile["tools"].get(kwargs.get("tool"), {})
                kwargs["operation"] = tool.get("operation", "unknown")
                for name in ("path", "command", "cwd"):
                    val = field(tool.get(name), data)
                    if val is not None:
                        kwargs[name] = val
                if isinstance(data, dict):
                    text = json.dumps(data, ensure_ascii=True)
                elif isinstance(data, str):
                    text = data
                inp = rule.get("input")
                payload_ptr = ptr + (inp if isinstance(inp, str) else inp.get("pointer", "") if inp else "")
            if kind == "tool_result":
                payload_ptr = ptr + rule.get("content", "/content")
                text = content_text(pointer(record, payload_ptr))
                if profile["harness"] == "antigravity":
                    # Stash tuple evidence on the unclipped text before any
                    # budget clipping; link()/orphan paths must pop it.
                    kwargs["_ag_evidence"] = antigravity.command_evidence(text)
            if kind in ("command", "file_read", "file_edit"):
                if kind == "command":
                    text = kwargs.get("command", "")
                    payload_ptr = ptr + rule["content"] if rule.get("content") else ptr
                else:
                    kwargs["path"] = field(rule.get("path"), item, key)
                kwargs["operation"] = kind
            if "path" in kwargs:
                kwargs["path_raw"] = kwargs["path"]
                kwargs["path"], kwargs["path_location"] = resolve_path(kwargs["path"], kwargs.get("cwd") or root, root)
            add(kind, text or "", payload_pointer=payload_ptr, **kwargs)
        if scope["events_projected"] == before_items and not error and not scope.get("event_limit_reached"):
            scope["records_unrepresented"] += 1
    events = dedup_events(events, scope)
    # Every row of a recording carries one session identity, even rows read before it appeared.
    sid = str(external_sid) if external_sid is not None else sid
    parent_session = str(parent_session) if parent_session else None
    for e in events:
        e["session"] = sid
        if parent_session:
            e["parent_session"] = parent_session
    if parent_session:
        scope["recordings_with_parent"] += 1
    # Physical order is (byte offset, item index); `order` is a comparable sequence
    # over the scanned range so head and tail rows share one unit.
    for index, e in enumerate(events):
        # `order` is the internal sequence; `seq` is its public SQL-safe name.
        e["order"] = e["seq"] = index
        e["byte_offset"] = e["ref"]["offset"]
        e["item_index"] = e["ref"].get("item", 0)
        e["position"] = [e["byte_offset"], e["item_index"]]
    link_events(events, profile, scope)
    return {"file": str(Path(path).absolute()), "session": sid, "parent_session": parent_session, "root": root,
            "harness_version": version, "sampled": bool(ranges),
            "harness": profile["harness"] if profile else "unknown", "events": events,
            "record_ancestry": record_index, "record_conflicts": record_conflicts}


__all__ = ["scan_file", "safe_ref", "PROFILES", "detected", "recorded_root", "pointer",
           "content_text", "field", "first", "interpret", "matches", "resolve_path"]
