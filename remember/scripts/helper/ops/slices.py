"""Historic cut points: `remember slices` emits a HistoricSliceSet v1 for frozen-history interrogation.

Finding the turn X to resume an old session at is boundary detection, not keyword search:

1. Funnel: expand target paths over Git renames (and --symbol pickaxe SHAs), scan the deep
   archive with byte needles, score `session_digests` with IDF goal words, keep the top
   independent sessions (plus the earliest match), then reload only those recordings.
2. Score each episode on target grounding and rationale density; merge consecutive episodes
   on one (recording, lane) into Topic Arcs, closed by topic shift or a compaction.
3. Candidate anchors per arc: arc_end, decision_peak, milestone_end, pre_compaction, and
   phase boundaries inside marathon single-prompt episodes.
4. Snap each anchor along the `lineage` chain to a protocol-valid `clean_stop` (or a
   `tool_turn_end` fallback); never cut mid-pair or on an unproven chain.
5. Score candidates over root..X; keep the best per independent session.

Then attach the Git anchor `as_of`, the dirty paths at X and, on request, their exact text.
Deterministic: no LLM calls, no repository writes, no live-disk file contents.
"""
import hashlib
import math
import posixpath

from ..facts import file_observations, lineage as lineage_facts, message_segments
from ..facts.episode_links import CHOICE
from ..facts.features import CORRECTION
from ..facts.reconciliation import command_kinds
from ..facts.session_digests import commit_details
from ..git import file_history
from . import commit_rank

SCHEMA_VERSION = 1
BYTES_PER_TOKEN = 3.6
DEFAULT_MAX_PREFIX_TOKENS = 48_000
# Score weights: coverage, rationale, closure reward; drift, overflow, compaction penalize.
WEIGHTS = {"arc_coverage": 0.35, "rationale_mass": 0.25, "closure": 0.20,
           "drift_penalty": 0.15, "token_overflow": 0.30, "compaction_loss": 0.50}
REASON_PRIOR = {"arc_end": 0.04, "milestone_end": 0.03, "decision_peak": 0.02, "pre_compaction": 0.01, "phase_end": 0.0}
MARATHON_OPS = 25        # single-prompt episodes above this get intra-episode phase candidates
PHASE_WINDOW = 5         # ops per side of the directory-shift window
PHASE_JACCARD = 0.2      # directory Jaccard below this is a phase shift
MAX_PHASES = 6
MAX_SNAP_ENTRIES = 160   # ~80 call/result pairs before a clean stop is abandoned
SHORTLIST_FACTOR = 3
MAX_FILES_AT_X = 40
MAX_SIGNALS = 12
COMPACTION_KINDS = ("compaction", "compact_boundary")
RATIONALE_LINKS = {"proposal_response": 1.0, "possible_revision": 0.8, "possible_regression": 0.8}


# ---------------------------------------------------------------- Stage 1: targets and funnel

def expand_targets(resolver, root, paths, symbols, max_commits):
    """(aliases, symbol shas, symbol paths): historical names of each path, pickaxe commits per symbol."""
    aliases, shas, symbol_paths = set(), [], set()
    if not root:
        return aliases, shas, symbol_paths
    for path in paths:
        _, changes, _ = file_history.history(resolver, root, max_commits, follow=path)
        for row in changes:
            for name in (row.get("old_path"), row.get("new_path"), row.get("path")):
                if name and name not in paths:
                    aliases.add(name)
    for symbol in symbols:
        commits, changes, _ = file_history.history(resolver, root, max_commits, pickaxe=symbol)
        shas.extend(row["sha"] for row in commits if row.get("sha") not in shas)
        symbol_paths.update(row["path"] for row in changes if row.get("path"))
    return aliases, shas, symbol_paths


def needles(targets, shas, errors):
    out = {t.lower().encode() for t in targets if len(t) >= 4}
    out.update(sha[:12].lower().encode() for sha in shas[:50])
    out.update(e.split('"')[0][:200].lower().encode() for e in errors if len(e.split('"')[0]) >= 4)
    return sorted(out)


def idf(words, documents):
    total = max(1, len(documents))
    return {w: math.log(1 + total / (1 + sum(w in doc for doc in documents))) for w in words}


def _digest_text(row):
    files = row.get("files_modified")
    return " ".join(str(x) for x in (row.get("user_prompts"), row.get("commit_messages"),
                                     " ".join(files) if isinstance(files, list) else files) if x).lower()


