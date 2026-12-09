"""Impact analysis and cross-cutting sibling discovery for code graphs."""
import collections
import re

DEPENDENCIES = ("IMPORTS", "CALLS_STATIC", "TESTS")
WORD = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")


def reference(snapshot, collection, item):
    return f"{snapshot}/{collection}/{item}"


def symbol_users(graph, symbols):
    """Files that name a target symbol: a call into its span, an import line or a source mention."""
    users = set()
    spans = [(n["path"], n["line"], n["end_line"]) for n in symbols]
    names = {n["name"] for n in symbols}
    texts = {r["path"]: r["text"] for r in graph.body["source"]["files"] if r["text"] is not None}
    for edge in graph.body["edges"]:
        if edge["predicate"] not in DEPENDENCIES:
            continue
        source, target = graph.nodes[edge["source"]], graph.nodes[edge["target"]]
        if edge["predicate"] == "CALLS_STATIC" and any(
                target.get("path") == p and a <= (target.get("line") or 0) <= b for p, a, b in spans):
            users.add(source.get("path"))
        elif edge["predicate"] == "IMPORTS" and target.get("path") in {p for p, _, _ in spans} and edge.get("evidence"):
            ev = edge["evidence"]
            lines = (texts.get(ev["path"]) or "").splitlines()[ev["line"] - 1:ev["end_line"]]
            if names & set(WORD.findall("\n".join(lines))):
                users.add(source.get("path"))
    for node in symbols:
        users.update(m["path"] for m in graph.mentions(node["id"]))
    return users


def reach(row, users):
    """direct: one hop and, for a symbol target, names it; file_only: one hop to another part of the file."""
    if row["distance"] > 1:
        return "indirect"
    return "direct" if users is None or row.get("path") in users else "file_only"


def _domain_layer(path, anchor=""):
    """Domain of ``path`` relative to ``anchor``: the first segment past their shared directories.

    A file directly in the shared directory is its own layer (``cli.py``); repo-root files are ``root``."""
    parts = [p for p in (path or "").split("/") if p]
    base = [p for p in (anchor or "").split("/") if p][:-1]
    shared = 0
    while shared < min(len(parts) - 1, len(base)) and parts[shared] == base[shared]:
        shared += 1
    rest = parts[shared:]
    if len(rest) > 1:
        return rest[0]
    if shared == len(base):  # same directory as the anchor: its layer
        return base[-1] if base else "root"
    return rest[0]


def _cross_cutting_siblings(graph, seeds, roots):
    """Consumers and manifest-linked files in another domain/layer than the target.

    Incoming IMPORTS/CALLS_STATIC and REFERENCES either way count; outgoing imports are dependencies,
    already listed, and do not need a matching edit."""
    target_paths = sorted(p for p in roots if p)
    anchor = target_paths[0] if target_paths else ""
    own = {_domain_layer(p, anchor) for p in target_paths}
    siblings = {}
    ref_sources = set()

    def keep(path, node):
        return path and path not in roots and not node.get("is_test") and _domain_layer(path, anchor) not in own

    for edge in graph.body["edges"]:
        pred = edge["predicate"]
        if pred not in ("REFERENCES", "CALLS_STATIC", "IMPORTS"):
            continue
        src, dst = edge["source"], edge["target"]
        if pred == "REFERENCES" and dst in seeds:
            ref_sources.add(src)
        other_id, direction = (dst, "out") if src in seeds else (src, "in") if dst in seeds else (None, None)
        if not other_id or other_id in seeds or (direction == "out" and pred != "REFERENCES"):
            continue
        node = graph.nodes.get(other_id) or {}
        path = node.get("path")
        if not keep(path, node):
            continue
        key = (path, pred, direction)
        if key not in siblings:
            siblings[key] = {"kind": "cross_cutting_sibling", "path": path, "domain": _domain_layer(path, anchor),
                             "predicate": pred, "direction": direction, "via": "direct_edge",
                             "ref": reference(graph.snapshot, "edges", edge["id"])}
    for edge in graph.body["edges"]:
        if edge["predicate"] != "REFERENCES" or edge["source"] not in ref_sources:
            continue
        node = graph.nodes.get(edge["target"]) or {}
        path = node.get("path")
        if not path or path in roots or node.get("is_test"):
            continue
        key = (path, "REFERENCES", "manifest_sibling")
        if key not in siblings:
            via_path = (graph.nodes.get(edge["source"]) or {}).get("path")
            siblings[key] = {"kind": "cross_cutting_sibling", "path": path, "domain": _domain_layer(path, anchor),
                             "predicate": "REFERENCES", "direction": "manifest_sibling",
                             "via": via_path or "manifest",
                             "ref": reference(graph.snapshot, "edges", edge["id"])}
    return [siblings[k] for k in sorted(siblings, key=lambda k: (siblings[k]["domain"], k[0], k[1], k[2]))]


