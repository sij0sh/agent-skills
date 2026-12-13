"""End-to-end tests for discover.py -> generate.py -> self_test.py."""
from __future__ import annotations

import ast
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent.parent / 'scripts'
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import discover  # noqa: E402
import generate  # noqa: E402
import self_test  # noqa: E402


def write_file(root: Path, rel: str, content: str) -> Path:
    target = root / rel
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding='utf-8')
    return target


def init_git(root: Path) -> None:
    subprocess.run(['git', 'init', '-q'], cwd=root, check=True, capture_output=True)


class TestPipeline(unittest.TestCase):
    def test_brownfield_go_repo_end_to_end(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            init_git(root)
            write_file(root, 'go.mod', 'module example.com/app\n\ngo 1.23\n')
            write_file(root, 'Makefile', 'check:\n\tgolangci-lint run\n\tgo test ./...\n')
            write_file(root, '.golangci.yml', 'linters:\n  enable:\n    - depguard\n')
            write_file(root, '.gitignore', '.env\n.env.*\n')
            write_file(
                root, '.github/workflows/ci.yml',
                'name: ci\non: [push]\njobs:\n  check:\n    runs-on: ubuntu-latest\n    steps:\n'
                '      - run: make check\n      - uses: gitleaks/gitleaks-action@v2\n',
            )
            for idx in range(4):
                write_file(root, f'internal/svc{idx}.go', 'package internal\nfunc f() int { return 1 }\n')
            write_file(root, 'internal/legacy.go', '\n'.join(f'var x{i} = {i}' for i in range(450)) + '\n')

            plan = discover.profile(root)
            self.assertEqual(plan['mode'], 'brownfield')
            self.assertEqual(plan['runner']['kind'], 'make')
            self.assertEqual(plan['languages'][0]['name'], 'go')
            self.assertEqual(plan['loc_budget']['baseline_ratchet'], {'internal/legacy.go': 450})
            self.assertNotIn('maps_cellular', plan['blocks'])

            source = generate.render(plan)
            ast.parse(source)
            self.assertNotIn('def check_maps_cellular', source)

            script = root / 'scripts' / 'guardrails.py'
            script.parent.mkdir(parents=True, exist_ok=True)
            script.write_text(source, encoding='utf-8')

            ok, lines = self_test.run_self_test(script)
            self.assertTrue(ok, '\n'.join(lines))

            proc = subprocess.run(
                [sys.executable, str(script), '--root', str(root), '--skip-runner', '--skip-ci'],
                capture_output=True, text=True,
            )
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)

    def test_brownfield_rust_justfile_profile(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_file(root, 'Cargo.toml', '[package]\nname = "demo"\n')
            write_file(root, 'justfile', 'check:\n    cargo clippy -- -D warnings\n    cargo test\n')
            for idx in range(4):
                write_file(root, f'src/m{idx}.rs', 'pub fn f() -> i32 { 1 }\n')
            plan = discover.profile(root)
            self.assertEqual(plan['runner']['kind'], 'just')
            self.assertEqual(plan['runner']['check_cmd'], ['just', 'check'])
            self.assertEqual(plan['languages'][0]['name'], 'rust')
            self.assertIn('clippy', plan['ci']['required_linter_tokens'])

    def test_cellular_ts_includes_maps_block(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_file(root, 'src/features/auth/index.ts', 'export const login = () => true;\n')
            plan = discover.profile(root)
            self.assertTrue(plan['maps']['enabled'])
            self.assertIn('maps_cellular', plan['blocks'])
            source = generate.render(plan)
            ast.parse(source)
            self.assertIn('def check_maps_cellular', source)


if __name__ == '__main__':
    unittest.main()