def shortlist(providers, words, targets, shas, errors, plugin_hits, limit):
    """(recording files, per-independent-session scores, coverage) for the deep candidate pool."""
    digests = providers.tables.get("session_digests", [])
    texts = {row["session"]: _digest_text(row) for row in digests}
    weight = idf(words, list(texts.values()))
    lowered = [t.lower() for t in targets]
    by_session = {}
    for row in digests:
        text = texts[row["session"]]
        score = commit_rank.hits(words, text, weight)
        files = row.get("files_modified") or []
        if any(t in (files if isinstance(files, list) else []) or t in text for t in lowered):
            score += 5
        if any(sha[:12] in text or sha in (row.get("commit_shas") or []) for sha in shas):
            score += 5
        if any(e.lower()[:120] in text for e in errors):
            score += 3
        by_session[row["session"]] = score
    touched = {}
    for op in providers.tables.get("operations", []):
        path = _op_path(providers, op)
        if path and path.lower() in lowered:
            touched[op.get("recording_id")] = touched.get(op.get("recording_id"), 0) + (3 if op.get("action") == "file_edit" else 1)
    independent, files, started = {}, {}, {}
    for row in providers.tables.get("sessions", []):
        key = row.get("independent_session") or row.get("session")
        score = by_session.get(row.get("session"), 0) + min(6, touched.get(row["recording_id"], 0))
        score += plugin_hits.get(row.get("session"), 0)
        independent[key] = max(independent.get(key, 0), score)
        files.setdefault(key, []).append(row["recording_id"])
        if row.get("started_at"):
            started[key] = min(started.get(key) or row["started_at"], row["started_at"])
    matched = [k for k, v in independent.items() if v > 0]
    ranked = sorted(matched, key=lambda k: (-independent[k], k))[:limit * SHORTLIST_FACTOR]
    if matched:
        earliest = min(matched, key=lambda k: (started.get(k) or "~", k))
        if earliest not in ranked:
            ranked.append(earliest)  # epoch preservation: keep the session that introduced the work
    chosen = sorted({f for key in ranked for f in files[key]})
    return chosen, {k: independent[k] for k in ranked}, {
        "sessions_scored": len(by_session), "independent_sessions_matched": len(matched),
        "independent_sessions_kept": len(ranked)}


# ---------------------------------------------------------------- Stage 2: episodes and arcs

def _op_path(providers, op):
    if op.get("path_location") == "repository":
        return providers.repo_path(op)
    return None


def _entry_key(event):
    return event.get("external_message_id") or event.get("message_id") or event.get("event_id")


class Context:
    """Loaded facts for the shortlisted recordings, indexed for slicing."""

    def __init__(self, providers, words, weight, targets, shas, symbols, errors, root):
        self.providers, self.words, self.weight = providers, words, weight
        self.targets, self.shas, self.symbols, self.errors, self.root = targets, shas, symbols, errors, root
        tables = providers.tables
        self.lineage, self.parents, self.lanes = {}, {}, {}
        for row in tables.get("lineage", []):
            rec = row["recording_id"]
            self.lineage.setdefault(rec, {})[row["entry_id"]] = row
            self.parents.setdefault(rec, {})[row["entry_id"]] = row.get("parent_id")
        self.entry_of = {}  # (recording_id, event_id) -> entry id
        self.recordings = {}
        for recording in providers.recordings:
            for event in recording["events"]:
                self.entry_of[(event.get("recording_id"), event.get("event_id"))] = _entry_key(event)
            if recording["events"]:
                self.recordings[recording["events"][0].get("recording_id")] = recording
        self.harness = {row["recording_id"]: row.get("harness") for row in tables.get("sessions", [])}
        self.session = {row["recording_id"]: row.get("session") for row in tables.get("sessions", [])}
        self.witnesses = tables.get("commit_links", [])
        self.compactions = [row for row in tables.get("summaries", []) if row.get("physical_kind") in COMPACTION_KINDS]
        self.links = tables.get("episode_links", [])
        self.custom = tables.get("custom_entries", [])
        self.symbol_events = {(row.get("recording_id"), row.get("event_id")) for row in tables.get("edit_symbols", [])
                              if any(s in (row.get("name"), row.get("qualname")) for s in symbols)}
        self.commit_paths = {}

    def changed_by(self, sha):
        if sha not in self.commit_paths:
            _, paths = commit_details(self.providers.resolver, self.root, sha) if self.root else (None, [])
            self.commit_paths[sha] = set(paths)
        return self.commit_paths[sha]

    def recording_id(self, ep):
        return ep.request.get("recording_id")


