"""Ephemeral SQLite WAL cache at `.agents/artifacts/topo/index.db`.

Delete the file or pass `--no-cache` to force a full rescan."""
import hashlib
import json
import sqlite3
from pathlib import Path

from ..extractors.ir import FileFact

CACHE_REL = '.agents/artifacts/topo/index.db'


class FactCache:
    def __init__(self, root):
        self.db_path = Path(root) / CACHE_REL
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(str(self.db_path))
        self.conn.execute('PRAGMA journal_mode=WAL')
        self.conn.execute(
            'CREATE TABLE IF NOT EXISTS file_facts ('
            'path TEXT PRIMARY KEY, mtime_ns INTEGER, size INTEGER, sha256 TEXT, payload TEXT)'
        )
        self.conn.commit()

    def get(self, rel_path, mtime_ns, size, raw_bytes):
        row = self.conn.execute(
            'SELECT mtime_ns, size, sha256, payload FROM file_facts WHERE path = ?', (rel_path,)
        ).fetchone()
        if row is None:
            return None
        if row[0] == mtime_ns and row[1] == size:
            return FileFact.from_dict(json.loads(row[3]))
        digest = hashlib.sha256(raw_bytes).hexdigest()
        if row[2] == digest:
            return FileFact.from_dict(json.loads(row[3]))
        return None

    def put(self, rel_path, mtime_ns, size, raw_bytes, fact):
        digest = hashlib.sha256(raw_bytes).hexdigest()
        self.conn.execute(
            'INSERT OR REPLACE INTO file_facts (path, mtime_ns, size, sha256, payload) VALUES (?, ?, ?, ?, ?)',
            (rel_path, mtime_ns, size, digest, json.dumps(fact.to_dict(), sort_keys=True)),
        )

    def close(self):
        self.conn.commit()
        self.conn.close()
