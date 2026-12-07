"""Slice Cards: a deterministic, query-independent scoring view of one session slice.

Raw slices are mostly read dumps and test logs; the signal is the human's intent, the
assistant's conclusions and thinking, edits, commits and error lines. A card keeps those
verbatim (clipped) and collapses heavy tool output into stubs:

- `code`: edited/read paths, edit snippets, commands, commit SHAs/messages/paths, error families
- `intent`: user prose, CORRECTION openers
- `rationale`: assistant prose, thinking, CHOICE lines, compaction summaries, custom entries
- `priors`: query-independent counts (corrections, commits, failures, recovered failures)
- `skeleton`: the ordered projection (reads -> `[read path: N lines]`, tests -> pass/fail +
  error signature) for a later whole-slice reranker

Cards never carry raw tool output, so nothing in one can leak into a forked context.
"""
import json

from ..ingest.profiles import pointer
from . import error_signatures, message_segments
from .episode_links import CHOICE
from .features import CORRECTION
from .reconciliation import command_kinds

VERSION = "1"
FIELD_CHARS = {"code": 6000, "intent": 6000, "rationale": 8000}
SKELETON_CHARS = 24000
USER_CHARS, ASSISTANT_CHARS, THINKING_CHARS, SUMMARY_CHARS = 600, 800, 400, 2000
SNIPPET_CHARS, COMMAND_CHARS = 160, 200
FIELDS = ("code", "intent", "rationale")


def entry_key(event):
    """The lineage entry an event belongs to (recorded id, else the linear fallback key)."""
    return event.get("external_message_id") or event.get("message_id") or event.get("event_id")


def clip(text, limit):
    text = " ".join(str(text or "").split())
    return text if len(text) <= limit else text[:limit - 1] + "…"


def _join(parts, limit):
    out, used = [], 0
    for part in parts:
        if not part:
            continue
        if used + len(part) + 1 > limit:
            break
        out.append(part)
        used += len(part) + 1
    return "\n".join(out)


def _snippet(event, cache):
    """A short edit/write excerpt from the recorded call arguments (symbol names live here)."""
    try:
        payload = pointer(cache.get(event["ref"]), event.get("payload_pointer", "")) if cache and event else None
    except (KeyError, IndexError, TypeError, ValueError, OSError):
        payload = None
    if isinstance(payload, dict):
        args = payload.get("arguments") or payload.get("input") or payload
        if isinstance(args, dict):
            for key in ("newText", "new_string", "content", "new_str"):
                if isinstance(args.get(key), str):
                    return clip(args[key], SNIPPET_CHARS)
    return ""


def build(row, events, ops, witnesses, commit_details, customs, repo_path, cache=None):
    """One card for a slice: `events`/`ops`/`witnesses`/`customs` are already limited to its entries."""
    code, intent, rationale, skeleton = [], [], [], []
    edited, read, commands, errors, commits = [], {}, [], [], []
    priors = {"user_turns": 0, "corrections": 0, "commits": 0, "failures": 0, "recovered_failures": 0,
              "edits": 0, "summaries": 0}
    by_event = {e.get("event_id"): e for e in events}
    items = [(e.get("order") or 0, 0, "event", e) for e in events
             if e.get("kind") in ("user_message", "assistant_message", "reasoning", "summary")]
    items += [(op.get("order") or 0, 1, "op", op) for op in ops]
    items += [(w.get("order") or 0, 2, "commit", w) for w in witnesses if not w.get("failed") and w.get("sha")]
    items += [(c.get("order") or 0, 3, "custom", c) for c in customs]
    failed_targets = set()
    first_user = True
    for _, _, kind, item in sorted(items, key=lambda x: (x[0], x[1])):
        if kind == "event":
            text = message_segments.prose(item) if item.get("kind") in ("user_message", "assistant_message") \
                else str(item.get("text") or "")
            if not text.strip():
                continue
            if item["kind"] == "user_message":
                priors["user_turns"] += 1
                clipped = clip(text, USER_CHARS)
                intent.append(clipped)
                if not first_user and CORRECTION.search(text[:300]):
                    priors["corrections"] += 1
                    intent.append("CORRECTION: " + clip(text, 200))
                first_user = False
                skeleton.append("USER: " + clipped)
            elif item["kind"] == "assistant_message":
                clipped = clip(text, ASSISTANT_CHARS)
                rationale.append(clipped)
                for line in text.splitlines():
                    if CHOICE.search(line):
                        rationale.append("CHOICE: " + clip(line, 200))
                        break
                skeleton.append("ASSISTANT: " + clipped)
            elif item["kind"] == "reasoning":
                clipped = clip(text, THINKING_CHARS)
                rationale.append(clipped)
                skeleton.append("THINKING: " + clipped)
            else:
                priors["summaries"] += 1
                clipped = clip(text, SUMMARY_CHARS)
                rationale.insert(0, clipped)  # a compaction summary is the densest rationale there is
                skeleton.append("SUMMARY: " + clipped)
        elif kind == "op":
            path = repo_path(item)
            action, outcome = item.get("action"), item.get("outcome")
            result = by_event.get(item.get("result_event_id"))
            target = path or clip(item.get("command"), 80)
            if outcome == "failed":
                priors["failures"] += 1
                failed_targets.add((action, target))
                for _, family in error_signatures.signature((result or {}).get("text"))[:1]:
                    errors.append(family)
                    skeleton.append(f"ERROR [{action} {target}]: {family}")
            elif (action, target) in failed_targets:
                failed_targets.discard((action, target))
                priors["recovered_failures"] += 1
            if action == "file_read" and path:
                read[path] = read.get(path, 0) + 1
                lines = str((result or {}).get("text") or "").count("\n")
                skeleton.append(f"[read {path}: {lines} lines]")
            elif action == "file_edit" and path:
                if outcome == "succeeded":
                    priors["edits"] += 1
                    if path not in edited:
                        edited.append(path)
                snippet = _snippet(by_event.get(item.get("call_event_id")), cache)
                code.append(f"edit {path} {snippet}".strip())
                skeleton.append(f"[edit {path}] {snippet}".rstrip())
            elif action == "command" and item.get("command"):
                command = clip(item["command"], COMMAND_CHARS)
                commands.append(command)
                if "test" in command_kinds(command):
                    skeleton.append(f"[test {'pass' if outcome == 'succeeded' else 'fail'}] {command}")
                else:
                    skeleton.append(f"[bash] {command}")
        elif kind == "commit":
            priors["commits"] += 1
            message, paths = commit_details(item["sha"])
            commits.append({"sha": item["sha"], "message": clip(message, 300), "paths": sorted(paths)[:40]})
            skeleton.append(f"[commit {item['sha'][:10]}] {clip(message, 200)}")
        else:
            payload = item.get("payload")
            text = payload if isinstance(payload, str) else json.dumps(payload, sort_keys=True)
            clipped = clip(f"{item.get('custom_type')}: {text}", 400)
            rationale.append(clipped)
            skeleton.append("CUSTOM " + clipped)
    code[:0] = [*edited, *read, *(f"{c['sha']} {c['message']} {' '.join(c['paths'])}" for c in commits),
                *errors, *commands]
    return {
        "version": VERSION, "slice_id": row["slice_id"],
        "fields": {"code": _join(code, FIELD_CHARS["code"]), "intent": _join(intent, FIELD_CHARS["intent"]),
                   "rationale": _join(rationale, FIELD_CHARS["rationale"])},
        "edited": edited, "read": sorted(read), "commits": commits,
        "errors": list(dict.fromkeys(errors)), "priors": priors,
        "skeleton": _join(skeleton, SKELETON_CHARS),
    }