def score_episode(ctx, ep, plugin_leads):
    """(relevance, rationale, signals) for one episode."""
    grounding, rationale, signals = 0.0, 0.0, []
    lowered = {t.lower() for t in ctx.targets}
    edited = False
    for op in ep.ops:
        path = _op_path(ctx.providers, op)
        on_target = bool(path and path.lower() in lowered)
        if on_target and op.get("action") == "file_edit" and op.get("outcome") == "succeeded":
            grounding += 3
            edited = True
            signals.append("edit:" + path)
        elif on_target and op.get("action") == "file_read":
            grounding += 1
            signals.append("read:" + path)
        command = (op.get("command") or "").lower()
        if command and any(t in command for t in lowered):
            grounding += 0.5
        if op.get("outcome") == "failed":
            rationale += 0.3
        if (ctx.recording_id(ep), op.get("call_event_id")) in ctx.symbol_events:
            grounding += 3
            signals.append("symbol_edit")
    for kind, sha in sorted(ep.shas):
        if kind != "commit":
            continue
        if any(sha.startswith(s[:12]) or s.startswith(sha) for s in ctx.shas) or (ctx.changed_by(sha) & ctx.targets):
            grounding += 3
            signals.append("commit:" + sha[:7])
    for index, (family, *_) in enumerate(ep.failures):
        rationale += 0.4
        if index < 2:
            signals.append("failure:" + " ".join(str(family).split())[:40])
    prose_hits, choices = 0.0, 0
    for index, event in enumerate(ep.events):
        kind = event.get("kind")
        if kind not in ("user_message", "assistant_message", "tool_result"):
            continue
        text = message_segments.prose(event) if kind != "tool_result" else str(event.get("text") or "")
        if kind == "tool_result":
            if any(e.lower()[:120] in text.lower() for e in ctx.errors):
                grounding += 2
                signals.append("error_match")
            continue
        prose_hits += commit_rank.hits(ctx.words, text, ctx.weight)
        if kind == "user_message" and index and CORRECTION.search(text[:300]):
            rationale += 1.0
            signals.append("correction")
        if kind == "assistant_message" and CHOICE.search(text) and choices < 4:
            choices += 1
            rationale += 0.5
            signals.append("choice")
    if ctx.words:
        total = sum(ctx.weight.values()) or 1
        grounding += 2 * min(1.0, prose_hits / (total * 2))
        if prose_hits:
            signals.append("prose")
    for link in ctx.links:
        if ep.id in (link["source"], link["target"]) and link["relation"] in RATIONALE_LINKS:
            rationale += RATIONALE_LINKS[link["relation"]] + (0.5 if link.get("response") == "rejected" else 0)
            signals.append(link["relation"] + (":" + link["response"] if link.get("response") else ""))
    for lead in plugin_leads:
        if lead.get("_episode") == ep.id:
            rationale += 1.0
            grounding += 1.0 if set(lead.get("paths") or ()) & ctx.targets else 0
            signals.append("plugin:" + lead.get("category", ""))
    if edited:
        rationale += 0.2
    return grounding, rationale, list(dict.fromkeys(signals))


def _compaction_between(ctx, recording_id, lane, start, end):
    return [row for row in ctx.compactions if row.get("recording_id") == recording_id
            and (not lane or not row.get("lane") or row.get("lane") == lane)
            and row.get("order") is not None and start < row["order"] < end]


def _linked(ctx, a, b):
    return any({link["source"], link["target"]} == {a.id, b.id}
               and link["relation"] in ("explicit_followup", "proposal_response") for link in ctx.links)


