"""Query the optional remember graph snapshot for file edges and symbols."""
from __future__ import annotations

import re
import subprocess

from remember_bridge import coverage_graph, results_of

EDGE_SQL = """
SELECT e.predicate AS predicate, sn.path AS source_path, tn.path AS target_path
FROM edges e
JOIN nodes sn ON sn.id = e.source
JOIN nodes tn ON tn.id = e.target
WHERE e.predicate IN ('IMPORTS','CALLS_STATIC','TESTS','REFERENCES')
  AND sn.path IS NOT NULL AND tn.path IS NOT NULL
  AND sn.path <> tn.path
""".strip()

SYMBOL_SQL = (
    "SELECT path, name, kind, symbol_kind, line, end_line, qualname "
    "FROM nodes WHERE path IS NOT NULL ORDER BY path, line"
)

SYMBOL_KINDS = {
    "function", "class", "struct", "trait", "interface", "method",
    "async_function", "enum", "type", "const", "module",
}


def _git_head_sha(root):
    try:
        proc = subprocess.run(
            ["git", "rev-parse", "HEAD"], cwd=root, capture_output=True, text=True,
            timeout=5, check=False,
        )
        sha = proc.stdout.strip()
        return sha if proc.returncode == 0 and re.fullmatch(r"[0-9a-f]{40}", sha) else None
    except (OSError, subprocess.TimeoutExpired):
        return None


def _snapshot_id(payload):
    raw = payload.get("raw") if isinstance(payload, dict) else None
    if isinstance(raw, dict):
        scope = raw.get("scope") or {}
        if isinstance(scope, dict) and scope.get("snapshot"):
            return scope["snapshot"]
    graph = coverage_graph(payload)
    if graph.get("snapshot"):
        return graph["snapshot"]
    return None


def query_remember_graph(bridge, product_set, test_set, ref_set=None):
    """Return edges, test targets, references, symbols, and provenance."""
    if bridge is None or not getattr(bridge, "available", False):
        return None
    desc = bridge.describe()
    rows = results_of(desc)
    tables = {r.get("name") or r.get("table") for r in rows if isinstance(r, dict)}
    if not desc or desc.get("status") == "error" or not {"edges", "nodes"} <= tables:
        bridge._note("remember graph tables unavailable")
        return None
    payload = bridge.query(EDGE_SQL, max_bytes=1048576, timeout=60, limit=5000)
    if payload is None or payload.get("status") == "error":
        return None

    prod_edges, ref_edges, test_targets = [], [], {}
    seen = set()
    for row in results_of(payload):
        predicate = row.get("predicate") or row.get("pred")
        src = row.get("source_path") or row.get("src")
        dst = row.get("target_path") or row.get("dst")
        if not src or not dst or src == dst:
            continue
        if predicate in ("IMPORTS", "CALLS_STATIC"):
            if src in product_set and dst in product_set:
                key = (src, dst, predicate)
                if key not in seen:
                    seen.add(key)
                    prod_edges.append({"from": src, "to": dst, "kind": predicate})
        elif predicate == "TESTS":
            if src in test_set and dst in product_set:
                test_targets.setdefault(src, set()).add(dst)
        elif predicate == "REFERENCES":
            if ref_set is None or dst in ref_set:
                ref_edges.append({"from": src, "to": dst})

    sym_payload = bridge.query(SYMBOL_SQL, max_bytes=1048576, timeout=60, limit=5000)
    symbols = []
    if sym_payload and sym_payload.get("status") != "error":
        for row in results_of(sym_payload):
            path = row.get("path")
            name = row.get("name")
            if not path or not name:
                continue
            kind = row.get("symbol_kind") or row.get("kind") or "symbol"
            if kind in ("file", "directory", "directory_delete"):
                continue
            if kind not in SYMBOL_KINDS and row.get("symbol_kind") is None:
                if row.get("kind") not in SYMBOL_KINDS:
                    continue
            if row.get("public_candidate") is False:
                continue
            name = str(name)
            qualname = str(row.get("qualname") or name)
            if name.startswith("_") or "." in qualname or "<locals>" in qualname:
                continue
            try:
                line = max(1, int(row.get("line") or 1))
            except (TypeError, ValueError):
                line = 1
            end_line = row.get("end_line")
            try:
                end_line = max(line, int(end_line)) if end_line else None
            except (TypeError, ValueError):
                end_line = None
            symbols.append({
                "path": str(path), "name": str(name), "kind": str(kind),
                "line": line, "endLine": end_line,
            })

    gaps_payload = bridge.query("SELECT count(*) AS n FROM gaps", max_bytes=262144)
    gaps_count = 0
    if gaps_payload and gaps_payload.get("status") != "error":
        for row in results_of(gaps_payload):
            try:
                gaps_count += int(row.get("n") or 1)
            except (TypeError, ValueError):
                gaps_count += 1

    graph = coverage_graph(payload)
    parsers = [str(x) for x in (graph.get("incomplete_reasons") or []) if x]
    status = "partial" if payload.get("status") == "partial" or bridge.partial else "ok"
    extra = {
        "provider": "remember",
        "status": status,
        "snapshotId": _snapshot_id(payload),
        "gapsCount": gaps_count,
        "parsersUnavailable": parsers,
    }
    prod_edges.sort(key=lambda e: (e["from"], e["to"], e["kind"]))
    symbols.sort(key=lambda s: (s["path"], s["line"], s["name"]))
    return {
        "edges": prod_edges, "testTargets": test_targets,
        "references": ref_edges, "symbols": symbols, "extra": extra,
    }


def query_remember_edges(bridge, product_set, test_set):
    """Compatibility wrapper returning (edges, test_targets, provenance)."""
    found = query_remember_graph(bridge, product_set, test_set)
    if found is None:
        return None
    return found["edges"], found["testTargets"], found["extra"]
