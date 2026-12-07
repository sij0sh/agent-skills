"""Shared incremental sidecar slice index (`$XDG_CACHE_HOME/remember/<repo>/slice-index/`).

Indexes closed/non-active recordings once per `(size, mtime_ns, inode)` into SQLite + FTS5
plus an optional append-only float16 passage embedding matrix (`embeddings.f16`).
Active/in-flight recordings are never persisted mid-turn; callers may pass them as
transient slices to merge at query time.
"""
import json
import os
import sqlite3
import tempfile
import time
from pathlib import Path

from ..core.budget import check
from ..core.options import DiscoveryOptions, ScanOptions
from ..core.util import canonical_path
from ..ingest.discovery import candidate_files
from ..ingest.reader import scan_file
from ..ingest.recording_scan import DiscoveryUnavailable, active_pi_files, current_sessions
from . import commit_links, custom_entries, lineage, operation_facts, session_slices, slice_cards, slice_passages

INDEX_SCHEMA_VERSION = 1
DEFAULT_MAX_CANDIDATES = 50000
DEAD_ROW_COMPACT_RATIO = 0.30

DDL = """
PRAGMA journal_mode=WAL;
PRAGMA synchronous=NORMAL;

CREATE TABLE IF NOT EXISTS meta (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS recordings (
    recording_id TEXT PRIMARY KEY,
    size INTEGER NOT NULL,
    mtime_ns INTEGER NOT NULL,
    inode INTEGER NOT NULL,
    harness TEXT,
    session TEXT,
    independent_session TEXT,
    started_at TEXT,
    indexed_at REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS slices (
    slice_id TEXT PRIMARY KEY,
    recording_id TEXT NOT NULL,
    session TEXT,
    independent_session TEXT,
    harness TEXT,
    leaf_entry_id TEXT NOT NULL,
    idx INTEGER NOT NULL,
    start_entry_id TEXT NOT NULL,
    end_entry_id TEXT NOT NULL,
    start_kind TEXT NOT NULL,
    end_kind TEXT NOT NULL,
    start_order INTEGER,
    end_order INTEGER,
    start_timestamp TEXT,
    end_timestamp TEXT,
    lane TEXT,
    entries INTEGER NOT NULL,
    bytes INTEGER NOT NULL,
    est_tokens INTEGER NOT NULL,
    ancestry_basis TEXT,
    closed INTEGER NOT NULL,
    first_request TEXT NOT NULL,
    card_json TEXT NOT NULL,
    entry_ids_json TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_slices_rec ON slices(recording_id);
CREATE INDEX IF NOT EXISTS idx_slices_ind ON slices(independent_session, start_entry_id);

CREATE TABLE IF NOT EXISTS slice_paths (
    slice_id TEXT NOT NULL,
    path TEXT NOT NULL,
    kind TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_slice_paths_path ON slice_paths(path);
CREATE INDEX IF NOT EXISTS idx_slice_paths_sid ON slice_paths(slice_id);

CREATE TABLE IF NOT EXISTS slice_commits (
    slice_id TEXT NOT NULL,
    sha TEXT NOT NULL,
    subject TEXT
);
CREATE INDEX IF NOT EXISTS idx_slice_commits_sha ON slice_commits(sha);
CREATE INDEX IF NOT EXISTS idx_slice_commits_sid ON slice_commits(slice_id);

CREATE TABLE IF NOT EXISTS slice_errors (
    slice_id TEXT NOT NULL,
    family TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_slice_errors_fam ON slice_errors(family);
CREATE INDEX IF NOT EXISTS idx_slice_errors_sid ON slice_errors(slice_id);

CREATE TABLE IF NOT EXISTS passages (
    passage_id INTEGER PRIMARY KEY AUTOINCREMENT,
    slice_id TEXT NOT NULL,
    passage_idx INTEGER NOT NULL,
    source_kind TEXT NOT NULL,
    text TEXT NOT NULL,
    char_len INTEGER NOT NULL,
    emb_row INTEGER
);
CREATE INDEX IF NOT EXISTS idx_passages_sid ON passages(slice_id);
CREATE INDEX IF NOT EXISTS idx_passages_emb ON passages(emb_row);

CREATE VIRTUAL TABLE IF NOT EXISTS passages_fts USING fts5(
    text,
    content='passages',
    content_rowid='passage_id',
    tokenize='porter unicode61'
);

CREATE TRIGGER IF NOT EXISTS passages_ai AFTER INSERT ON passages BEGIN
    INSERT INTO passages_fts(rowid, text) VALUES (new.passage_id, new.text);
END;
CREATE TRIGGER IF NOT EXISTS passages_ad AFTER DELETE ON passages BEGIN
    INSERT INTO passages_fts(passages_fts, rowid, text) VALUES('delete', old.passage_id, old.text);
END;
CREATE TRIGGER IF NOT EXISTS passages_au AFTER UPDATE OF text ON passages BEGIN
    INSERT INTO passages_fts(passages_fts, rowid, text) VALUES('delete', old.passage_id, old.text);
    INSERT INTO passages_fts(rowid, text) VALUES (new.passage_id, new.text);
END;
"""