def arcs(ctx, episodes, scores):
    """Topic Arcs per (recording, lane): [{"episodes": [...], "compaction": row|None}]."""
    groups = {}
    for ep in episodes:
        groups.setdefault((ctx.recording_id(ep), ep.lane), []).append(ep)
    out = []
    for (recording_id, lane), members in groups.items():
        members.sort(key=lambda ep: _start(ep))
        arc, pending, misses = None, [], 0

        def close():
            if arc is not None:
                if pending and pending[0].paths & set().union(*(e.paths for e in arc["episodes"])):
                    arc["episodes"].append(pending[0])  # one trailing bridge (tests, a clarification)
                out.append(arc)
        for ep in members:
            relevance = scores[ep.id][0]
            if arc is not None:
                last = (pending or arc["episodes"])[-1]
                cut = _compaction_between(ctx, recording_id, lane, _start(last), _start(ep))
                if cut:
                    close()
                    arc, pending, misses = None, [], 0
            if relevance > 0:
                if arc is None:
                    arc = {"episodes": [ep], "recording_id": recording_id, "lane": lane}
                else:
                    arc["episodes"].extend(pending + [ep])
                pending, misses = [], 0
                continue
            if arc is None:
                continue
            last = arc["episodes"][-1]
            if ep.paths & last.paths or _linked(ctx, last, ep):
                pending.append(ep)
                misses = 0
                continue
            misses += 1
            pending.append(ep)
            if misses >= 2:
                pending = [p for p in pending if p.paths & last.paths][:1]
                close()
                arc, pending, misses = None, [], 0
        close()
    for arc in out:
        start, end = _start(arc["episodes"][0]), _end(arc["episodes"][-1])
        later = [_start(ep) for ep in groups[(arc["recording_id"], arc["lane"])] if _start(ep) > end]
        # During the arc or right after it, before the lane's next episode.
        arc["compactions"] = _compaction_between(ctx, arc["recording_id"], arc["lane"], start,
                                                 min(later) if later else float("inf"))
        arc["relevance"] = sum(scores[ep.id][0] for ep in arc["episodes"])
        arc["rationale"] = sum(scores[ep.id][1] for ep in arc["episodes"])
        arc["signals"] = list(dict.fromkeys(s for ep in arc["episodes"] for s in scores[ep.id][2]))
    return out


def _start(ep):
    return min((e.get("order") or 0 for e in ep.events), default=ep.request.get("order") or 0)


def _end(ep):
    return max((e.get("order") or 0 for e in ep.events), default=ep.request.get("order") or 0)


# ---------------------------------------------------------------- Stage 3: candidates

def _test_pass(op):
    return "test" in command_kinds(op.get("command")) and op.get("outcome") == "succeeded"


def candidates(ctx, arc):
    """[(cut_reason, anchor event order, anchor entry or None, limit order)] for one arc."""
    eps = arc["episodes"]
    rec = arc["recording_id"]
    out = [("arc_end", _end(eps[-1]), None)]
    decision = None
    ids = {ep.id for ep in eps}
    for ep in eps:
        for index, event in enumerate(ep.events):
            kind = event.get("kind")
            if kind not in ("user_message", "assistant_message"):
                continue
            text = message_segments.prose(event)
            if (kind == "user_message" and index and CORRECTION.search(text[:300])) or \
                    (kind == "assistant_message" and CHOICE.search(text)):
                decision = event.get("order")
        for link in ctx.links:
            if link["relation"] == "proposal_response" and link["target"] == ep.id and link["source"] in ids \
                    and link.get("response") in ("accepted", "rejected"):
                decision = max(decision or 0, _start(ep))
    if decision is not None:
        out.append(("decision_peak", decision, None))
    milestone = None
    for row in ctx.witnesses:
        if row.get("recording_id") == rec and row.get("lane") == arc["lane"] and not row.get("failed") \
                and row.get("object_resolved") == "true" and _start(eps[0]) <= (row.get("order") or -1) <= _end(eps[-1]):
            milestone = max(milestone or 0, row["order"])
    edited = False
    for ep in eps:
        for op in sorted(ep.ops, key=lambda o: o.get("order") or 0):
            if op.get("action") == "file_edit" and op.get("outcome") == "succeeded":
                edited = True
            elif edited and _test_pass(op):
                milestone = max(milestone or 0, op.get("order") or 0)
    if milestone is not None:
        out.append(("milestone_end", milestone, None))
    for row in arc["compactions"]:
        leaf = row.get("prepared_leaf_id") or row.get("coverage_end_id")
        if not leaf:  # native compaction: the raw entry it was appended under is the last uncompressed turn
            own = ctx.entry_of.get((rec, row.get("event_id")))
            leaf = ctx.parents.get(rec, {}).get(own)
        if leaf and leaf in ctx.lineage.get(rec, {}):
            out.append(("pre_compaction", ctx.lineage[rec][leaf].get("order"), leaf))
    for ep in eps:
        if len(ep.ops) > MARATHON_OPS:
            out.extend(("phase_end", order, None) for order in phases(ctx, rec, ep))
    seen, unique = set(), []
    for item in out:
        if item[1] is not None and (item[0], item[1]) not in seen:
            seen.add((item[0], item[1]))
            unique.append(item)
    return unique


