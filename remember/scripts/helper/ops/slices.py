"""Historic session slices: `remember slices` emits a HistoricSliceSet v2 for frozen-history interrogation.

A slice is a fixed span (`session_slices`): a leaf chain cut at its compactions, ending
where the recording stops. Nothing is snapped or scored as a cut point; relevance is
decided per slice:

1. Funnel: expand target paths over Git renames (and --symbol pickaxe SHAs), scan the deep
   archive with byte needles, score `session_digests` with IDF goal words, keep the top
   independent sessions (plus the earliest match), then reload only those recordings.
2. Project every slice into a Slice Card (`facts/slice_cards.py`); finished slices are
   immutable, so their cards are cached under the workspace cache (`slice-cards/`).
3. Rank cards with orthogonal specialists (structural + FTS5 BM25F) fused by RRF with a
   Best-of-N union (`ops/slice_rank.py`); no specialist match means no slices.

Each winner carries its Git anchor `as_of`, the dirty paths at its end and, on request,
their exact text. Deterministic: no LLM calls, no repository writes, no live-disk contents.
"""
import json
import math
import os
import tempfile

from ..facts import file_observations, message_segments, session_slices, slice_cards
from ..facts.session_digests import commit_details
from ..git import file_history
from . import commit_rank, slice_rank

SCHEMA_VERSION = 2
DEFAULT_MAX_PREFIX_TOKENS = 48_000
SHORTLIST_FACTOR = 3
MAX_FILES_AT_X = 40
SUMMARY_FUNNEL_CHARS = 4000


def _op_path(providers, op):
    if op.get("path_location") == "repository":
        return providers.repo_path(op)
    return None


# ---------------------------------------------------------------- funnel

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
    summaries = {}  # compaction summaries carry the densest rationale; the digest omits them
    for event in providers.tables.get("events", []):
        if event.get("kind") == "summary" and event.get("text"):
            summaries[event.get("session")] = summaries.get(event.get("session"), "") + " " + \
                str(event["text"])[:SUMMARY_FUNNEL_CHARS].lower()
    texts = {row["session"]: _digest_text(row) + summaries.get(row["session"], "") for row in digests}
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


# ---------------------------------------------------------------- slice facts

class Context:
    """Recorded facts for the shortlisted recordings, indexed by slice entry."""

    def __init__(self, providers, root):
        self.providers, self.root = providers, root
        tables = providers.tables
        self.lineage = {}
        for row in tables.get("lineage", []):
            if row.get("ancestry_status") == "complete":
                self.lineage.setdefault(row["recording_id"], {})[row["entry_id"]] = row
        self.entry_of, self.events = {}, {}
        for recording in providers.recordings:
            for event in recording["events"]:
                rec = event.get("recording_id")
                key = slice_cards.entry_key(event)
                self.entry_of[(rec, event.get("event_id"))] = key
                self.events.setdefault((rec, key), []).append(event)
        self.ops = self._by_entry(tables.get("operations", []), ("call_event_id", "result_event_id"))
        self.witnesses = self._by_entry(tables.get("commit_links", []), ("event_id",))
        self.customs = {}
        for row in tables.get("custom_entries", []):
            self.customs.setdefault((row.get("recording_id"), row.get("entry_id")), []).append(row)
        self.commits = {}

    def _by_entry(self, rows, keys):
        out = {}
        for row in rows:
            rec = row.get("recording_id")
            entry = next((self.entry_of.get((rec, row.get(k))) for k in keys if row.get(k)), None)
            if entry is not None:
                out.setdefault((rec, entry), []).append(row)
        return out

    def gather(self, rec, entries, table):
        return [row for entry in entries for row in table.get((rec, entry), ())]

    def commit(self, sha):
        if sha not in self.commits:
            message, paths = commit_details(self.providers.resolver, self.root, sha) if self.root else (None, [])
            self.commits[sha] = (message or "", list(paths))
        return self.commits[sha]


def card_path(providers, row):
    return providers.store.path / "slice-cards" / f"{row['slice_id'][6:]}-v{slice_cards.VERSION}.json"


