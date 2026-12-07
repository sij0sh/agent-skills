"""Cell-map compiler (`repo.map/1`), O(1) reverse indexes, and budget/staleness violations."""
import json
from collections import defaultdict
from pathlib import Path

DEFAULT_BUDGETS = {
    'max_children': 15,
    'max_loc': 10000,
    'max_tokens': 60000,
}


def load_budgets(root):
    """Read optional `budgets` from `.agents/foundation.json`."""
    path = Path(root) / '.agents' / 'foundation.json'
    budgets = dict(DEFAULT_BUDGETS)
    if path.is_file():
        try:
            data = json.loads(path.read_text(encoding='utf-8'))
            if isinstance(data, dict) and isinstance(data.get('budgets'), dict):
                for k in ('max_children', 'max_loc', 'max_tokens'):
                    if isinstance(data['budgets'].get(k), int):
                        budgets[k] = data['budgets'][k]
        except (OSError, ValueError):
            pass
    return budgets


def discover_topology(root, facts):
    """Discover cells and optional domains in `root`.

    Supports Stage 1 (`src/features/<cell>`), Stage 2 (`cells/<cell>`), and Stage 3 (`domains/<domain>/cells/<cell>`).
    """
    root_path = Path(root)
    domains = {}
    flat_cells = {}

    domains_dir = root_path / 'domains'
    if domains_dir.is_dir():
        for dom in sorted(d for d in domains_dir.iterdir() if d.is_dir()):
            cells_dir = dom / 'cells'
            if not cells_dir.is_dir():
                continue
            dom_cells = {}
            for cell in sorted(c for c in cells_dir.iterdir() if c.is_dir()):
                cell_id = f'{dom.name}-{cell.name}'
                dom_cells[cell_id] = cell.relative_to(root_path).as_posix()
            if dom_cells:
                domains[dom.name] = {'path': dom.relative_to(root_path).as_posix(), 'cells': dom_cells}

    for base_name in ('cells', 'src/features'):
        base_dir = root_path / base_name
        if base_dir.is_dir():
            for cell in sorted(c for c in base_dir.iterdir() if c.is_dir()):
                flat_cells[cell.name] = cell.relative_to(root_path).as_posix()

    return domains, flat_cells


def _find_entry(cell_path, facts):
    for candidate in (f'{cell_path}/index.ts', f'{cell_path}/index.tsx',
                      f'{cell_path}/index.js', f'{cell_path}/__init__.py'):
        if candidate in facts:
            return candidate
    return None


def build_cell_node(cell_id, cell_path, facts, budgets):
    """Compile one `repo.map/1` cell document."""
    prefix = cell_path.rstrip('/') + '/'
    unit_facts = [f for p, f in sorted(facts.items()) if p.startswith(prefix)]
    entry = _find_entry(cell_path, facts)
    entry_fact = facts.get(entry) if entry else None

    loc = sum(f.loc for f in unit_facts if not f.is_test)
    test_loc = sum(f.loc for f in unit_facts if f.is_test)
    tokens = sum(f.tokens for f in unit_facts)
    exports = sorted(entry_fact.exports) if entry_fact else []
    routes = sorted({r for f in unit_facts for r in f.routes})
    emits = sorted({e for f in unit_facts for e in f.emits})
    consumes = sorted({c for f in unit_facts for c in f.consumes})
    invariants = sorted({i for f in unit_facts for i in f.invariants})
    env_refs = sorted({v for f in unit_facts if not f.is_test for v in f.env_refs})

    return {
        'schema': 'repo.map/1',
        'kind': 'cell',
        'id': cell_id,
        'path': cell_path,
        'budgets': {
            'max_children': 0,
            'max_loc': budgets['max_loc'],
            'max_tokens': budgets['max_tokens'],
        },
        'metrics': {
            'files': len(unit_facts),
            'loc': loc,
            'test_loc': test_loc,
            'tokens': tokens,
            'child_count': 0,
        },
        'surface': {
            'entry': entry,
            'exports': exports,
            'routes': routes,
            'emits': emits,
            'consumes': consumes,
            'invariants': invariants,
            'env_refs': env_refs,
        },
    }


