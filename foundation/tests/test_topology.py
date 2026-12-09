"""Unit and CLI tests for scripts/topology.py."""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / 'scripts'
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import topology  # noqa: E402


def write_file(base: Path, rel: str, content: str) -> Path:
    target = base / rel
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding='utf-8')
    return target


class TestTopology(unittest.TestCase):
    def test_non_cellular_repo_is_clean_noop(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_file(root, 'app.py', 'x = 1\n')
            res = topology.run(root, write=False)
            self.assertTrue(res['ok'])
            self.assertEqual(res['units'], [])
            self.assertFalse((root / '.agents' / 'maps' / 'root.map.json').exists())

    def test_stage1_js_write_then_check_and_barrel_parsing(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_file(root, 'src/contracts/events.ts', 'export type InvoicePaid = { id: string };\n')
            write_file(
                root,
                'src/features/billing/index.ts',
                'export const BILLING_ID = "b";\n'
                'export { formatTotal as fmt } from "./format.internal";\n'
                'export * from "./types";\n',
            )
            write_file(
                root,
                'src/features/billing/format.internal.ts',
                'import type { InvoicePaid } from "../../contracts/events";\n'
                'export const formatTotal = (n: number) => `${n}`;\n',
            )
            write_file(root, 'src/features/billing/invoice.seam.test.ts', 'export const t = 1;\n')

            stale = topology.run(root, write=False)
            self.assertFalse(stale['ok'])
            self.assertTrue(any('is stale.' in e for e in stale['errors']))

            written = topology.run(root, write=True)
            self.assertTrue(written['ok'], written['errors'])
            self.assertEqual(written['mode'], 'features')

            cell_map = json.loads((root / 'src/features/billing/cell.map.json').read_text(encoding='utf-8'))
            self.assertEqual(cell_map['schema'], 'repo.map/1')
            self.assertEqual(cell_map['surface']['exports'], ['* from ./types', 'BILLING_ID', 'fmt'])
            self.assertEqual(cell_map['surface']['contract_refs'], ['../../contracts/events'])
            self.assertEqual(cell_map['metrics']['test_loc'], 1)

            fresh = topology.run(root, write=False)
            self.assertTrue(fresh['ok'], fresh['errors'])

    def test_stage2_python_cells_ast_barrels_and_grammar(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_file(root, 'cells/orders/__init__.py', '__all__ = ["create_order", "Order"]\n')
            write_file(root, 'cells/orders/service.internal.py', 'def _run():\n    return 1\n')
            write_file(root, 'cells/orders/test_orders.py', 'def test_ok():\n    assert True\n')
            write_file(root, 'cells/users/__init__.py', 'def list_users():\n    return []\ndef _priv():\n    pass\n')

            res = topology.run(root, write=True)
            self.assertTrue(res['ok'], res['errors'])
            self.assertEqual(res['mode'], 'cells')

            orders_map = json.loads((root / 'cells/orders/cell.map.json').read_text(encoding='utf-8'))
            users_map = json.loads((root / 'cells/users/cell.map.json').read_text(encoding='utf-8'))
            self.assertEqual(orders_map['surface']['exports'], ['Order', 'create_order'])
            self.assertEqual(users_map['surface']['exports'], ['list_users'])

    def test_stage3_fractal_domains_map_hierarchy(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_file(root, 'domains/billing/cells/invoices/index.ts', 'export const inv = 1;\n')
            write_file(root, 'domains/billing/cells/tax/index.ts', 'export const tax = 1;\n')

            res = topology.run(root, write=True)
            self.assertTrue(res['ok'], res['errors'])
            self.assertEqual(res['mode'], 'domains')
            self.assertTrue((root / 'domains/billing/domain.map.json').is_file())

            root_map = json.loads((root / '.agents/maps/root.map.json').read_text(encoding='utf-8'))
            self.assertEqual(root_map['children'][0]['kind'], 'domain')
            self.assertEqual(root_map['children'][0]['map_path'], 'domains/billing/domain.map.json')

    def test_missing_barrel_filename_grammar_and_file_ceiling(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_file(root, 'src/features/auth/BadName.ts', 'const a = 1;\n' * 10)
            write_file(root, '.agents/foundation.json', json.dumps({'topology': {'max_file_loc': 5}}))

            res = topology.run(root, write=True)
            self.assertFalse(res['ok'])
            joined = '\n'.join(res['errors'])
            self.assertIn('missing a public barrel', joined)
            self.assertIn('Filename grammar violation', joined)
            self.assertIn('File ceiling exceeded', joined)

    def test_cell_budget_warns_then_fails_when_enforced(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_file(root, 'src/features/core/index.ts', 'export const x = 1;\n')
            write_file(root, 'src/features/core/work.ts', 'const n = 1;\n' * 20)
            cfg = {'topology': {'enforce_cell_budgets': False, 'max_cell_loc': 10, 'max_file_loc': 100}}
            write_file(root, '.agents/foundation.json', json.dumps(cfg))

            warn_res = topology.run(root, write=True)
            self.assertTrue(warn_res['ok'], warn_res['errors'])
            self.assertTrue(any('exceeds cap' in w for w in warn_res['warnings']))

            cfg['topology']['enforce_cell_budgets'] = True
            write_file(root, '.agents/foundation.json', json.dumps(cfg))
            fail_res = topology.run(root, write=False)
            self.assertFalse(fail_res['ok'])
            self.assertTrue(any('exceeds cap' in e for e in fail_res['errors']))

    def test_legacy_loc_ratchet(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_file(root, 'src/legacy/old.py', 'x = 1\n' * 12)
            write_file(
                root,
                '.agents/foundation.json',
                json.dumps({'topology': {'legacy_root': 'src/legacy', 'max_legacy_loc': 10}}),
            )
            res = topology.run(root, write=False)
            self.assertFalse(res['ok'])
            self.assertTrue(any('Legacy LoC ratchet breached' in e for e in res['errors']))

    def test_cli_json_exit_codes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_file(root, 'src/features/shop/index.ts', 'export const ok = true;\n')
            cmd = [sys.executable, str(SCRIPTS / 'topology.py'), '--root', str(root), '--json']

            p1 = subprocess.run(cmd, capture_output=True, text=True, check=False)
            self.assertEqual(p1.returncode, 1)
            self.assertFalse(json.loads(p1.stdout)['ok'])

            p2 = subprocess.run([*cmd, '--write'], capture_output=True, text=True, check=False)
            self.assertEqual(p2.returncode, 0, p2.stdout + p2.stderr)
            self.assertTrue(json.loads(p2.stdout)['ok'])


if __name__ == '__main__':
    unittest.main()
