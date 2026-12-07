"""Tests for scripts/workflowlib/topology.py."""
import json
import os
import stat
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
from workflowlib import topology  # noqa: E402


def make_fake_bin(directory, name, body):
    path = Path(directory) / name
    path.write_text('#!/usr/bin/env python3\n' + body, encoding='utf-8')
    path.chmod(path.stat().st_mode | stat.S_IEXEC)
    return path


class TopologyAdapterTests(unittest.TestCase):
    def test_config_defaults_without_record(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg = topology.config(tmp)
            self.assertEqual(cfg, {'pin': None, 'source': None, 'strict': False, 'error': None})

    def test_config_reads_topology_block(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / '.agents').mkdir()
            (root / '.agents' / 'foundation.json').write_text(json.dumps({
                'topology': {'pin': '0.1.0', 'source': 'local', 'strict': True},
            }), encoding='utf-8')
            cfg = topology.config(root)
            self.assertEqual(cfg, {'pin': '0.1.0', 'source': 'local', 'strict': True, 'error': None})

    def test_probe_with_fake_binary_on_path(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / '.agents').mkdir()
            (root / '.agents' / 'foundation.json').write_text(json.dumps({
                'topology': {'pin': '0.1.0', 'source': None, 'strict': False},
            }), encoding='utf-8')
            make_fake_bin(tmp, 'repo-topo', 'import sys\nprint("0.1.0")\n')
            old_path = os.environ.get('PATH', '')
            try:
                os.environ['PATH'] = f'{tmp}{os.pathsep}{old_path}'
                res = topology.probe(root)
                self.assertTrue(res['available'])
                self.assertEqual(res['version'], '0.1.0')
                self.assertTrue(res['match'])
                self.assertIsNone(res['error'])
            finally:
                os.environ['PATH'] = old_path

    def test_run_retries_once_on_exit_2_without_json(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            flag = root / 'attempt.txt'
            bin_path = make_fake_bin(
                tmp,
                'repo-topo',
                f'import json, sys\nfrom pathlib import Path\np = Path({str(flag)!r})\n'
                'if not p.exists():\n  p.write_text("1")\n  sys.exit(2)\n'
                'print(json.dumps({"status": "ok", "violations": []}))\n',
            )
            res = topology.run_argv(root, [str(bin_path), 'build-maps', '--root', str(root), '--check'])
            self.assertEqual(res['status'], 'ok')
            self.assertEqual(res['exit_code'], 0)

    def test_argv_builders(self):
        self.assertEqual(topology.build_maps_argv('.', should_write=True), ['repo-topo', 'build-maps', '--root', '.', '--write'])
        self.assertEqual(topology.scope_pack_argv('.', ['billing']),
                         ['repo-topo', 'scope-pack', '--root', '.', '--intent', 'intra-cell', '--target', 'billing'])
        self.assertEqual(topology.mri_argv('.'), ['repo-topo', 'mri', '--root', '.'])
        self.assertEqual(topology.migration_next_argv('.', verify_advance=True),
                         ['repo-topo', 'migration', 'next', '--root', '.', '--verify-advance'])


if __name__ == '__main__':
    unittest.main()