def card_for(ctx, row, entries):
    """The cached card of a closed slice, else a fresh projection (cached when closed)."""
    path = card_path(ctx.providers, row)
    if row["closed"]:
        try:
            card = json.loads(path.read_text(encoding="utf-8"))
            if card.get("version") == slice_cards.VERSION and card.get("slice_id") == row["slice_id"]:
                return card, True
        except (OSError, ValueError):
            pass
    rec = row["recording_id"]
    events = sorted(ctx.gather(rec, entries, ctx.events), key=lambda e: e.get("order") or 0)
    ops = list({op.get("operation_id") or id(op): op for op in ctx.gather(rec, entries, ctx.ops)}.values())
    card = slice_cards.build(row, events, ops, ctx.gather(rec, entries, ctx.witnesses), ctx.commit,
                             ctx.gather(rec, entries, ctx.customs),
                             lambda op: _op_path(ctx.providers, op), ctx.providers.cache)
    if row["closed"]:
        _write(path, card)
    return card, False


def _write(path, card):
    try:
        path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        fd, name = tempfile.mkstemp(dir=path.parent, prefix="pending-")
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            json.dump(card, stream, sort_keys=True)
        os.replace(name, path)
    except OSError:
        pass  # a cache that cannot be written only costs a rebuild


# ---------------------------------------------------------------- historical state

def as_of(ctx, row, chain):
    """Git anchor for the slice end: latest resolved witnessed commit on root..end, else the commit before its time."""
    rec, end = row["recording_id"], row["end_order"] or 0
    best = None
    for entry in chain:
        for w in ctx.witnesses.get((rec, entry), ()):
            if w.get("failed") or w.get("object_resolved") != "true" or (w.get("order") or 0) > end:
                continue
            if best is None or (w.get("order") or 0) > (best.get("order") or 0):
                best = w
    if best is not None:
        return {"sha": best["sha"], "basis": "witnessed_commit", "object_resolved": True,
                "reachable_from_head": best.get("reachable_from_head") == "true", "_order": best.get("order")}
    stamp = row.get("end_timestamp")
    if ctx.root and stamp:
        found = (ctx.providers.resolver.run(ctx.root, "rev-list", "-n", "1", f"--before={stamp}", "HEAD") or "").strip()
        if found:
            return {"sha": found, "basis": "timestamp_inferred", "object_resolved": True, "_order": None}
    return {"sha": None, "basis": "unavailable", "object_resolved": False, "_order": None}


def state_at(ctx, row, chain, anchor, entries):
    """(dirty paths on root..end after the anchor commit, paths the slice itself read or edited)."""
    dirty, files = set(), set()
    since, members = anchor.get("_order"), set(entries)
    rec = row["recording_id"]
    for entry in chain:
        for op in ctx.ops.get((rec, entry), ()):
            path = _op_path(ctx.providers, op)
            if not path:
                continue
            if entry in members and op.get("action") in ("file_read", "file_edit"):
                files.add(path)
            if op.get("action") == "file_edit" and op.get("outcome") == "succeeded" and \
                    (since is None or (op.get("order") or 0) > since):
                dirty.add(path)
    return sorted(dirty), files


