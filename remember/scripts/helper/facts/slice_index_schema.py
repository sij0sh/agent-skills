"""SQLite + FTS5 schema and database opener for the sidecar slice index."""
import sqlite3
from pathlib import Path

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