def phases(ctx, rec, ep):
    """Intra-episode phase boundaries: commits, tests after edits, custom entries, directory shifts."""
    ops = sorted(ep.ops, key=lambda o: o.get("order") or 0)
    start, end = _start(ep), _end(ep)
    points = set()
    for row in ctx.witnesses:
        if row.get("recording_id") == rec and not row.get("failed") and start <= (row.get("order") or -1) <= end:
            points.add(row["order"])
    edited = False
    for op in ops:
        if op.get("action") == "file_edit":
            edited = True
        elif edited and _test_pass(op):
            points.add(op.get("order"))
            edited = False
    for row in ctx.custom:
        if row.get("recording_id") == rec and start <= (row.get("order") or -1) <= end:
            points.add(row["order"])
    dirs = [posixpath.dirname(_op_path(ctx.providers, op) or "") or None for op in ops]
    for i in range(PHASE_WINDOW, len(ops) - PHASE_WINDOW + 1):
        before = {d for d in dirs[i - PHASE_WINDOW:i] if d}
        after = {d for d in dirs[i:i + PHASE_WINDOW] if d}
        if before and after and len(before & after) / len(before | after) < PHASE_JACCARD:
            points.add(ops[i - 1].get("order"))
    points.discard(None)
    return sorted(points)[-MAX_PHASES:]


# ---------------------------------------------------------------- Stage 4: snapping

def _ancestors(parents, entry):
    seen, current = set(), entry
    while current is not None and current not in seen:
        seen.add(current)
        yield current
        current = parents.get(current)


def _anchor_entry(ctx, rec, lane, order):
    """The lineage entry carrying the anchor event: last entry on the lane at or before `order`."""
    rows = [row for row in ctx.lineage.get(rec, {}).values()
            if row.get("order") is not None and row["order"] <= order and (not lane or row.get("lane") == lane)]
    if not rows:
        return None
    return max(rows, key=lambda r: (r["order"], r.get("depth") or 0))["entry_id"]


def snap(ctx, rec, lane, anchor_entry, limit_order, backward=False):
    """(row, cut_kind) for the nearest protocol-valid cut on anchor's descendants, or (None, reason)."""
    table = ctx.lineage.get(rec, {})
    parents = ctx.parents.get(rec, {})
    if anchor_entry not in table:
        return None, "anchor_not_in_lineage"
    anchor = table[anchor_entry]
    if backward:
        for entry in _ancestors(parents, anchor_entry):
            row = table.get(entry)
            if row and row.get("cut_kind") and row.get("ancestry_status") == "complete":
                return row, row["cut_kind"]
        return None, "no_cut_before_anchor"
    rows = sorted((row for row in table.values()
                   if row.get("order") is not None and anchor["order"] <= row["order"] < limit_order
                   and (row.get("depth") or 0) >= (anchor.get("depth") or 0)),
                  key=lambda r: (r["order"], r.get("depth") or 0))
    fallback = None
    for count, row in enumerate(rows):
        if count > MAX_SNAP_ENTRIES:
            break
        if not row.get("cut_kind"):
            continue
        if anchor_entry not in _ancestors(parents, row["entry_id"]):
            continue  # a sibling /tree branch is not this conversation's continuation
        if row.get("ancestry_status") != "complete":
            return None, "ancestry_incomplete"
        if row["cut_kind"] == "clean_stop":
            return row, "clean_stop"
        fallback = fallback or row
    if fallback is not None:
        return fallback, "tool_turn_end"
    return None, "no_valid_boundary"


# ---------------------------------------------------------------- Stage 5: scoring

