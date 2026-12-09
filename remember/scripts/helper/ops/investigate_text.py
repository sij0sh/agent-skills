"""Text classification, excerpting, active-frontier, and dimension helpers for ``investigate``."""
import hashlib
import json
import os
import re

from ..core.options import ScanOptions
from ..core.util import canonical_path
from ..facts import message_segments
from ..ingest import cite
from ..ingest.projection import human
from ..ingest.reader import scan_file
from ..ingest.records import new_scope

CATEGORIES = ("pitfall", "invariant", "task", "decision")
EXCERPT = 240
ACTIVE_SHARE = 4  # the active recording may use at most 1/4 of the scan byte allowance

# Human requirement language. Negations count only as imperatives, not as "I don't know".
REQUIRE = re.compile(r"\b(must|make sure|ensure|required|requirement|invariant|mandatory|should never|"
                     r"must not|is not allowed|never (?:change|break|remove|use|commit|push|delete|edit|touch))\b"
                     r"|(?:^|[.;:!?\n]\s*|\bplease\s+)(?:don'?t|do not|never|always)\b", re.I)
CHOICE = re.compile(r"\b(decided|decision|we(?:'ll| will) (?:go with|use)|go with|chose|choose|instead of|"
                    r"rather than|trade-?off|opted|in favou?r of|prefer(?:red)? (?:to|over))\b", re.I)
# Assistant-discovered runtime quirks, root causes, workarounds and hard constraints.
FINDING = re.compile(r"\b(root cause|workaround|quirk|pitfall|gotcha|caveat|turns out|deadlocks?|ooms?|"
                     r"out of memory|non-retryable|fails? when|only works? (?:if|when)|leaves? it unexpanded|"
                     r"rejects? unknown|frees? nothing|never (?:emits?|returns?|frees?))\b", re.I)
_TRANSIENT_EDIT = re.compile(r"could not find|not found in|no match|multiple matches|target.*not found|"
                             r"oldtext|exact text|unique match", re.I)
_PROBE_CMD = re.compile(r"^\s*(?:(?:cd|env)\s+\S+\s*&&\s*)?(?:ls|rg|grep|egrep|fgrep|diff|find|which|"
                        r"command\s+-v|type|test|\[|git\s+(?:status|diff|log|ls-files|rev-parse))\b")
_REAL_ERROR = re.compile(r"\b(traceback|error:|exception|fatal:|panic|assertionerror|oom|out of memory|"
                         r"outofmemory|segfault|bus error|timed out|etimedout|eacces|permission denied|"
                         r"syntaxerror|typeerror|valueerror|importerror|modulenotfounderror|failed)\b", re.I)
_MISSING_FILE = re.compile(r"\bENOENT\b|no such file or directory", re.I)
ACK = re.compile(r"^\W*(ok(ay)?|yes|yep|yeah|y|no|nope|thanks?( you)?|ty|go( ahead)?|continue|proceed|sure|do it|"
                 r"lgtm|great|nice|done|perfect|cool|good)\W*$", re.I)
COPIED = re.compile(r'"schema_version"\s*:|"operation"\s*:\s*"(investigate|inspect|recall|signals|trace)"')

# Match-basis rank tiers (D133); lower is stronger.
TIERS = {"path": 0, "error": 0, "sha": 0, "resolved": 1, "path_activity": 1, "exchange": 2, "commit": 2,
         "goal": 3, "repo_context": 4}
SEEDED = frozenset(b for b, tier_val in TIERS.items() if tier_val <= 1)
MATCHED = 3
COPIES = 3

prose = message_segments.prose


def tier(bases):
    return min((TIERS[b] for b in bases), default=4)


def _noisy_failure(op, detail):
    """Suppression reason for transient edit/probe failures that drown out real pitfalls, else None."""
    tool = (op.get("tool") or op.get("action") or "").lower()
    if tool in ("edit", "edit_file", "patch", "file_edit") and _TRANSIENT_EDIT.search(detail):
        return "transient_edit_mismatch"
    if tool in ("read", "read_file", "file_read") and _MISSING_FILE.search(detail):
        return "probe_missing_file"
    cmd = str(op.get("command") or "")
    if op.get("action") == "command" and cmd and _PROBE_CMD.match(cmd) and not _REAL_ERROR.search(detail):
        return "probe_command_exit"
    return None


def _failure_excerpt(detail):
    """Focus a failed tool output on the first real error line instead of leading ls/header noise."""
    if not detail:
        return "no output"
    m = _REAL_ERROR.search(detail)
    if m and m.start() > 40:
        start = max(0, m.start() - 24)
        return ("..." if start else "") + detail[start:start + 160]
    return detail[:160]


