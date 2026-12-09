"""Query, FTS5 search, and embedding-store helpers for the sidecar slice index."""
import json
import os
import sqlite3
import tempfile
from pathlib import Path

from ..core.util import canonical_path
from ..ingest.recording_scan import DiscoveryUnavailable
from .slice_index_schema import index_dir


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
    from .slice_index import _discover_all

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
    from .slice_index import sync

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
    from .slice_index import sync

    if not _should_use_index(args, providers.store, exclude_files):
        return [], {}
    conn, stats, _ = sync(args, providers, deadline, extra_excludes=exclude_files)
    try:
        return recordings_for_targets(conn, paths=paths), stats
    finally:
        conn.close()


def recordings_for_commit(args, providers, deadline, sha):
    """Phase 2 exact commit SHA lookup for `trace`."""
    from .slice_index import sync

    if not _should_use_index(args, providers.store):
        return [], {}
    conn, stats, _ = sync(args, providers, deadline)
    try:
        return recordings_for_targets(conn, shas=[sha]), stats
    finally:
        conn.close()
