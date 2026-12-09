"""Shared incremental sidecar slice index (`$XDG_CACHE_HOME/remember/<repo>/slice-index/`).

Indexes closed/non-active recordings once per `(size, mtime_ns, inode)` into SQLite + FTS5
plus an optional append-only float16 passage embedding matrix (`embeddings.f16`).
Active/in-flight recordings are never persisted mid-turn; callers may pass them as
transient slices to merge at query time.
"""
import json
import os
import time

from ..core.budget import check
from ..core.options import DiscoveryOptions, ScanOptions
from ..core.util import canonical_path
from ..ingest.discovery import candidate_files
from ..ingest.reader import scan_file
from ..ingest.recording_scan import DiscoveryUnavailable, active_pi_files, current_sessions
from . import commit_links, custom_entries, lineage, operation_facts, session_slices, slice_cards, slice_passages
from .slice_index_query import (  # noqa: F401
    _quote_fts,
    _should_use_index,
    _write_json_atomic,
    append_embeddings,
    embedding_meta,
    fetch_passages_for_slices,
    indexed_embedding_rows,
    load_cards_and_rows,
    recordings_for_commit,
    recordings_for_investigate,
    recordings_for_target,
    recordings_for_targets,
    search_passages_fts,
    unembedded_passages,
)
from .slice_index_schema import (  # noqa: F401
    DDL,
    DEAD_ROW_COMPACT_RATIO,
    DEFAULT_MAX_CANDIDATES,
    INDEX_SCHEMA_VERSION,
    index_dir,
    open_db,
)


def _stat_info(path):
    try:
        st = os.stat(path)
        return st.st_size, st.st_mtime_ns, st.st_ino
    except OSError:
        return None


def _build_slices_for_recording(recording, providers, root, commit_cache, now):
    """Project one scanned recording into `(slice_rows, cards_by_sid, passages_by_sid, members)`."""
    events = recording.get("events") or []
    rec_id = events[0].get("recording_id") if events else recording["file"]
    providers.roots[rec_id] = recording.get("root")
    providers.roots[recording["file"]] = recording.get("root")
    for ev in events:
        ev["repo_path"] = providers.repo_path(ev)

    l_rows = lineage.rows_for(recording)
    ops_rows, _ = operation_facts.operations([recording], providers.cache)
    witness_rows = commit_links.witnesses([recording], providers.resolver, providers.cache, root)
    custom_rows, _ = custom_entries.build([recording], providers.cache)

    stamps = sorted(e["timestamp"] for e in events if e.get("timestamp"))
    ind = next((e.get("independent_session") for e in events if e.get("independent_session")), None) \
        or recording.get("session") or rec_id
    sess_meta = [{"recording_id": rec_id, "session": recording.get("session"), "independent_session": ind,
                  "harness": recording.get("harness"), "started_at": stamps[0] if stamps else None}]
    s_rows, members, _ = session_slices.build(l_rows, sess_meta, now=now)

    by_entry_events = {}
    entry_of = {}
    for ev in events:
        key = slice_cards.entry_key(ev)
        entry_of[ev.get("event_id")] = key
        by_entry_events.setdefault(key, []).append(ev)

    def map_ops(rows, keys):
        out = {}
        for r in rows:
            entry = next((entry_of.get(r.get(k)) for k in keys if r.get(k)), None)
            if entry is not None:
                out.setdefault(entry, []).append(r)
        return out

    ops_by_entry = map_ops(ops_rows, ("call_event_id", "result_event_id"))
    wit_by_entry = map_ops(witness_rows, ("event_id",))
    cust_by_entry = {}
    for r in custom_rows:
        cust_by_entry.setdefault(r.get("entry_id"), []).append(r)

    def repo_path_fn(op):
        return providers.repo_path(op) if op.get("path_location") == "repository" else None

    def commit_fn(sha):
        if sha not in commit_cache:
            if root:
                from .session_digests import commit_details
                msg, paths = commit_details(providers.resolver, root, sha)
            else:
                msg, paths = None, []
            commit_cache[sha] = (msg or "", list(paths))
        return commit_cache[sha]

    cards, passages = {}, {}
    for row in s_rows:
        sid = row["slice_id"]
        entries = members[sid]
        sl_events = sorted([e for ent in entries for e in by_entry_events.get(ent, ())],
                           key=lambda e: e.get("order") or 0)
        sl_ops = list({op.get("operation_id") or id(op): op
                       for ent in entries for op in ops_by_entry.get(ent, ())}.values())
        sl_wit = [w for ent in entries for w in wit_by_entry.get(ent, ())]
        sl_cust = [c for ent in entries for c in cust_by_entry.get(ent, ())]

        first_req = next((e for e in sl_events if e.get("kind") == "user_message"), None)
        if first_req is not None:
            from . import message_segments
            row["first_request"] = slice_cards.clip(message_segments.prose(first_req), 200)
        else:
            row["first_request"] = ""

        cards[sid] = slice_cards.build(row, sl_events, sl_ops, sl_wit, commit_fn, sl_cust,
                                       repo_path_fn, providers.cache)
        passages[sid] = slice_passages.build(row, sl_events, sl_ops, sl_wit, commit_fn, sl_cust,
                                             repo_path_fn, providers.cache)
    return {"recording": recording, "recording_id": rec_id, "independent_session": ind,
            "started_at": stamps[0] if stamps else None, "slices": s_rows,
            "cards": cards, "passages": passages, "members": members}