def index_dir(store_path):
    return Path(store_path) / "slice-index"


def open_db(directory, reindex=False):
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True, mode=0o700)
    db_path = directory / "index.sqlite"
    emb_path = directory / "embeddings.f16"
    meta_path = directory / "embeddings.meta.json"
    if reindex:
        for p in (db_path, Path(str(db_path) + "-wal"), Path(str(db_path) + "-shm"), emb_path, meta_path):
            try:
                p.unlink()
            except FileNotFoundError:
                pass
    conn = sqlite3.connect(str(db_path), timeout=30.0)
    conn.row_factory = sqlite3.Row
    row = conn.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='meta'").fetchone()
    if row is not None:
        ver = conn.execute("SELECT value FROM meta WHERE key='schema_version'").fetchone()
        if ver is None or ver["value"] != str(INDEX_SCHEMA_VERSION):
            conn.close()
            return open_db(directory, reindex=True)
    conn.executescript(DDL)
    conn.execute("INSERT OR IGNORE INTO meta(key, value) VALUES ('schema_version', ?)", (str(INDEX_SCHEMA_VERSION),))
    conn.commit()
    return conn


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


def load_cards_and_rows(conn):
    """Load `(rows_by_sid, cards)` from the sidecar index."""
    rows_by_sid, cards = {}, []
    for r in conn.execute("SELECT * FROM slices").fetchall():
        d = dict(r)
        d["index"] = d.pop("idx")
        card = json.loads(d.pop("card_json"))
        d.pop("entry_ids_json", None)
        rows_by_sid[d["slice_id"]] = d
        cards.append(card)
    return rows_by_sid, cards


def search_passages_fts(conn, match_expr, exclude_kinds=(), weights=None):
    """Return `[(slice_id, passage_idx, source_kind, weighted_score)]` from `passages_fts`."""
    if not match_expr:
        return []
    weights = weights or {}
    sql = ("SELECT p.slice_id, p.passage_idx, p.source_kind, -bm25(passages_fts) AS score "
           "FROM passages_fts JOIN passages p ON p.passage_id = passages_fts.rowid "
           "WHERE passages_fts MATCH ?")
    params = [match_expr]
    if exclude_kinds:
        placeholders = ",".join("?" for _ in exclude_kinds)
        sql += f" AND p.source_kind NOT IN ({placeholders})"
        params.extend(exclude_kinds)
    try:
        rows = conn.execute(sql, params).fetchall()
    except sqlite3.OperationalError:
        return []
    out = []
    for r in rows:
        raw = float(r["score"])
        if raw <= 0:
            continue
        w = float(weights.get(r["source_kind"], 1.0))
        out.append((r["slice_id"], int(r["passage_idx"]), r["source_kind"], raw * w))
    return out


