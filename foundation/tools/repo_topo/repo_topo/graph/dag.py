"""Import graph, Tarjan SCC cycle detection, and 1-hop blast-radius queries."""
from collections import defaultdict


def build_adjacency(facts):
    """Return (outbound, inbound) adjacency dicts over `facts`."""
    outbound = {p: sorted(f.imports) for p, f in facts.items()}
    inbound = defaultdict(list)
    for src, targets in outbound.items():
        for dst in targets:
            inbound[dst].append(src)
    return outbound, {k: sorted(v) for k, v in inbound.items()}


def tarjan_sccs(outbound):
    """Deterministic Tarjan strongly connected components (size > 1)."""
    index = 0
    indices = {}
    lowlink = {}
    stack = []
    on_stack = set()
    sccs = []

    def strongconnect(node):
        nonlocal index
        indices[node] = index
        lowlink[node] = index
        index += 1
        stack.append(node)
        on_stack.add(node)

        for nxt in outbound.get(node, ()):
            if nxt not in indices:
                strongconnect(nxt)
                lowlink[node] = min(lowlink[node], lowlink[nxt])
            elif nxt in on_stack:
                lowlink[node] = min(lowlink[node], indices[nxt])

        if lowlink[node] == indices[node]:
            comp = []
            while True:
                w = stack.pop()
                on_stack.remove(w)
                comp.append(w)
                if w == node:
                    break
            if len(comp) > 1:
                sccs.append(sorted(comp))

    for node in sorted(outbound):
        if node not in indices:
            strongconnect(node)
    return sorted(sccs)


def blast_radius_one_hop(target_files, outbound, inbound):
    """Return sorted external files 1-hop inbound or outbound from `target_files`."""
    target_set = set(target_files)
    leaked = set()
    for f in target_files:
        for dst in outbound.get(f, ()):
            if dst not in target_set:
                leaked.add(dst)
        for src in inbound.get(f, ()):
            if src not in target_set:
                leaked.add(src)
    return sorted(leaked)
