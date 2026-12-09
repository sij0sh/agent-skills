"""Formatting, ranking, and coverage summary helpers for target_history."""
import bisect
from datetime import datetime, timezone

from ..facts.features import CORRECTION
from ..ingest import cite
from ..ingest.projection import human

# Strongest recorded support first; matches the per-row basis labels below.
BASIS_RANK = {"recorded_definition_at_edit": 0, "recorded_text_matches_target_source": 0,
              "exact_file_activity": 1, "symbol -> file": 1, "scoped_literal_mention": 2}


def when(value):
    """ISO-8601 text for a recorded or committed time; epoch seconds or milliseconds are converted."""
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        seconds = value / 1000 if value > 1e11 else value
        try:
            return datetime.fromtimestamp(seconds, timezone.utc).isoformat()
        except (OverflowError, OSError, ValueError):
            return ""
    return value if isinstance(value, str) else ""


def note(event):
    """A recorded message as a short locator: enough to judge relevance before expanding it."""
    if human(event):
        origin = "human"
    elif event.get("origin") == "assistant":
        origin = "assistant"
    elif event.get("origin") == "harness":
        origin = "harness"
    elif event.get("request_origin") == "harness":
        origin = "harness"
    else:
        origin = "delegated"
    return {"text": " ".join(str(event.get("text") or "").split())[:300], "timestamp": event.get("timestamp"),
            "origin": origin, "ref": event["ref"]}


def refkey(ref):
    return (ref["file"], ref["offset"], ref.get("item", 0))


def intent(event, requests, humans, orders, request_refs=None):
    """The request that opened the event's turn, the next human message, and signals."""
    lane = event.get("lane")
    branch_humans = [h for h in humans if h.get("lane") == lane] if lane is not None else humans
    branch_orders = [h["order"] for h in branch_humans]
    request_ref = event.get("request_ref")
    request = (request_refs or {}).get(refkey(request_ref)) if isinstance(request_ref, dict) else None
    if request is None:
        request = event if event["kind"] == "user_message" else requests.get(event.get("turn"))
    after = bisect.bisect_right(branch_orders, event["order"])
    following = branch_humans[after] if after < len(branch_humans) else None
    signals = []
    if event.get("outcome") == "failed":
        signals.append("failed_edit" if event.get("operation") == "file_edit" else "failed_call")
    if following and CORRECTION.search(str(following.get("text") or "")[:300]):
        signals.append("possible_correction")
    out = {"signals": signals}
    if request:
        out["request"] = note(request)
    if following:
        out["followup"] = note(following)
    return out


def tier(row):
    """Intent first: corrected or failed work, then requested changes, then symbol-specific and file commits.

    Reads and delegated requests come after commits: they show attention, not a decision.
    """
    signals = row.get("intent", {}).get("signals")
    if row["category"] in ("recorded_activity", "text_mention"):
        changed = row["category"] == "text_mention" or row["evidence"].get("operation") == "file_edit"
        return 0 if signals else 1 if changed and row["intent"].get("request", {}).get("origin") == "human" else 4
    if row["category"] == "git_change":
        return 2 if row.get("pickaxe") else 3
    return 5


def rank(result):
    """Tier, then basis, then newest first; the sorts are stable."""
    result["results"].sort(
        key=lambda r: when(r.get("committed_at") or r.get("intent", {}).get("request", {}).get("timestamp")
                           or r.get("evidence", {}).get("timestamp")), reverse=True)
    result["results"].sort(key=lambda r: (tier(r), BASIS_RANK.get(r["basis"], 3)))
    return result


def locator(ref):
    """A cite token when the recorded line is known; otherwise the JSON ref."""
    return cite.token(ref) if ref.get("line") is not None else ref


def trivial(text):
    text = text.strip()
    return len(text) < 12 or text.startswith("<command-")