def evaluate(ctx, arc, reason, row, cut_kind, scores, max_tokens):
    rec = arc["recording_id"]
    table, parents = ctx.lineage[rec], ctx.parents[rec]
    chain = set(_ancestors(parents, row["entry_id"]))
    eps = arc["episodes"]
    covered = [ep for ep in eps if ctx.entry_of.get((rec, ep.request.get("event_id"))) in chain]
    relevance = arc["relevance"] or 1
    coverage = sum(scores[ep.id][0] for ep in covered) / relevance
    rationale = min(1.0, sum(scores[ep.id][1] for ep in covered) / max(arc["rationale"], 1.0))
    closing = next((e for e in ctx.recordings.get(rec, {}).get("events", ())
                    if e.get("event_id") == row.get("event_id") and e.get("kind") == "assistant_message"), None)
    if closing is not None and len(message_segments.prose(closing)) >= 120:
        rationale = min(1.0, rationale + 0.1)
    closure = 0.6 if cut_kind == "clean_stop" else 0.3
    witnessed = any(w.get("recording_id") == rec and not w.get("failed") and _start(eps[0]) <= (w.get("order") or -1) <= row["order"]
                    for w in ctx.witnesses)
    tested = any(_test_pass(op) and _start(eps[0]) <= (op.get("order") or -1) <= row["order"] for ep in eps for op in ep.ops)
    closure += 0.4 if witnessed or tested else 0
    tail = sorted((op for ep in eps for op in ep.ops if (op.get("order") or 0) <= row["order"]),
                  key=lambda o: o.get("order") or 0)[-3:]
    if len(tail) == 3 and all(op.get("outcome") == "failed" for op in tail):
        closure -= 0.3
    arc_end = _end(eps[-1])
    after = sum((table[e].get("record_bytes") or 0) for e in chain
                if e in table and (table[e].get("order") or 0) > arc_end)
    drift = after / max(1, row.get("cumulative_bytes") or 1)
    tokens = int((row.get("cumulative_bytes") or 0) / BYTES_PER_TOKEN)
    overflow = max(0.0, (tokens - max_tokens) / max_tokens)
    start_entry = ctx.entry_of.get((rec, eps[0].request.get("event_id")))
    before = (table.get(start_entry) or {}).get("compactions") or 0
    in_arc = max(0, (row.get("compactions") or 0) - before)
    total = (WEIGHTS["arc_coverage"] * coverage + WEIGHTS["rationale_mass"] * rationale
             + WEIGHTS["closure"] * closure - WEIGHTS["drift_penalty"] * drift
             - WEIGHTS["token_overflow"] * overflow - WEIGHTS["compaction_loss"] * (1 if in_arc else 0)
             + REASON_PRIOR.get(reason, 0))
    return {"total": round(total, 4), "arc_coverage": round(coverage, 4), "rationale_mass": round(rationale, 4),
            "closure": round(closure, 4), "drift_penalty": round(drift, 4), "token_overflow": round(overflow, 4),
            "compaction_loss": 1 if in_arc else 0}, {
            "est_tokens": tokens, "compactions_in_arc": in_arc, "compactions_before_arc": before}


# ---------------------------------------------------------------- historical state

def as_of(ctx, rec, lane, row, chain):
    """Git anchor for X: latest resolved witnessed commit on the chain, else the commit before X's time."""
    best = None
    for w in ctx.witnesses:
        if w.get("recording_id") != rec or w.get("failed") or w.get("object_resolved") != "true":
            continue
        if (w.get("order") or 0) > row["order"]:
            continue
        if ctx.entry_of.get((rec, w.get("event_id"))) not in chain and w.get("lane") != lane:
            continue
        if best is None or (w.get("order") or 0) > (best.get("order") or 0):
            best = w
    if best is not None:
        return {"sha": best["sha"], "basis": "witnessed_commit", "object_resolved": True,
                "reachable_from_head": best.get("reachable_from_head") == "true", "_order": best.get("order")}
    stamp = row.get("timestamp")
    if ctx.root and stamp:
        found = (ctx.providers.resolver.run(ctx.root, "rev-list", "-n", "1", f"--before={stamp}", "HEAD") or "").strip()
        if found:
            return {"sha": found, "basis": "timestamp_inferred", "object_resolved": True, "_order": None}
    return {"sha": None, "basis": "unavailable", "object_resolved": False, "_order": None}


def state_at(ctx, rec, row, chain, anchor):
    """(dirty paths, files at X): edits after the anchor commit, and every path touched on root..X."""
    dirty, files = set(), set()
    since = anchor.get("_order")
    for op in ctx.providers.tables.get("operations", []):
        if op.get("recording_id") != rec or (op.get("order") or 0) > row["order"]:
            continue
        entry = ctx.entry_of.get((rec, op.get("call_event_id"))) or ctx.entry_of.get((rec, op.get("result_event_id")))
        if entry not in chain:
            continue
        path = _op_path(ctx.providers, op)
        if not path:
            continue
        if op.get("action") in ("file_read", "file_edit"):
            files.add(path)
        if op.get("action") == "file_edit" and op.get("outcome") == "succeeded" and \
                (since is None or (op.get("order") or 0) > since):
            dirty.add(path)
    return sorted(dirty), files


# ---------------------------------------------------------------- driver

def _attach_leads(ctx, leads, episodes):
    """Pin each plugin lead to the latest episode of its session that started at or before it."""
    by_session = {}
    for ep in episodes:
        by_session.setdefault(ep.request.get("session"), []).append(ep)
    out = []
    for lead in leads:
        words_hit = commit_rank.hits(ctx.words, lead.get("text") or "")
        if not (words_hit or set(lead.get("paths") or ()) & ctx.targets):
            continue
        members = sorted(by_session.get(lead.get("session"), []), key=lambda ep: ep.request.get("timestamp") or "")
        stamp = lead.get("timestamp") or "~"
        before = [ep for ep in members if (ep.request.get("timestamp") or "") <= stamp]
        if before:
            out.append({**lead, "_episode": before[-1].id})
    return out