# ---------------------------------------------------------------- driver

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

    # Funnel: coarse deep scan, shortlist independent sessions.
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
    files, _, funnel = shortlist(providers, words, targets, shas, errors, plugin_hits, limit)
    deadline.check()
    coverage = {"funnel": {**funnel, "recordings_scanned": scanned.get("files_scanned"),
                           "scan_complete": scanned.get("complete"), "recordings_shortlisted": len(files)}}
    query = {"goal": goal or None, "paths": sorted(paths), "historical_aliases": sorted(aliases),
             "symbols": symbols, "symbol_shas": shas[:20], "errors": errors}
    if not files:
        coverage["none_found"] = True
        return {"schema_version": SCHEMA_VERSION, "query": query, "slices": [], "coverage": coverage}

    # Slices and cards for the shortlist only.
    providers.reload_recordings(files)
    providers.load({"operations", "commit_links", "session_slices", "custom_entries"})
    deadline.check()
    ctx = Context(providers, root)
    rows = {row["slice_id"]: row for row in providers.tables.get("session_slices", [])}
    cards, cached = [], 0
    for sid, row in rows.items():
        card, hit = card_for(ctx, row, providers.slice_members[sid])
        cards.append(card)
        cached += hit
        deadline.check()

    ranked = slice_rank.rank(slice_rank.Query(goal, words, targets, shas, symbols, errors), cards, limit)
    ranked.sort(key=lambda item: (rows[item[0]["slice_id"]].get("end_timestamp") or "", item[0]["slice_id"]))
    out = []
    for card, relevance in ranked:
        row = rows[card["slice_id"]]
        out.append(emit(ctx, row, providers.slice_members[row["slice_id"]], card, relevance, targets, max_tokens,
                        getattr(args, "cards", False), getattr(args, "export_snapshots", False)))
    coverage.update({"slices": len(rows), "cards_cached": cached, "none_found": not out,
                     "session_slices": providers.coverage.get("session_slices"),
                     "lineage": providers.coverage.get("lineage"),
                     "recordings": {k: v for k, v in providers.coverage.get("recordings", {}).items()
                                    if k in ("complete", "incomplete_reasons", "files_scanned")}})
    return {"schema_version": SCHEMA_VERSION, "query": query, "slices": out, "coverage": coverage}


def emit(ctx, row, entries, card, relevance, targets, max_tokens, with_card, with_snapshots):
    rec = row["recording_id"]
    chain = session_slices.ancestors(ctx.lineage.get(rec, {}), row["end_entry_id"])
    anchor = as_of(ctx, row, chain)
    dirty, touched = state_at(ctx, row, chain, anchor, entries)
    files = sorted(targets) + sorted(touched - targets)[:max(0, MAX_FILES_AT_X - len(targets))]
    anchor_public = {k: v for k, v in anchor.items() if not k.startswith("_")}
    anchor_public["dirty_paths"] = dirty
    first = next((e for entry in entries for e in ctx.events.get((rec, entry), ())
                  if e.get("kind") == "user_message"), None)
    item = {
        "slice_id": row["slice_id"], "recording_file": rec, "harness": row.get("harness"),
        "session": row.get("session"), "independent_session": row.get("independent_session"),
        "leaf_entry_id": row["leaf_entry_id"], "index": row["index"],
        "start_entry_id": row["start_entry_id"], "end_entry_id": row["end_entry_id"],
        "start_kind": row["start_kind"], "end_kind": row["end_kind"], "closed": bool(row["closed"]),
        "start_timestamp": row.get("start_timestamp"), "end_timestamp": row.get("end_timestamp"),
        "est_tokens": row["est_tokens"],
        "native_branch_eligible": bool(row.get("harness") == "pi" and row.get("ancestry_basis") == "recorded"
                                       and row["est_tokens"] <= max_tokens),
        "first_request": slice_cards.clip(message_segments.prose(first) if first else "", 200),
        "as_of": anchor_public, "files_at_x": files, "relevance": relevance,
    }
    if with_snapshots:
        found = file_observations.snapshots_at(
            ctx.providers.recordings, ctx.providers.cache, ctx.providers.tables.get("operations", []),
            ctx.providers.repo_path, {(rec, row.get("lane")): (set(dirty), row["end_order"])}) if dirty else {}
        texts = found.get((rec, row.get("lane")), {})
        item["file_snapshots"] = {p: texts[p] for p in dirty if p in texts}
        item["as_of"]["snapshot_missing"] = [p for p in dirty if p not in texts]
    if with_card:
        item["card"] = {k: card[k] for k in ("fields", "priors", "skeleton")}
    return item


TABLE_COLUMNS = ("slice_id", "end_timestamp", "harness", "span", "tokens", "native", "score", "channels",
                 "as_of", "request")


def table_rows(doc):
    return [{"slice_id": s["slice_id"], "end_timestamp": s["end_timestamp"], "harness": s["harness"],
             "span": f"{s['start_kind']}#{s['index']}->{s['end_kind']}", "tokens": s["est_tokens"],
             "native": s["native_branch_eligible"], "score": s["relevance"]["score"],
             "channels": ",".join(sorted(s["relevance"]["channels"])),
             "as_of": (s["as_of"].get("sha") or "")[:10], "request": s["first_request"][:60]}
            for s in doc["slices"]]