def _delete_recording(conn, rec_id):
    sids = [r[0] for r in conn.execute("SELECT slice_id FROM slices WHERE recording_id = ?", (rec_id,)).fetchall()]
    for sid in sids:
        conn.execute("DELETE FROM slice_paths WHERE slice_id = ?", (sid,))
        conn.execute("DELETE FROM slice_commits WHERE slice_id = ?", (sid,))
        conn.execute("DELETE FROM slice_errors WHERE slice_id = ?", (sid,))
        conn.execute("DELETE FROM passages WHERE slice_id = ?", (sid,))
    conn.execute("DELETE FROM slices WHERE recording_id = ?", (rec_id,))
    conn.execute("DELETE FROM recordings WHERE recording_id = ?", (rec_id,))


def _drop_subsumed_in_db(conn, independent_session):
    """Enforce fork subsumption incrementally across recordings sharing an independent_session."""
    rows = conn.execute(
        "SELECT slice_id, start_entry_id, end_entry_id, entry_ids_json FROM slices WHERE independent_session = ?",
        (independent_session,),
    ).fetchall()
    groups = {}
    for r in rows:
        groups.setdefault(r["start_entry_id"], []).append(r)
    to_drop = set()
    for grp in groups.values():
        if len(grp) < 2:
            continue
        sets = {r["slice_id"]: set(json.loads(r["entry_ids_json"])) for r in grp}
        for r in grp:
            sid = r["slice_id"]
            mine = sets[sid]
            if any(o["slice_id"] != sid and o["slice_id"] not in to_drop
                   and len(sets[o["slice_id"]]) > len(mine) and r["end_entry_id"] in sets[o["slice_id"]]
                   for o in grp):
                to_drop.add(sid)
    for sid in to_drop:
        conn.execute("DELETE FROM slice_paths WHERE slice_id = ?", (sid,))
        conn.execute("DELETE FROM slice_commits WHERE slice_id = ?", (sid,))
        conn.execute("DELETE FROM slice_errors WHERE slice_id = ?", (sid,))
        conn.execute("DELETE FROM passages WHERE slice_id = ?", (sid,))
        conn.execute("DELETE FROM slices WHERE slice_id = ?", (sid,))