def build(args, providers, deadline, paths):
    goal = " ".join(args.goal or ())
    words = commit_rank.terms(goal) if goal else []
    symbols = list(getattr(args, "symbol", None) or ())
    errors = list(args.error or ())
    if not (words or paths or symbols or errors):
        raise ValueError("slices needs descriptive GOAL words, --path, --symbol or --error")
    limit = getattr(args, "slice_limit", None) or 5
    max_tokens = getattr(args, "max_prefix_tokens", None) or DEFAULT_MAX_PREFIX_TOKENS
    root = providers.resolver.repo(providers.store.root)
    aliases, shas, symbol_paths = expand_targets(providers.resolver, root, paths, symbols, args.max_commits)
    targets = set(paths) | aliases | symbol_paths
    deadline.check()

    # Stage 1: coarse deep funnel.
    providers.needles = needles(targets, shas, errors)
    providers.scheduled = True
    providers.load({"recordings", "operations", "commit_links", "session_digests"})
    plugin_hits = {}
    if providers.plugin_specs:
        providers.load_plugins(only_matching=True)
        for lead in providers.plugin_leads:
            if commit_rank.hits(words, lead.get("text") or "") or set(lead.get("paths") or ()) & targets:
                plugin_hits[lead.get("session")] = plugin_hits.get(lead.get("session"), 0) + 2
    scanned = providers.coverage.get("recordings", {})
    files, kept, funnel = shortlist(providers, words, targets, shas, errors, plugin_hits, limit)
    weight = idf(words, [_digest_text(r) for r in providers.tables.get("session_digests", [])])
    deadline.check()
    coverage = {"funnel": {**funnel, "recordings_scanned": scanned.get("files_scanned"),
                           "scan_complete": scanned.get("complete"), "recordings_shortlisted": len(files)}}
    query = {"goal": goal or None, "paths": sorted(paths), "historical_aliases": sorted(aliases),
             "symbols": symbols, "symbol_shas": shas[:20], "errors": errors}
    if not files:
        return {"schema_version": SCHEMA_VERSION, "query": query, "slices": [], "coverage": coverage}

    # Stage 2: full facts for the shortlist only.
    providers.reload_recordings(files)
    wanted = {"operations", "commit_links", "episodes", "summaries", "lineage", "custom_entries"}
    if symbols:
        wanted.add("edit_symbols")
    providers.load(wanted)
    leads = []
    if providers.plugin_specs:
        providers.load_plugins(only_matching=True)
        leads = list(providers.plugin_leads)
    deadline.check()
    ctx = Context(providers, words, weight, targets, shas, symbols, errors, root)
    episodes = list((providers.episodes or {}).get("by_id", {}).values())
    leads = _attach_leads(ctx, leads, episodes)
    scores = {ep.id: score_episode(ctx, ep, leads) for ep in episodes}
    found = arcs(ctx, episodes, scores)
    deadline.check()

    # Stages 3-5.
    best, rejected = {}, {}
    next_start = {}
    for ep in episodes:
        next_start.setdefault((ctx.recording_id(ep), ep.lane), []).append(_start(ep))
    for arc in found:
        rec, lane = arc["recording_id"], arc["lane"]
        if rec not in ctx.lineage:
            rejected["no_lineage"] = rejected.get("no_lineage", 0) + 1
            continue
        later = [s for s in next_start.get((rec, lane), []) if s > _end(arc["episodes"][-1])]
        arc_limit = min(later) if later else float("inf")
        for reason, order, entry in candidates(ctx, arc):
            ep_limit = min([s for s in next_start.get((rec, lane), []) if s > order] or [arc_limit])
            if entry is not None:
                row, kind = snap(ctx, rec, lane, entry, ep_limit, backward=True)
            else:
                anchor = _anchor_entry(ctx, rec, lane, order)
                row, kind = snap(ctx, rec, lane, anchor, ep_limit) if anchor else (None, "anchor_not_in_lineage")
            if row is None:
                rejected[kind] = rejected.get(kind, 0) + 1
                continue
            score, prefix = evaluate(ctx, arc, reason, row, kind, scores, max_tokens)
            key = arc["episodes"][0].request.get("independent_session") or rec
            item = {"arc": arc, "reason": reason, "row": row, "kind": kind, "score": score, "prefix": prefix}
            if key not in best or score["total"] > best[key]["score"]["total"]:
                best[key] = item
    chosen = sorted(best.values(), key=lambda i: -i["score"]["total"])[:limit]
    chosen.sort(key=lambda i: (i["row"].get("timestamp") or "", i["row"]["order"]))
    deadline.check()

    slices, wants = [], {}
    for item in chosen:
        slices.append(emit(ctx, item, max_tokens, targets))
        if getattr(args, "export_snapshots", False) and slices[-1]["as_of"]["dirty_paths"]:
            wants[(slices[-1]["recording_file"], item["arc"]["lane"])] = (
                set(slices[-1]["as_of"]["dirty_paths"]), item["row"]["order"])
    if getattr(args, "export_snapshots", False):
        texts = file_observations.snapshots_at(providers.recordings, providers.cache,
                                               providers.tables.get("operations", []), providers.repo_path, wants) \
            if wants else {}
        for item, out in zip(chosen, slices):
            found_text = texts.get((out["recording_file"], item["arc"]["lane"]), {})
            out["file_snapshots"] = {p: found_text[p] for p in out["as_of"]["dirty_paths"] if p in found_text}
            out["as_of"]["snapshot_missing"] = [p for p in out["as_of"]["dirty_paths"] if p not in found_text]
    coverage.update({"episodes": len(episodes), "arcs": len(found), "independent_sessions": len(best),
                     "candidates_rejected": rejected, "lineage": providers.coverage.get("lineage"),
                     "recordings": {k: v for k, v in providers.coverage.get("recordings", {}).items()
                                    if k in ("complete", "incomplete_reasons", "files_scanned")}})
    return {"schema_version": SCHEMA_VERSION, "query": query, "slices": slices, "coverage": coverage}