def fetch_passages_for_slices(conn, slice_ids):
    """`{slice_id: [{passage_id, passage_idx, source_kind, text, char_len, emb_row}]}`."""
    if not slice_ids:
        return {}
    out = {}
    sids = list(slice_ids)
    for start in range(0, len(sids), 500):
        chunk = sids[start:start + 500]
        placeholders = ",".join("?" for _ in chunk)
        rows = conn.execute(
            f"SELECT passage_id, slice_id, passage_idx, source_kind, text, char_len, emb_row "
            f"FROM passages WHERE slice_id IN ({placeholders}) ORDER BY slice_id, passage_idx",
            chunk,
        ).fetchall()
        for r in rows:
            out.setdefault(r["slice_id"], []).append(dict(r))
    return out


# ---------------------------------------------------------------- embeddings store (embeddings.f16)

def embedding_meta(directory):
    path = Path(directory) / "embeddings.meta.json"
    if not path.is_file():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _write_json_atomic(path, obj):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix="pending-")
    with os.fdopen(fd, "w", encoding="utf-8") as stream:
        json.dump(obj, stream, sort_keys=True)
    os.replace(tmp, path)


def unembedded_passages(conn, directory, model_name):
    """Return `[(passage_id, text)]` missing embeddings for `model_name`, resetting if model changed."""
    meta = embedding_meta(directory)
    emb_path = Path(directory) / "embeddings.f16"
    if meta and meta.get("model") != model_name:
        conn.execute("UPDATE passages SET emb_row = NULL")
        conn.commit()
        for p in (emb_path, Path(directory) / "embeddings.meta.json"):
            try:
                p.unlink()
            except FileNotFoundError:
                pass
    rows = conn.execute("SELECT passage_id, text FROM passages WHERE emb_row IS NULL ORDER BY passage_id").fetchall()
    return [(int(r["passage_id"]), r["text"]) for r in rows]


def append_embeddings(conn, directory, model_name, dim, passage_ids, flat_f16_bytes):
    """Append `len(passage_ids)` float16 rows to `embeddings.f16` and update `passages.emb_row`."""
    if not passage_ids:
        return 0
    directory = Path(directory)
    emb_path = directory / "embeddings.f16"
    meta_path = directory / "embeddings.meta.json"
    meta = embedding_meta(directory) or {"version": 1, "model": model_name, "dim": dim, "total_rows": 0}
    start_row = int(meta.get("total_rows", 0))
    expected_bytes = len(passage_ids) * dim * 2
    if len(flat_f16_bytes) != expected_bytes:
        raise ValueError(f"Expected {expected_bytes} bytes for {len(passage_ids)}x{dim} float16, got {len(flat_f16_bytes)}")
    with open(emb_path, "ab") as stream:
        stream.write(flat_f16_bytes)
    updates = [(start_row + i, pid) for i, pid in enumerate(passage_ids)]
    conn.executemany("UPDATE passages SET emb_row = ? WHERE passage_id = ?", updates)
    conn.commit()
    meta.update({"model": model_name, "dim": dim, "total_rows": start_row + len(passage_ids)})
    _write_json_atomic(meta_path, meta)
    return start_row


def indexed_embedding_rows(conn, exclude_kinds=()):
    """Return `[(slice_id, passage_idx, source_kind, emb_row)]` for all embedded live passages."""
    sql = "SELECT slice_id, passage_idx, source_kind, emb_row FROM passages WHERE emb_row IS NOT NULL"
    params = []
    if exclude_kinds:
        placeholders = ",".join("?" for _ in exclude_kinds)
        sql += f" AND source_kind NOT IN ({placeholders})"
        params.extend(exclude_kinds)
    sql += " ORDER BY emb_row"
    return [(r["slice_id"], int(r["passage_idx"]), r["source_kind"], int(r["emb_row"]))
            for r in conn.execute(sql, params).fetchall()]