def _upsert_recording(conn, built, stat_tuple, now):
    rec_id = built["recording_id"]
    _delete_recording(conn, rec_id)
    size, mtime_ns, inode = stat_tuple
    rec = built["recording"]
    conn.execute(
        "INSERT INTO recordings(recording_id, size, mtime_ns, inode, harness, session, "
        "independent_session, started_at, indexed_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (rec_id, size, mtime_ns, inode, rec.get("harness"), rec.get("session"),
         built["independent_session"], built["started_at"], now),
    )
    touched_ind = set()
    for row in built["slices"]:
        sid = row["slice_id"]
        card = built["cards"][sid]
        entries = built["members"][sid]
        existing = conn.execute("SELECT recording_id FROM slices WHERE slice_id = ?", (sid,)).fetchone()
        if existing is not None:
            continue  # earliest recording already owns this slice_id
        conn.execute(
            "INSERT INTO slices(slice_id, recording_id, session, independent_session, harness, leaf_entry_id, "
            "idx, start_entry_id, end_entry_id, start_kind, end_kind, start_order, end_order, "
            "start_timestamp, end_timestamp, lane, entries, bytes, est_tokens, ancestry_basis, "
            "closed, first_request, card_json, entry_ids_json) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (sid, rec_id, row.get("session"), row.get("independent_session"), row.get("harness"),
             row["leaf_entry_id"], row["index"], row["start_entry_id"], row["end_entry_id"],
             row["start_kind"], row["end_kind"], row.get("start_order"), row.get("end_order"),
             row.get("start_timestamp"), row.get("end_timestamp"), row.get("lane"),
             row["entries"], row["bytes"], row["est_tokens"], row.get("ancestry_basis"),
             row["closed"], row.get("first_request") or "",
             json.dumps(card, sort_keys=True), json.dumps(entries)),
        )
        touched_ind.add(row.get("independent_session"))
        edited_set = set(card.get("edited") or ())
        for p in edited_set:
            conn.execute("INSERT INTO slice_paths(slice_id, path, kind) VALUES (?, ?, 'edit')", (sid, p.lower()))
        for p in card.get("read") or ():
            if p not in edited_set:
                conn.execute("INSERT INTO slice_paths(slice_id, path, kind) VALUES (?, ?, 'read')", (sid, p.lower()))
        for c in card.get("commits") or ():
            sha = (c.get("sha") or "").lower()
            if sha:
                conn.execute("INSERT INTO slice_commits(slice_id, sha, subject) VALUES (?, ?, ?)",
                             (sid, sha, c.get("message") or ""))
            for cp in c.get("paths") or ():
                conn.execute("INSERT INTO slice_paths(slice_id, path, kind) VALUES (?, ?, 'commit_path')",
                             (sid, cp.lower()))
        for fam in card.get("errors") or ():
            conn.execute("INSERT INTO slice_errors(slice_id, family) VALUES (?, ?)", (sid, fam.lower()))
        for pas in built["passages"][sid]:
            conn.execute(
                "INSERT INTO passages(slice_id, passage_idx, source_kind, text, char_len, emb_row) "
                "VALUES (?, ?, ?, ?, ?, NULL)",
                (sid, pas["passage_idx"], pas["source_kind"], pas["text"], pas["char_len"]),
            )
    for ind in touched_ind:
        if ind:
            _drop_subsumed_in_db(conn, ind)


def _discover_all(args, store_root):
    """Discover all project-matched recordings without the 100-recording cap."""
    max_cand = max(getattr(args, "max_candidates", DEFAULT_MAX_CANDIDATES), DEFAULT_MAX_CANDIDATES)
    scope = {"duplicates_skipped": 0}
    options = DiscoveryOptions(
        files=tuple(getattr(args, "recordings", None) or ()),
        harness="auto",
        project=store_root,
        max_files=max_cand,
        max_candidates=max_cand,
        max_record_bytes=getattr(args, "max_record_bytes", 2 * 1024 * 1024),
        also_roots=tuple(getattr(args, "project_root", None) or ())
        + tuple(m.partition("=")[0] for m in getattr(args, "root_map", None) or ()),
    )
    try:
        groups = candidate_files(options, scope)
    except ValueError as error:
        raise DiscoveryUnavailable(str(error)) from None
    return groups, scope


def _resolve_independent_session(recording, known_by_file):
    seen, cur = set(), recording
    while cur is not None:
        parent = cur.get("parent_session")
        if not parent:
            return cur.get("session") or cur["file"]
        if parent in seen:
            return parent
        seen.add(parent)
        if parent in known_by_file:
            return known_by_file[parent]
        break
    return recording.get("parent_session") or recording.get("session") or recording["file"]


