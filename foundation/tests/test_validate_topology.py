"""Tests for scripts/validate_topology.py."""
import json
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
import validate_topology  # noqa: E402


class ValidateTopologyTests(unittest.TestCase):
    def test_empty_repo_skips_all_checks(self):
        with tempfile.TemporaryDirectory() as tmp:
            checks, failed = validate_topology.run_checks(Path(tmp), today=date(2026, 12, 1))
            self.assertEqual(failed, [])
            self.assertTrue(all(check['status'] == 'skipped' for check in checks))

    def test_expired_waiver_fails_immediately(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / '.agents').mkdir()
            (root / '.agents' / 'waivers.json').write_text(json.dumps({
                'schema': 'repo.waivers/1',
                'waivers': [{
                    'id': 'WVR-001',
                    'kind': 'cell-budget',
                    'target': 'billing',
                    'owner': 'team',
                    'expires_at': '2026-01-01',
                    'reason': 'old debt',
                }],
            }), encoding='utf-8')
            _, failed = validate_topology.run_checks(root, today=date(2026, 12, 1))
            self.assertIn('waivers are valid and unexpired', failed)

    def test_valid_btree_and_cell_map_pass(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / '.agents' / 'maps').mkdir(parents=True)
            (root / 'src' / 'features' / 'auth').mkdir(parents=True)
            (root / 'src' / 'features' / 'auth' / 'index.ts').write_text('export const ok = 1;\n', encoding='utf-8')
            (root / 'src' / 'features' / 'auth' / 'cell.map.json').write_text(json.dumps({
                'schema': 'repo.map/1',
                'kind': 'cell',
                'id': 'auth',
                'path': 'src/features/auth',
                'budgets': {'max_children': 0, 'max_loc': 10000, 'max_tokens': 60000},
                'metrics': {'files': 1, 'loc': 1, 'tokens': 5, 'child_count': 0},
                'surface': {'entry': 'src/features/auth/index.ts'},
            }), encoding='utf-8')
            (root / '.agents' / 'maps' / 'root.map.json').write_text(json.dumps({
                'schema': 'repo.map/1',
                'kind': 'root',
                'id': 'app-root',
                'path': '.',
                'budgets': {'max_children': 15, 'max_loc': 10000, 'max_tokens': 60000},
                'metrics': {'files': 1, 'loc': 1, 'tokens': 5, 'child_count': 1},
                'children': [{'id': 'auth', 'kind': 'cell', 'map_path': 'src/features/auth/cell.map.json'}],
            }), encoding='utf-8')
            checks, failed = validate_topology.run_checks(root, today=date(2026, 12, 1))
            self.assertEqual(failed, [])
            by_name = {check['name']: check['status'] for check in checks}
            self.assertEqual(by_name['btree topology budgets hold'], 'pass')

    def test_oversized_cell_without_waiver_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / '.agents' / 'maps').mkdir(parents=True)
            (root / 'src' / 'features' / 'billing').mkdir(parents=True)
            (root / 'src' / 'features' / 'billing' / 'index.ts').write_text('export {};\n', encoding='utf-8')
            (root / 'src' / 'features' / 'billing' / 'cell.map.json').write_text(json.dumps({
                'schema': 'repo.map/1',
                'kind': 'cell',
                'id': 'billing',
                'path': 'src/features/billing',
                'budgets': {'max_children': 0, 'max_loc': 10000, 'max_tokens': 60000},
                'metrics': {'files': 10, 'loc': 12000, 'tokens': 70000, 'child_count': 0},
                'surface': {'entry': 'src/features/billing/index.ts'},
            }), encoding='utf-8')
            (root / '.agents' / 'maps' / 'root.map.json').write_text(json.dumps({
                'schema': 'repo.map/1',
                'kind': 'root',
                'id': 'app-root',
                'path': '.',
                'children': [{'id': 'billing', 'kind': 'cell', 'map_path': 'src/features/billing/cell.map.json'}],
            }), encoding='utf-8')
            _, failed = validate_topology.run_checks(root, today=date(2026, 12, 1))
            self.assertIn('btree topology budgets hold', failed)

    def test_external_closure_catches_undeclared_env_and_host(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / '.agents').mkdir()
            (root / 'src').mkdir()
            (root / '.agents' / 'system-context.yaml').write_text(
                'stripe-api:\n'
                '  kind: saas\n'
                '  purpose: billing\n'
                '  owner: team\n'
                '  protocol: https-rest\n'
                '  failure_mode: fail-closed\n'
                '  blast_radius: charges\n'
                '  hosts: [api.stripe.com]\n'
                '  reviewed: 2026-12-01\n',
                encoding='utf-8',
            )
            (root / 'src' / 'client.ts').write_text(
                'const k = process.env.SECRET_UNDECLARED;\n'
                'const u = "https://undeclared.example.org/v1";\n',
                encoding='utf-8',
            )
            _, failed = validate_topology.run_checks(root, today=date(2026, 12, 1))
            self.assertIn('external references are closed', failed)

    def test_constraints_and_migration_ledger_checks(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / '.agents').mkdir()
            (root / 'src' / 'legacy').mkdir(parents=True)
            (root / 'src' / 'legacy' / 'old.py').write_text('x = 1\ny = 2\n', encoding='utf-8')
            (root / '.agents' / 'constraints.yaml').write_text(
                'CON-SEC-001:\n'
                '  category: security\n'
                '  owner: sec\n'
                '  applies_to: [src/**]\n'
                '  rule: No secrets\n'
                '  verify: mise run check\n'
                '  permanent: true\n'
                '  justification: core policy\n',
                encoding='utf-8',
            )
            (root / '.agents' / 'migration-ledger.json').write_text(json.dumps({
                'schema': 'repo.migration/1',
                'ratchet': {'legacy_root': 'src/legacy', 'max_legacy_loc': 1},
                'cells': [{'id': 'old', 'state': 'queued'}],
            }), encoding='utf-8')
            checks, failed = validate_topology.run_checks(root, today=date(2026, 12, 1))
            by_name = {check['name']: check['status'] for check in checks}
            self.assertEqual(by_name['non-code constraints are valid'], 'pass')
            self.assertIn('migration ledger ratchet holds', failed)


if __name__ == '__main__':
    unittest.main()