def recordings_for_targets(conn, paths=(), shas=(), errors=()):
    """Fast structural lookup across the full archive (used by Phase 2 query consolidation)."""
    sids = set()
    for p in paths:
        for r in conn.execute("SELECT slice_id FROM slice_paths WHERE path = ?", (p.lower(),)).fetchall():
            sids.add(r[0])
    for sha in shas:
        low = sha.lower()
        for r in conn.execute("SELECT slice_id, sha FROM slice_commits WHERE sha LIKE ?", (low[:12] + "%",)).fetchall():
            if r[1].startswith(low) or low.startswith(r[1]):
                sids.add(r[0])
    for err in errors:
        low = " ".join(err.split()).lower()[:120]
        if low:
            for r in conn.execute("SELECT slice_id, family FROM slice_errors").fetchall():
                if low in r[1] or r[1][:120] in low:
                    sids.add(r[0])
    if not sids:
        return []
    recs = set()
    sids_list = list(sids)
    for start in range(0, len(sids_list), 500):
        chunk = sids_list[start:start + 500]
        placeholders = ",".join("?" for _ in chunk)
        for r in conn.execute(f"SELECT DISTINCT recording_id FROM slices WHERE slice_id IN ({placeholders})", chunk):
            recs.add(r[0])
    return sorted(recs)


def _quote_fts(text):
    return '"' + text.replace('"', '""') + '"'


def _should_use_index(args, store, exclude_files=()):
    """True when `index.sqlite` already exists OR archive size exceeds `args.max_recordings`."""
    db_path = index_dir(store.path) / "index.sqlite"
    if db_path.is_file():
        return True
    try:
        groups, _ = _discover_all(args, store.root)
    except DiscoveryUnavailable:
        return False
    excluded = {canonical_path(p) for p in exclude_files}
    total = sum(1 for _, files, _ in groups for p in files if canonical_path(p) not in excluded)
    return total > getattr(args, "max_recordings", 25)


def recordings_for_investigate(args, providers, deadline, words, paths=(), shas=(), errors=(),
                               exclude_files=()):
    """Phase 2 candidate lookup for `investigate`/`checkpoint`: structural seeds + non-read_content FTS5."""
    if not _should_use_index(args, providers.store, exclude_files):
        return {}, {}
    conn, stats, _ = sync(args, providers, deadline, extra_excludes=exclude_files)
    try:
        hits = {}
        for rec in recordings_for_targets(conn, paths=paths, shas=shas, errors=errors):
            hits[rec] = hits.get(rec, 0) + 10
        terms = [t for t in dict.fromkeys([*words, *paths]) if t and any(ch.isalnum() for ch in t)]
        if terms:
            expr = " OR ".join(_quote_fts(t) for t in terms[:24])
            fts_hits = search_passages_fts(conn, expr, exclude_kinds=("read_content",))
            if fts_hits:
                rec_of = {r["slice_id"]: r["recording_id"]
                          for r in conn.execute("SELECT slice_id, recording_id FROM slices").fetchall()}
                best_by_rec = {}
                for sid, _, _, sc in fts_hits:
                    rec = rec_of.get(sid)
                    if rec and sc > best_by_rec.get(rec, 0.0):
                        best_by_rec[rec] = sc
                for rec, sc in best_by_rec.items():
                    hits[rec] = hits.get(rec, 0) + max(1, min(8, int(round(sc))))
        return hits, stats
    finally:
        conn.close()


def recordings_for_target(args, providers, deadline, paths, exclude_files=()):
    """Phase 2 exact structural lookup for `inspect`/`activity`/`signals` (zero fuzzy matching)."""
    if not _should_use_index(args, providers.store, exclude_files):
        return [], {}
    conn, stats, _ = sync(args, providers, deadline, extra_excludes=exclude_files)
    try:
        return recordings_for_targets(conn, paths=paths), stats
    finally:
        conn.close()


def recordings_for_commit(args, providers, deadline, sha):
    """Phase 2 exact commit SHA lookup for `trace`."""
    if not _should_use_index(args, providers.store):
        return [], {}
    conn, stats, _ = sync(args, providers, deadline)
    try:
        return recordings_for_targets(conn, shas=[sha]), stats
    finally:
        conn.close()
