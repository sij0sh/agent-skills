"""`repo-topo migration next` command handler."""
import json
from pathlib import Path

from ..graph.ratchet import next_packet


def run_migration_next(root, facts, max_edges=3, verify_advance=False):
    ledger_path = Path(root) / '.agents' / 'migration-ledger.json'
    if not ledger_path.is_file():
        return 2, {
            'schema': 'topo.migration-next/1',
            'status': 'blocked',
            'reason': 'missing-migration-ledger',
            'exit_code': 2,
            'violations': [],
        }
    try:
        ledger = json.loads(ledger_path.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return 2, {
            'schema': 'topo.migration-next/1',
            'status': 'blocked',
            'reason': 'unreadable-migration-ledger',
            'exit_code': 2,
            'violations': [],
        }

    ratchet_status, packet, violations = next_packet(root, ledger, facts, max_edges=max_edges)
    if not ratchet_status['healthy']:
        violations.append({
            'stage': 'ratchet',
            'rule_id': 'TOPO_RATCHET_BREACH',
            'severity': 'error',
            'file': '.agents/migration-ledger.json',
            'line': 1,
            'message': 'Legacy LoC or illegal-edge ratchet breached.',
            'route': 'prune_or_migrate',
        })
    if verify_advance and packet and packet['current_state'] == 'severing' and packet['remaining_cut_edges'] > 0:
        violations.append({
            'stage': 'ratchet',
            'rule_id': 'TOPO_CUT_SET_NONEMPTY',
            'severity': 'error',
            'file': '.agents/migration-ledger.json',
            'line': 1,
            'message': f"Cell '{packet['cell_id']}' still has {packet['remaining_cut_edges']} cut-set edges.",
            'route': 'reject_to_worker',
        })

    exit_code = 3 if violations else 0
    return exit_code, {
        'schema': 'topo.migration-next/1',
        'status': 'violations' if violations else 'ok',
        'exit_code': exit_code,
        'ratchet': ratchet_status,
        'packet': packet,
        'violations': violations,
    }
