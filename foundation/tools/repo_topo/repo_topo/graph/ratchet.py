"""Cut-set evaluation and stateless migration ledger state machine."""
import fnmatch

STATES = ('queued', 'characterizing', 'severing', 'extracted', 'hardened')
NEXT_STATE = {
    'queued': 'characterizing',
    'characterizing': 'severing',
    'severing': 'extracted',
    'extracted': 'hardened',
}


def _matches_any(path, globs):
    return any(fnmatch.fnmatch(path, g) for g in globs)


def evaluate_cut_set(cell_entry, facts):
    """Compute live outbound/inbound illegal edges for a migration cell entry."""
    globs = cell_entry.get('source_globs') or []
    owned = {p for p in facts if _matches_any(p, globs)}
    edges = []
    for src in sorted(owned):
        for dst in facts[src].imports:
            if dst not in owned:
                edges.append({'from': src, 'to': dst, 'kind': 'direct-import'})
    return owned, edges


def count_legacy_loc(facts, legacy_root):
    prefix = legacy_root.rstrip('/') + '/'
    return sum(f.loc for p, f in facts.items() if p.startswith(prefix) and not f.is_test)


def next_packet(root, ledger, facts, max_edges=3):
    """Compute the next atomic migration work packet from `ledger` + live `facts`."""
    ratchet = ledger.get('ratchet') or {}
    legacy_root = ratchet.get('legacy_root') or 'src/legacy'
    live_loc = count_legacy_loc(facts, legacy_root)
    max_loc = ratchet.get('max_legacy_loc')
    all_edges = 0
    cell_evals = []

    for cell in ledger.get('cells') or []:
        owned, edges = evaluate_cut_set(cell, facts)
        all_edges += len(edges)
        cell_evals.append((cell, owned, edges))

    max_illegal = ratchet.get('max_illegal_edges')
    healthy = (max_loc is None or live_loc <= max_loc) and (max_illegal is None or all_edges <= max_illegal)
    ratchet_status = {
        'legacy_loc': live_loc,
        'max_legacy_loc': max_loc,
        'illegal_edges': all_edges,
        'max_illegal_edges': max_illegal,
        'healthy': healthy,
    }

    target = next((item for item in cell_evals if item[0].get('state') != 'hardened'), None)
    if target is None:
        return ratchet_status, None, []

    cell, owned, live_edges = target
    cell_id = cell.get('id') or 'unknown'
    state = cell.get('state') or 'queued'
    target_edges = live_edges[:max_edges]
    next_state = NEXT_STATE.get(state, 'hardened')
    files = sorted({e['from'] for e in target_edges}) or sorted(owned)[:5]

    packet = {
        'packet_id': f'mig-{cell_id}-{state}',
        'cell_id': cell_id,
        'current_state': state,
        'next_state_when_done': next_state,
        'remaining_cut_edges': len(live_edges),
        'target_edges': target_edges,
        'scope_pack_argv': ['repo-topo', 'scope-pack', '--root', '.', '--target', cell_id],
        'suggested_plan_item': {
            'id': f'mig-{cell_id}-{state}',
            'capability': 'migration-ratchet',
            'outcome': f'Advance {cell_id} from {state} toward {next_state}.',
            'files': files,
            'invariants': cell.get('invariants') or [],
            'check': ['repo-topo', 'migration', 'next', '--root', '.', '--verify-advance'],
            'evidence': files[:2],
        },
    }
    return ratchet_status, packet, []