def impact(graph, targets, depth=2, max_nodes=1000, seconds=5.0, unresolved_fn=None):
    """Potential impact of planned edits to targets: consumers, dependencies, test candidates, risk profile."""
    symbols, roots, widened = [], set(), []
    for target in targets:
        node = graph.nodes[graph.unique(target)]
        if node["kind"] == "symbol":
            symbols.append(node)
            # Impact runs at file grain: every symbol in the file seeds the traversal.
            widened.append({"target": target, "resolved": graph.public(node), "projected_to": node["path"]})
        for ident in graph.seeds(target, "file"):
            path = graph.nodes[ident].get("path")
            if path not in graph.files:
                raise ValueError(f"Impact target has no captured source file: {target}")
            roots.add(path)
    if not roots:
        raise ValueError("Supply a source target")
    results = [{"kind": "change", "state": "planned", "path": p,
                "ref": reference(graph.snapshot, "source", p)} for p in sorted(roots)]
    gaps = [{"area": "target", "reason": "widened_to_file", "grain": "file", **w} for w in widened]
    seeds = {graph.files[p]["id"] for p in roots if p in graph.files}
    reached, consumers, traversal = set(seeds), [], {}
    for direction, role in (("in", "possible_consumer"), ("out", "dependency_context")):
        rows, limits = graph.walk(seeds, direction=direction, depth=depth, max_nodes=max_nodes,
                                  impact=True, seconds=seconds)
        traversal[direction] = limits
        if direction == "in":
            users = symbol_users(graph, symbols) if symbols else None
            order = {"direct": 0, "file_only": 1, "indirect": 2}
            rows = sorted(({**r, "reach": reach(r, users)} for r in rows), key=lambda r: order[r["reach"]])
            consumers = rows
        results.extend({**r, "role": role} for r in rows)
        reached.update(r["id"] for r in rows)
        if limits["bounds"]:
            gaps.append({"area": "traversal", "reason": "bounded", "direction": direction,
                         "bounds": limits["bounds"], "frontier": limits["frontier"]})
    paths = {graph.nodes[n].get("path") for n in reached}
    if unresolved_fn is not None:
        for target in targets:
            gap = unresolved_fn(graph, target, paths)
            if gap:
                gaps.append(gap)
    tests = collections.defaultdict(list)
    for edge in graph.body["edges"]:
        if edge["predicate"] == "TESTS" and edge["target"] in reached:
            tests[edge["source"]].append(reference(graph.snapshot, "edges", edge["id"]))
    for test, refs in sorted(tests.items()):
        results.append({"kind": "verification", "test": graph.public(graph.nodes[test]),
                        "evidence_refs": refs, "basis": "static_import_association", "execution": "not_run"})
    siblings = _cross_cutting_siblings(graph, seeds, roots)
    results.extend(siblings)
    public = [graph.public(n) for n in graph.nodes.values() if n.get("public_candidate") and n.get("path") in paths]
    tally = collections.Counter(r["reach"] for r in consumers)
    results.append({"kind": "risk_profile", "possible_consumers": len(consumers),
                    "direct_consumers": tally["direct"], "file_only_consumers": tally["file_only"],
                    "indirect_consumers": tally["indirect"],
                    "cross_cutting_siblings": len(siblings),
                    "test_candidates": len(tests), "public_symbol_candidates": public,
                    "unknowns_in_reached_files": sum(g.get("path") in paths for g in graph.body["gaps"]),
                    "external_consumers": "unknown", "behavioral_effect": "not_verified",
                    "design_fit": "requires requirements, ownership and lifecycle interpretation"})
    gaps.extend(graph.body["gaps"])
    return {"operation": "impact", "snapshots": [graph.snapshot], "results": results, "gaps": gaps,
            "scope": {"mode": "planned", "grain": "file", "traversal": traversal, "targets": list(targets),
                      "widened_targets": widened, "assessment": "potential impact, not verified breakage"},
            "coverage": graph.body["coverage"]}
