"""Additive ContextPacket v1 evidence: human invariants, verification targets, prior recordings, coverage.

Consumer-blind: facts only; callers decide gates, rollback and escalation.
"""

MAX_INVARIANTS = 4
VIEWS = ("pitfall", "invariant", "task", "decision")


def _line(text, limit=280):
    return " ".join(str(text or "").split())[:limit]


def _paths(values):
    return list(dict.fromkeys(p.strip().removeprefix("./") for p in values or () if isinstance(p, str) and p.strip()))


def invariants(rows, plugin_leads=()):
    """Human-authority rules: active plugin `invariant` leads, then human-requirement session leads.

    No staleness filter: a human rule does not expire because code changed. Returns (items, lead ids used).
    """
    out, seen, used = [], set(), []

    def add(text, paths, cite, stamp, source, lead_id=None):
        if len(text) < 10 or text in seen or len(out) >= MAX_INVARIANTS:
            return
        seen.add(text)
        out.append({"text": text, "authority": "human", "paths": paths, **({"cite": cite} if cite else {}),
                    **({"timestamp": stamp} if stamp else {}), "source": source})
        if lead_id:
            used.append(lead_id)

    for lead in plugin_leads or ():
        if lead.get("category") == "invariant" and lead.get("status", "active") == "active":
            add(_line(lead.get("text")), _paths(lead.get("paths")), lead.get("cite"), lead.get("timestamp"),
                f"plugin:{lead.get('plugin') or 'plugin'}")
    for row in rows:
        if row.get("section") != "lead" or "invariant" not in (row.get("categories") or ()) \
                or row.get("evidence") != "human":
            continue
        paths = [p for p in row.get("matched") or () if isinstance(p, str) and ("/" in p or "." in p)]
        add(_line(row.get("excerpt")), _paths(paths), row.get("ref") if isinstance(row.get("ref"), str) else None,
            row.get("timestamp"), "session", row.get("id"))
    return out, used


def verification_targets(graph, rows):
    """`[{path, reason: "TESTS", via}]` from impact `verification` rows; `via` = tested paths (TESTS edges)."""
    if not graph:
        return []
    tested = {}
    for edge in graph.body.get("edges") or ():
        if edge.get("predicate") == "TESTS":
            path = (graph.nodes.get(edge.get("target")) or {}).get("path")
            if path:
                tested.setdefault(edge.get("source"), set()).add(path)
    out, seen = [], set()
    for row in rows:
        test = row.get("test") if row.get("kind") == "verification" else None
        path = test.get("path") if isinstance(test, dict) else None
        if path and path not in seen:
            seen.add(path)
            out.append({"path": path, "reason": "TESTS", "via": sorted(tested.get(test.get("id"), ()) - {path})})
    return out


def prior_recordings(lead_ids, lead_files):
    """Recording files backing the surfaced session leads, first-seen order."""
    return list(dict.fromkeys(lead_files[i] for i in lead_ids if lead_files.get(i)))


def coverage(graph, history_ran, investigate_doc):
    """`{graph_complete, recordings_complete, views}`: whether a wider (`--budget deep`) retry could add evidence."""
    doc = investigate_doc or {}
    recordings = (doc.get("coverage") or {}).get("recordings") or {}
    views = doc.get("views") or {}
    cov = (graph.body.get("coverage") or {}) if graph else {}
    return {"graph_complete": bool(graph) and cov.get("inventory_complete") is not False
            and cov.get("capture_stable") is not False,
            "recordings_complete": bool(history_ran) and recordings.get("complete") is True,
            "views": {name: (views.get(name) or {}).get("state", "not_searched") for name in VIEWS}}