def compact(rows):
    """One row per recorded turn or commit, in rank order; --verbose keeps event rows and their evidence."""
    out, turns, commits = [], {}, {}
    for row in rows:
        if row["category"] == "git_change":
            item = {"source": "git", "date": when(row.get("committed_at"))[:10], "id": row["ref"],
                    "text": row["subject"][:160], "activity": f"{len(row.get('changes') or [])} files"}
            if row.get("pickaxe"):
                item["signals"] = ["pickaxe:" + row["pickaxe"]]
            commits[(row.get("repo_id") or row.get("repo"), row["ref"])] = item
            out.append(item)
            continue
        if row["category"] == "commit_witness":
            sha = row["evidence"].get("sha")
            commit_key = (row["evidence"].get("repo_id") or row["evidence"].get("repo"), sha)
            if commit_key in commits:
                recording_id = cite.recording_id(row["ref"]["file"])
                seen = commits[commit_key].setdefault("recorded_in", [])
                if recording_id not in seen:
                    seen.append(recording_id)
            else:
                out.append({"source": "witness", "id": sha, "text": "commit recorded in a session",
                            "ref": locator(row["ref"])})
            continue
        evidence, found = row["evidence"], row.get("intent", {})
        key = (evidence.get("recording_id"), evidence.get("lane"),
               evidence.get("turn") or refkey(row["ref"]))
        item = turns.get(key)
        if item is None:
            request = found.get("request")
            item = {"source": "session", "date": when((request or {}).get("timestamp") or evidence.get("timestamp"))[:10],
                    "id": evidence.get("session"), "harness": evidence.get("harness"), "signals": [],
                    "counts": {}, "ref": locator(request["ref"] if request else row["ref"])}
            if request:
                item["text"] = request["text"][:160]
                if request["origin"] != "human":
                    item["signals"].append("delegated_request")
            turns[key] = item
            out.append(item)
        operation = (evidence.get("operation") or evidence.get("kind")) if row["category"] == "recorded_activity" else "mention"
        item["counts"][operation] = item["counts"].get(operation, 0) + 1
        item["signals"] += [s for s in found.get("signals", []) if s not in item["signals"]]
        if "possible_correction" in found.get("signals", []) and "followup" not in item:
            item["followup"] = found["followup"]["text"][:120]
    for item in turns.values():
        counts = item.pop("counts")
        item["mention_only"] = set(counts) == {"mention"}
        item["activity"] = ", ".join(f"{n} {op}" for op, n in sorted(counts.items(), key=lambda c: -c[1]))
        if not item["signals"]:
            del item["signals"]
    # A bare acknowledgement or slash-command echo that only mentions the target locates nothing; --verbose keeps it.
    return [item for item in out if not (item.pop("mention_only", False) and trivial(item.get("text", "")))]


def summary(coverage):
    """Lane states and what limited them; --verbose returns every counter."""
    sessions = coverage.get("sessions", {})
    git = []
    for lane in coverage.get("git", []):
        entry = {"state": lane.get("state"), "path": lane.get("path")} if not lane.get("pickaxe") else \
            {"state": lane.get("state"), "pickaxe": lane["pickaxe"]}
        if lane.get("reason") or lane.get("error"):
            entry["reason"] = lane.get("reason") or lane.get("error")
        if lane.get("complete") is False and not entry.get("reason"):
            entry["reason"] = f"commit limit {lane.get('commits_limit')}"
        git.append(entry)
    out = {"git": git, "sessions": sessions.get("state")}
    for key in ("reason", "independent_sessions", "current_session_exclusion"):
        if key in sessions:
            out["sessions_" + key if key == "reason" else key] = sessions[key]
    # Name the limit that left each harness incomplete, so `partial` says what to raise.
    incomplete = {}
    for g in sessions.get("groups", []):
        if g.get("scan_complete") and g.get("text_complete"):
            continue
        reasons = [f"{g['files_omitted_limit']} older recordings over --max-recordings" if g.get("files_omitted_limit") else "",
                   "--max-scan-bytes" if g.get("byte_limit_reached") else "",
                   "--max-events" if g.get("event_limit_reached") else "",
                   "text budget" if not g.get("text_complete") else ""]
        incomplete[g["harness"]] = "; ".join(r for r in reasons if r) or "discovery limit; raise --max-candidates"
    if incomplete:
        out["scan_incomplete"] = incomplete
    if sessions.get("discovery_complete") is False:
        out["discovery_incomplete"] = True
    out["detail"] = "--verbose: every counter, alias, event row, hunk and expansion argv"
    return out