def noise(text):
    """Suppression reason for text that cannot be an independent lead, else None."""
    if not text:
        return "wrapper_only"
    if COPIED.search(text):
        return "copied_packet"
    if ACK.match(text) or len(text) < 12:
        return "acknowledgement"
    if text.startswith("/") and len(text.split()) <= 3:
        return "command_echo"
    return None


def excerpt(text, match=None):
    if match is None or len(text) <= EXCERPT:
        return text[:EXCERPT]
    start = max(0, match.start() - EXCERPT // 3)
    return ("..." if start else "") + text[start:start + EXCERPT]


def clip_span(raw, match=None):
    """(display excerpt, start, end) of one raw span; start/end index the raw text before collapsing."""
    start = 0 if match is None else max(0, match.start() - EXCERPT // 3)
    while start < len(raw) and raw[start].isspace():
        start += 1
    shown, end, space = [], start, False
    while end < len(raw) and len(shown) < EXCERPT:
        if raw[end].isspace():
            if shown and not space:
                shown.append(" ")
            space = True
        else:
            shown.append(raw[end])
            space = False
        end += 1
    return ("..." if raw[:start].strip() else "") + "".join(shown).rstrip(), start, end


def lead_id(ref):
    raw = json.dumps([canonical_path(ref.get("file")), ref.get("offset"), ref.get("item", 0)],
                     separators=(",", ":"))
    return "lead:" + hashlib.sha256(raw.encode()).hexdigest()[:16]


def locator(ref):
    """Cite token when the line is known (works with show/trace), else the JSON ref."""
    if ref.get("line") is not None and ref.get("sha256"):
        return cite.token(ref)
    return json.dumps({k: ref[k] for k in ("file", "offset", "item", "sha256") if k in ref}, separators=(",", ":"))


def _key(ref):
    return (ref.get("file"), ref.get("offset"), ref.get("item", 0)) if isinstance(ref, dict) else None


def _newline_before(stream, end):
    """Index of the last newline strictly before end, or -1."""
    step = 65536
    while end > 0:
        start = max(0, end - step)
        stream.seek(start)
        at = stream.read(end - start).rfind(b"\n")
        if at >= 0:
            return start + at
        end = start
    return -1


def _last_complete(path, size):
    """(byte end, sha256) of the last newline-terminated record within the first size bytes."""
    with open(path, "rb") as stream:
        last = _newline_before(stream, size)
        if last < 0:
            return 0, None
        begin = _newline_before(stream, last) + 1
        stream.seek(begin)
        return last + 1, hashlib.sha256(stream.read(last - begin)).hexdigest()


def frontier_arg(value):
    path, sep, rest = value.rpartition("@")
    end, sep2, sha = rest.partition(":")
    if not sep or not sep2 or not end.isdigit() or not re.fullmatch(r"[0-9a-f]{64}", sha):
        raise ValueError("--frontier takes FILE@END:SHA256 from a returned continuation")
    return path, int(end), sha


def _record_length(path, offset):
    with open(path, "rb") as stream:
        stream.seek(offset)
        return len(stream.readline())


def identify(args, providers):
    """The active recording: explicit --session ref, a pinned --frontier, or validated harness identity."""
    pinned = getattr(args, "frontier", None)
    if pinned:
        path, end, sha = frontier_arg(pinned)
        return {"state": "pinned", "file": path, "end": end, "sha256": sha,
                "event": getattr(args, "session_event", None)}
    if getattr(args, "session", None):
        ref = cite.ref_argument(args.session)
        if not isinstance(ref.get("file"), str) or not ref.get("sha256"):
            raise ValueError("--session takes a returned event JSON ref or cite token, not a bare session id")
        end, sha = _last_complete(ref["file"], ref["offset"] + _record_length(ref["file"], ref["offset"]))
        return {"state": "explicit", "file": ref["file"], "end": end, "sha256": sha,
                "event": [ref["offset"], ref.get("item", 0)]}
    from ..ingest.recording_scan import env_sessions
    ids = env_sessions()
    session_file = os.environ.get("PI_SESSION_FILE")
    if not ids and not session_file:
        return {"state": "unknown", "reason": "no harness session identity; pass --session REF"}
    try:
        groups = providers.candidate_recordings()
    except ValueError as error:
        return {"state": "unknown", "reason": f"discovery unavailable: {error}"}
    found = sorted({name for _, files, _ in groups for name in files
                    if cite.recording_id(name) in ids
                    or (session_file and canonical_path(name) == canonical_path(session_file))})
    if not found:
        return {"state": "unknown", "reason": "harness identity matched no recording of this repository"}
    if len(found) > 1:
        return {"state": "ambiguous", "reason": "identity matches several recordings", "candidates": found[:5]}
    size = os.stat(found[0]).st_size
    end, sha = _last_complete(found[0], size)
    return {"state": "validated", "file": found[0], "end": end, "sha256": sha, "event": None}


def read_active(identity, args):
    """Scan the frozen prefix (its tail, within the active allowance). Changed bytes invalidate it."""
    path, end = identity["file"], identity["end"]
    try:
        before = os.stat(path)
        got_end, sha = _last_complete(path, end)
    except OSError as error:
        return None, {**identity, "state": "unavailable", "reason": str(error)}
    if got_end != end or sha != identity["sha256"]:
        return None, {**identity, "state": "changed", "reason": "recording prefix changed since the frontier was captured"}
    cap = max(1, args.max_scan_bytes // ACTIVE_SHARE)
    start = max(0, end - cap)
    scope = new_scope()
    options = ScanOptions(harness="auto", max_scan_bytes=cap + 2 * 1024 * 1024, max_events=args.max_events,
                          max_text_bytes=8 * 1024 * 1024)
    recording = scan_file(path, options, scope, [(start, end)])
    after = os.stat(path)
    if (after.st_ino, after.st_dev) != (before.st_ino, before.st_dev) or after.st_size < end:
        return None, {**identity, "state": "changed", "reason": "recording replaced or truncated during capture"}
    events = recording["events"]
    boundary = "explicit_ref" if identity.get("event") else "unknown"
    if identity.get("event"):
        wanted = tuple(identity["event"])
        target = next((e for e in events if (e["ref"]["offset"], e["ref"].get("item", 0)) == wanted), None)
        if target is None:
            return None, {**identity, "state": "unavailable", "reason": "session ref outside the active allowance"}
        lane = target.get("lane")
        events = [e for e in events if e["order"] <= target["order"] and (lane is None or e.get("lane") in (lane, None))]
    else:
        # Drop the invoking tool call and everything after it, when recognizable.
        call = next((e for e in reversed(events) if e["kind"] == "tool_call"
                     and "investigate" in str(e.get("command") or e.get("text") or "")
                     and "remember" in str(e.get("command") or e.get("text") or "")), None)
        if call is not None:
            events = [e for e in events if e["order"] < call["order"]]
            boundary = "invoking_call_excluded"
    recording["events"] = events
    lanes = {}
    for e in events:
        if human(e) and noise(prose(e)) is None:
            lanes[e.get("lane")] = e
    state = {**identity, "boundary": boundary, "prefix": "tail" if start else "whole",
             "bytes_read": scope["bytes_scanned"], "state": "active"}
    if not identity.get("event") and len(lanes) > 1:
        tips = sorted(lanes.values(), key=lambda e: e["order"])[-5:]
        state.update(state="branch_ambiguous", candidates=[locator(e["ref"]) for e in tips])
    return recording, state


def _lead_text(items, prefer_turn=False):
    """A bounded attributed summary lead: objective, next action and one live concern."""
    def ordered(scope=None, kind=None, status=None):
        return [item for item in items
                if (scope is None or item.get("scope") == scope)
                and (kind is None or item.get("kind") == kind)
                and (status is None or item.get("status") == status)]

    picked = []
    scopes = (("turn_prefix", "history", "continuation") if prefer_turn
              else ("history", "continuation", "turn_prefix"))
    for scope in scopes:
        objective = ordered(scope, "objective")
        if objective:
            picked.append(objective[0]["text"])
            break
    for scope in scopes:
        action = ordered(scope, "next_action")
        if action:
            picked.append(action[0]["text"])
            break
    if len(picked) < 3:
        unverified = ordered(kind="verification", status="unverified")
        extra = unverified or ordered(kind="open_issue") or ordered(kind="verification") \
            or ordered(kind="decision") or ordered(kind="current_state")
        if extra:
            picked.append(extra[0]["text"])
    seen = []
    for text in picked:
        flat = " ".join(str(text or "").split())
        if flat and flat not in seen:
            seen.append(flat)
    return "; ".join(seen)[:900]


def _dimension_view(dims):
    """Compact per-dimension view: evidence presence and recorded outcome."""
    return {k: {"evidence_presence": v["evidence_presence"], "outcome": v["outcome"]} for k, v in dims.items()}