def emit(ctx, item, max_tokens, targets):
    arc, row = item["arc"], item["row"]
    rec = arc["recording_id"]
    chain = set(_ancestors(ctx.parents[rec], row["entry_id"]))
    anchor = as_of(ctx, rec, arc["lane"], row, chain)
    dirty, touched = state_at(ctx, rec, row, chain, anchor)
    eps = arc["episodes"]
    first = eps[0].request
    harness = ctx.harness.get(rec) or first.get("harness")
    complete = row.get("ancestry_status") == "complete"
    prefix = dict(item["prefix"])
    prefix["native_branch_eligible"] = bool(harness == "pi" and complete and not prefix["compactions_in_arc"]
                                            and prefix["est_tokens"] <= max_tokens
                                            and row.get("ancestry_basis") == "recorded")
    files = sorted(targets | touched)
    files = sorted(targets) + [p for p in files if p not in targets][:max(0, MAX_FILES_AT_X - len(targets))]
    anchor_public = {k: v for k, v in anchor.items() if not k.startswith("_")}
    anchor_public["dirty_paths"] = dirty
    return {
        "slice_id": "slice:" + hashlib.sha1(f"{rec}\x00{row['entry_id']}".encode()).hexdigest()[:8],
        "recording_file": rec, "harness": harness, "session": ctx.session.get(rec) or first.get("session"),
        "independent_session": first.get("independent_session"),
        "entry_id": row["entry_id"], "lane": arc["lane"], "order": row["order"], "timestamp": row.get("timestamp"),
        "cut_reason": item["reason"], "cut_kind": item["kind"],
        "arc": {"episode_ids": [ep.id for ep in eps],
                "start_entry_id": ctx.entry_of.get((rec, first.get("event_id"))),
                "end_entry_id": row["entry_id"], "matched_signals": arc["signals"][:MAX_SIGNALS],
                "first_request": (message_segments.prose(first) or "")[:200]},
        "prefix": prefix, "as_of": anchor_public, "files_at_x": files,
        "score": item["score"],
    }


TABLE_COLUMNS = ("slice_id", "timestamp", "harness", "cut", "tokens", "native", "score", "as_of", "entry_id", "request")


def table_rows(doc):
    return [{"slice_id": s["slice_id"], "timestamp": s["timestamp"], "harness": s["harness"],
             "cut": f"{s['cut_reason']}/{s['cut_kind']}", "tokens": s["prefix"]["est_tokens"],
             "native": s["prefix"]["native_branch_eligible"], "score": s["score"]["total"],
             "as_of": (s["as_of"].get("sha") or "")[:10], "entry_id": s["entry_id"],
             "request": s["arc"]["first_request"][:60]} for s in doc["slices"]]