def compile_maps(root, facts):
    """Compile all cell maps, reverse indexes, and violations (pure, no disk writes)."""
    budgets = load_budgets(root)
    domains, flat_cells = discover_topology(root, facts)
    files_to_sync = {}
    violations = []
    all_cells = []

    root_children = []
    for dom_id, dom_info in sorted(domains.items()):
        dom_children = []
        dom_files = dom_loc = dom_tokens = dom_exports = 0
        for cell_id, cpath in sorted(dom_info['cells'].items()):
            cnode = build_cell_node(cell_id, cpath, facts, budgets)
            all_cells.append(cnode)
            cmap_rel = f'{cpath}/cell.map.json'
            files_to_sync[cmap_rel] = cnode
            metrics = cnode['metrics']
            dom_files += metrics['files']
            dom_loc += metrics['loc']
            dom_tokens += metrics['tokens']
            dom_exports += len(cnode['surface']['exports'])
            dom_children.append({
                'id': cell_id, 'kind': 'cell', 'path': cpath, 'map_path': cmap_rel,
                'loc': metrics['loc'], 'tokens': metrics['tokens'], 'exports_count': len(cnode['surface']['exports']),
            })

        dmap_rel = f"{dom_info['path']}/domain.map.json"
        files_to_sync[dmap_rel] = {
            'schema': 'repo.map/1',
            'kind': 'domain',
            'id': dom_id,
            'path': dom_info['path'],
            'budgets': budgets,
            'metrics': {
                'files': dom_files, 'loc': dom_loc, 'tokens': dom_tokens, 'child_count': len(dom_children),
            },
            'children': dom_children,
        }
        root_children.append({
            'id': dom_id, 'kind': 'domain', 'path': dom_info['path'], 'map_path': dmap_rel,
            'loc': dom_loc, 'tokens': dom_tokens, 'exports_count': dom_exports,
        })

    for cell_id, cpath in sorted(flat_cells.items()):
        cnode = build_cell_node(cell_id, cpath, facts, budgets)
        all_cells.append(cnode)
        cmap_rel = f'{cpath}/cell.map.json'
        files_to_sync[cmap_rel] = cnode
        metrics = cnode['metrics']
        root_children.append({
            'id': cell_id, 'kind': 'cell', 'path': cpath, 'map_path': cmap_rel,
            'loc': metrics['loc'], 'tokens': metrics['tokens'], 'exports_count': len(cnode['surface']['exports']),
        })

    total_files = sum(f.files if hasattr(f, 'files') else 1 for f in facts.values())
    total_loc = sum(f.loc for f in facts.values() if not f.is_test)
    total_tokens = sum(f.tokens for f in facts.values())

    files_to_sync['.agents/maps/root.map.json'] = {
        'schema': 'repo.map/1',
        'kind': 'root',
        'id': 'app-root',
        'path': '.',
        'budgets': budgets,
        'metrics': {
            'files': total_files, 'loc': total_loc, 'tokens': total_tokens, 'child_count': len(root_children),
        },
        'children': root_children,
    }

    # Reverse O(1) indexes
    routes_idx, events_idx, invariants_idx, ext_idx = defaultdict(list), defaultdict(dict), defaultdict(list), defaultdict(list)
    for cnode in all_cells:
        cell_id = cnode['id']
        surf = cnode['surface']
        for r in surf['routes']:
            routes_idx[r].append(cell_id)
        for ev in surf['emits']:
            events_idx[ev].setdefault('emitters', []).append(cell_id)
        for ev in surf['consumes']:
            events_idx[ev].setdefault('consumers', []).append(cell_id)
        for inv in surf['invariants']:
            invariants_idx[inv].append(cell_id)
        for env in surf['env_refs']:
            ext_idx[env].append(cell_id)

        metrics = cnode['metrics']
        if metrics['tokens'] > budgets['max_tokens'] or metrics['loc'] > budgets['max_loc']:
            violations.append({
                'stage': 'budgets',
                'rule_id': 'TOPO_CELL_TOKEN_BUDGET',
                'severity': 'error',
                'file': f"{cnode['path']}/cell.map.json",
                'line': 1,
                'message': f"Cell '{cell_id}' is at {metrics['loc']} LoC / {metrics['tokens']} tokens (limit {budgets['max_loc']} / {budgets['max_tokens']}).",
                'route': 'prune_or_migrate',
            })

    if len(root_children) > budgets['max_children']:
        violations.append({
            'stage': 'budgets',
            'rule_id': 'TOPO_BRANCH_FACTOR',
            'severity': 'error',
            'file': '.agents/maps/root.map.json',
            'line': 1,
            'message': f"Root has {len(root_children)} children (max {budgets['max_children']}).",
            'route': 'prune_or_migrate',
        })

    files_to_sync['.agents/maps/routes.index.json'] = {k: sorted(v) for k, v in sorted(routes_idx.items())}
    files_to_sync['.agents/maps/events.index.json'] = {
        k: {ek: sorted(ev) for ek, ev in sorted(v.items())} for k, v in sorted(events_idx.items())
    }
    files_to_sync['.agents/maps/invariants.index.json'] = {k: sorted(v) for k, v in sorted(invariants_idx.items())}
    files_to_sync['.agents/maps/externals.index.json'] = {k: sorted(v) for k, v in sorted(ext_idx.items())}

    summary = {
        'domains': len(domains),
        'cells': len(all_cells),
        'max_depth': 2 if domains else (1 if all_cells else 0),
        'total_loc': total_loc,
        'total_tokens': total_tokens,
    }
    return files_to_sync, violations, summary
