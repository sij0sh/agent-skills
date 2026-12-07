"""`repo-topo build-maps` command handler."""
import json
from pathlib import Path

from ..graph.cell_maps import compile_maps


def run_build_maps(root, facts, should_write=False):
    root_path = Path(root)
    files_to_sync, violations, summary = compile_maps(root, facts)
    written_files = []
    stale_files = []

    for rel, payload in sorted(files_to_sync.items()):
        target = root_path / rel
        serialized = json.dumps(payload, indent=2, sort_keys=False) + '\n'
        existing = target.read_text(encoding='utf-8') if target.is_file() else ''
        if existing != serialized:
            if should_write:
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text(serialized, encoding='utf-8')
                written_files.append(rel)
            else:
                stale_files.append(rel)
                if rel.endswith('.map.json'):
                    violations.append({
                        'stage': 'maps',
                        'rule_id': 'TOPO_MAP_STALE',
                        'severity': 'error',
                        'file': rel,
                        'line': 1,
                        'message': f'On-disk map {rel} is stale; run `repo-topo build-maps --root . --write`.',
                        'route': 'reject_to_worker',
                    })

    exit_code = 3 if violations else 0
    return exit_code, {
        'schema': 'topo.build-maps/1',
        'status': 'violations' if violations else 'ok',
        'exit_code': exit_code,
        'summary': summary,
        'written_files': sorted(written_files),
        'stale_files': sorted(stale_files),
        'violations': violations,
    }
