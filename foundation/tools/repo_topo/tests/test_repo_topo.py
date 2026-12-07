"""Tests for the standalone repo-topo engine."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

PKG_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PKG_ROOT))
from repo_topo.cli import main as topo_main  # noqa: E402


class RepoTopoTests(unittest.TestCase):
    def _seed_greenfield(self, root):
        (root / 'src' / 'features' / 'billing').mkdir(parents=True)
        (root / 'src' / 'contracts').mkdir(parents=True)
        (root / 'src' / 'contracts' / 'events.ts').write_text(
            'export const INVOICE_PAID = "invoice.paid";\n', encoding='utf-8'
        )
        (root / 'src' / 'features' / 'billing' / 'index.ts').write_text(
            '// @inv INV-BILL-001\n'
            'import { INVOICE_PAID } from "../../contracts/events";\n'
            'export const useBilling = () => INVOICE_PAID;\n',
            encoding='utf-8',
        )

    def test_build_maps_check_then_write_then_check(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._seed_greenfield(root)
            self.assertEqual(topo_main(['build-maps', '--root', str(root), '--check']), 3)
            self.assertEqual(topo_main(['build-maps', '--root', str(root), '--write']), 0)
            self.assertTrue((root / '.agents' / 'maps' / 'root.map.json').is_file())
            self.assertTrue((root / 'src' / 'features' / 'billing' / 'cell.map.json').is_file())
            self.assertEqual(topo_main(['build-maps', '--root', str(root), '--check', '--no-cache']), 0)

    def test_scope_pack_requires_fresh_maps_and_packs_autonomy(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._seed_greenfield(root)
            self.assertEqual(topo_main(['scope-pack', '--root', str(root), '--target', 'billing']), 2)
            self.assertEqual(topo_main(['build-maps', '--root', str(root), '--write']), 0)
            self.assertEqual(topo_main(['scope-pack', '--root', str(root), '--target', 'billing']), 0)

    def test_mri_and_migration_next(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / 'src' / 'legacy' / 'notify').mkdir(parents=True)
            (root / 'src' / 'legacy' / 'users').mkdir(parents=True)
            (root / 'src' / 'legacy' / 'users' / 'repo.py').write_text('def get_user(): pass\n', encoding='utf-8')
            (root / 'src' / 'legacy' / 'notify' / 'mailer.py').write_text(
                'from src.legacy.users import repo\ndef send(): return repo.get_user()\n', encoding='utf-8'
            )
            self.assertEqual(topo_main(['mri', '--root', str(root), '--no-cache']), 0)

            (root / '.agents').mkdir()
            (root / '.agents' / 'migration-ledger.json').write_text(json.dumps({
                'schema': 'repo.migration/1',
                'ratchet': {'legacy_root': 'src/legacy', 'max_legacy_loc': 100, 'max_illegal_edges': 5},
                'cells': [{
                    'id': 'notify',
                    'state': 'severing',
                    'source_globs': ['src/legacy/notify/**'],
                    'invariants': ['INV-NOTIF-001'],
                }],
            }), encoding='utf-8')
            self.assertEqual(topo_main(['migration', 'next', '--root', str(root)]), 0)
            self.assertEqual(topo_main(['migration', 'next', '--root', str(root), '--verify-advance']), 3)

    def test_end_to_end_repo_topo_with_foundation_validate_and_audit(self):
        foundation_scripts = Path(__file__).resolve().parents[3] / 'scripts'
        sys.path.insert(0, str(foundation_scripts))
        import validate_topology  # noqa: E402

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._seed_greenfield(root)
            (root / '.agents').mkdir(exist_ok=True)
            (root / '.agents' / 'system-context.yaml').write_text(
                'stripe-api:\n'
                '  kind: saas\n'
                '  purpose: billing\n'
                '  owner: billing-team\n'
                '  protocol: https-rest\n'
                '  failure_mode: fail-closed\n'
                '  blast_radius: charges\n'
                '  reviewed: 2026-12-01\n',
                encoding='utf-8',
            )
            self.assertEqual(topo_main(['build-maps', '--root', str(root), '--write']), 0)
            checks, failed = validate_topology.run_checks(root)
            self.assertEqual(failed, [])
            by_name = {c['name']: c['status'] for c in checks}
            self.assertEqual(by_name['btree topology budgets hold'], 'pass')
            self.assertEqual(by_name['system context inventory is complete'], 'pass')
            self.assertEqual(by_name['external references are closed'], 'pass')


if __name__ == '__main__':
    unittest.main()