def sync(args, providers, deadline, reindex=False, extra_excludes=()):
    """Incrementally sync all non-active project recordings into `slice-index/index.sqlite`.

    Returns `(conn, stats, transient)` where `transient` is empty unless `--include-current`
    matched an in-flight active recording.
    """
    conn = open_db(index_dir(providers.store.path), reindex=reindex)
    root = providers.resolver.repo(providers.store.root)
    now = time.time()
    try:
        groups, scope = _discover_all(args, providers.store.root)
    except DiscoveryUnavailable:
        stats = {"recordings_total": 0, "recordings_indexed": 0, "recordings_reused": 0,
                 "recordings_pruned": 0, "scan_complete": False, "discovery_unavailable": True}
        return conn, stats, []

    excluded_ids = current_sessions(args)
    extra_canon = {canonical_path(p) for p in extra_excludes}
    auto_pi = set() if getattr(args, "include_current", False) else {
        canonical_path(p) for p in active_pi_files(groups, args)
    }

    candidates = []  # [(harness, path, stat_tuple)]
    for harness, files, _ in groups:
        for path in files:
            canon = canonical_path(path)
            if canon in auto_pi or canon in extra_canon or path in excluded_ids or canon in excluded_ids:
                continue
            st = _stat_info(path)
            if st is not None:
                candidates.append((harness, path, st))

    existing = {r["recording_id"]: (r["size"], r["mtime_ns"], r["inode"], r["independent_session"], r["session"])
                for r in conn.execute("SELECT recording_id, size, mtime_ns, inode, independent_session, session "
                                      "FROM recordings").fetchall()}
    live_paths = {path for _, path, _ in candidates}
    pruned = 0
    for rec_id in list(existing):
        if rec_id not in live_paths:
            _delete_recording(conn, rec_id)
            pruned += 1
    if pruned:
        conn.commit()

    known_ind = {rec_id: info[3] for rec_id, info in existing.items() if info[3]}
    known_sess = {info[4]: info[3] for info in existing.values() if info[4] and info[3]}

    stale = [(h, p, st) for h, p, st in candidates
             if existing.get(p, (None, None, None))[:3] != st]
    reused = len(candidates) - len(stale)

    # Sort oldest first so fork parents resolve independent_session before children.
    stale.sort(key=lambda item: (item[2][1], item[1]))
    commit_cache = {}
    indexed = 0
    max_scan = getattr(args, "max_scan_bytes", 256 * 1024 * 1024)
    max_events = getattr(args, "max_events", 100000)
    max_rec = getattr(args, "max_record_bytes", 2 * 1024 * 1024)
    bytes_used = 0
    scan_complete = scope.get("discovery_complete", True)

    for harness, path, st in stale:
        check()
        # Allow at least one file per batch even if huge, up to max_scan total per sync.
        if bytes_used >= max_scan and indexed > 0:
            scan_complete = False
            break
        counters = {"files_scanned": 0, "bytes_scanned": 0, "records_scanned": 0, "oversized_records": 0,
                    "malformed_records": 0, "unknown_records": 0, "ignored_items": 0, "duplicates_skipped": 0,
                    "scan_complete": True, "unpaired_results": 0, "calls_without_result": 0,
                    "ambiguous_call_ids": 0, "ancestry_unknown": 0, "ancestry_cycles": 0,
                    "events_projected": 0, "text_bytes_stored": 0, "text_truncated_events": 0,
                    "text_bytes_omitted": 0, "text_complete": True, "representation_variants": 0,
                    "recordings_with_parent": 0, "records_unrepresented": 0, "items_interpreted": 0,
                    "interpretation_unsupported": 0, "interpretation_gaps": 0,
                    "tail_alignment_bytes": 0, "tail_alignment_skipped": 0}
        text_cap = max(8 * 1024 * 1024, min(st[0] + 1024 * 1024, 64 * 1024 * 1024))
        scan_opt = ScanOptions(harness=harness, max_record_bytes=max_rec,
                               max_scan_bytes=max(st[0] + 1024 * 1024, max_scan),
                               max_events=max_events, max_text_bytes=text_cap)
        recording = scan_file(path, scan_opt, counters)
        bytes_used += counters["bytes_scanned"]
        sess = recording.get("session")
        if {sess, recording["file"]} & excluded_ids:
            continue
        parent = recording.get("parent_session")
        ind = known_ind.get(parent) or known_sess.get(parent) or _resolve_independent_session(recording, known_ind)
        if ind in excluded_ids:
            continue
        known_ind[recording["file"]] = ind
        if sess:
            known_sess[sess] = ind
        for ev in recording.get("events") or []:
            ev["independent_session"] = ind
        built = _build_slices_for_recording(recording, providers, root, commit_cache, now)
        _upsert_recording(conn, built, st, now)
        indexed += 1
        if indexed % 50 == 0:
            conn.commit()
    conn.commit()

    total_slices = conn.execute("SELECT COUNT(*) FROM slices").fetchone()[0]
    total_passages = conn.execute("SELECT COUNT(*) FROM passages").fetchone()[0]
    stats = {
        "recordings_total": len(candidates),
        "recordings_indexed": indexed,
        "recordings_reused": reused,
        "recordings_pruned": pruned,
        "slices_indexed": total_slices,
        "passages_indexed": total_passages,
        "scan_complete": scan_complete,
    }
    return conn, stats, []
