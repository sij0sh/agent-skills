"""`repo-topo scope-pack` command handler."""
import json
from pathlib import Path

from ..graph.cell_maps import compile_maps
from ..graph.dag import blast_radius_one_hop, build_adjacency


def run_scope_pack(root, facts, targets, intent='intra-cell', max_tokens=60000):
    root_path = Path(root)
    files_to_sync, _, _ = compile_maps(root, facts)

    # Precondition: maps must exist and be fresh
    root_map_rel = '.agents/maps/root.map.json'
    expected_root = json.dumps(files_to_sync[root_map_rel], indent=2) + '\n'
    actual_root = (root_path / root_map_rel).read_text(encoding='utf-8') if (root_path / root_map_rel).is_file() else ''
    if actual_root != expected_root:
        return 2, {
            'schema': 'topo.scope-pack/1',
            'status': 'blocked',
            'reason': 'stale-maps',
            'exit_code': 2,
            'violations': [],
        }

    cell_nodes = {
        node['id']: node
        for node in files_to_sync.values()
        if isinstance(node, dict) and node.get('kind') == 'cell'
    }
    missing = [t for t in targets if t not in cell_nodes]
    if missing:
        return 2, {
            'schema': 'topo.scope-pack/1',
            'status': 'blocked',
            'reason': f'unknown-target: {", ".join(missing)}',
            'exit_code': 2,
            'violations': [],
        }

    outbound, inbound = build_adjacency(facts)
    target_records = []
    write_allow = []
    read_maps = []
    target_files = []
    tokens_total = 0

    for cell_id in targets:
        node = cell_nodes[cell_id]
        metrics = node['metrics']
        tokens_total += metrics['tokens']
        target_records.append({
            'id': cell_id,
            'path': node['path'],
            'loc': metrics['loc'],
            'tokens': metrics['tokens'],
            'token_headroom': max(0, max_tokens - metrics['tokens']),
        })
        write_allow.append(f"{node['path']}/**")
        read_maps.append(f"{node['path']}/cell.map.json")
        prefix = node['path'].rstrip('/') + '/'
        target_files.extend(p for p in facts if p.startswith(prefix))

    write_allow.append('.agents/foundation.json')
    if intent == 'cross-boundary':
        write_allow.append('src/contracts/**')

    neighbors = blast_radius_one_hop(target_files, outbound, inbound)
    contracts = sorted(p for p in facts if p.startswith('src/contracts/') or p.startswith('contracts/'))

    return 0, {
        'schema': 'topo.scope-pack/1',
        'status': 'ok',
        'exit_code': 0,
        'intent': intent,
        'targets': target_records,
        'autonomy_fragment': {
            'write_allow': sorted(set(write_allow)),
            'command_allow': [
                ['mise', 'run', 'arch'],
                ['repo-topo', 'build-maps', '--root', '.', '--check'],
                ['ci-guard', 'gate', '--base', 'origin/main', '--head', 'HEAD'],
            ],
        },
        'read_only_context': {
            'maps': sorted(read_maps),
            'contracts': contracts[:20],
            'blast_radius_leaks': neighbors[:30],
        },
        'context_tokens_total': tokens_total,
        'violations': [],
    }
