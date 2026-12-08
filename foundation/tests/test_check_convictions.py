"""Unit and CLI tests for scripts/check_convictions.py."""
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

import check_convictions  # noqa: E402
import topology  # noqa: E402


def write_file(base: Path, rel: str, content: str) -> Path:
    target = base / rel
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding='utf-8')
    return target


def git_init_add(root: Path) -> None:
    subprocess.run(['git', 'init', '-q'], cwd=root, check=True)
    subprocess.run(['git', 'add', '-A'], cwd=root, check=True)


def status_map(result: dict) -> dict[str, str]:
    return {c['id']: c['status'] for c in result['convictions']}


def make_python_repo(root: Path) -> None:
    write_file(
        root,
        'mise.toml',
        '[tools]\npython = "3.14"\nruff = "0.17"\n\n'
        '[settings]\nlockfile = true\n\n'
        '[tasks.setup]\nrun = "mise install"\n\n'
        '[tasks.lint]\nrun = "ruff check ."\n\n'
        '[tasks.test]\nrun = "python3 -m unittest discover -s tests"\n\n'
        '[tasks.secrets]\nrun = "gitleaks detect --no-banner --redact"\n\n'
        '[tasks.check]\ndepends = ["lint", "test", "secrets"]\n',
    )
    write_file(root, 'mise.lock', '# lock\n')
    write_file(root, '.gitignore', '.env\n.env.*\n!.env.example\n.agents/artifacts/\n')
    write_file(root, '.env.example', 'API_KEY=\n')
    write_file(root, '.github/workflows/ci.yml', 'jobs:\n  check:\n    steps:\n      - run: mise run check\n')
    write_file(root, '.github/CODEOWNERS', 'mise.toml @owner\nruff.toml @owner\n')
    write_file(root, 'tests/test_imports.py', 'import unittest\n')
    write_file(root, 'scripts/app.py', 'def main():\n    return 0\n')
    git_init_add(root)


def make_cellular_js_repo(root: Path) -> None:
    write_file(
        root,
        'mise.toml',
        '[tools]\nnode = "24"\n\n'
        '[settings]\nlockfile = true\n\n'
        '[tasks.setup]\nrun = "pnpm install --frozen-lockfile"\n\n'
        '[tasks.arch]\nrun = "pnpm arch && python3 scripts/topology.py --root ."\n\n'
        '[tasks.lint]\nrun = "pnpm lint"\n\n'
        '[tasks.test]\nrun = "pnpm test"\n\n'
        '[tasks."maps:write"]\nrun = "python3 scripts/topology.py --root . --write"\n\n'
        '[tasks.secrets]\nrun = "gitleaks detect --no-banner --redact"\n\n'
        '[tasks.guard]\nrun = "ci-guard gate --base HEAD~1 --head HEAD"\n\n'
        '[tasks.check]\ndepends = ["arch", "lint", "test", "secrets"]\n',
    )
    write_file(root, 'mise.lock', '# lock\n')
    write_file(
        root,
        'package.json',
        json.dumps({
            'scripts': {
                'arch': 'depcruise src --config .dependency-cruiser.cjs',
                'lint': 'biome ci src && tsc --noEmit && knip',
                'test': 'vitest run',
            }
        }),
    )
    write_file(root, 'tsconfig.json', '{}\n')
    write_file(root, '.dependency-cruiser.cjs', 'module.exports = { forbidden: [] };\n')
    write_file(root, '.gitignore', '.env\n.env.*\n!.env.example\n.agents/artifacts/\n')
    write_file(
        root,
        '.github/workflows/ci.yml',
        'jobs:\n  check:\n    steps:\n      - run: mise run check\n      - run: mise run guard\n',
    )
    write_file(root, 'src/features/billing/index.ts', 'export const billing = 1;\n')
    topology.run(root, write=True)
    git_init_add(root)


class TestCheckConvictions(unittest.TestCase):
    def test_passing_non_cellular_python_repo(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            make_python_repo(root)
            res = check_convictions.run(root)
            self.assertTrue(res['ok'], res['convictions'])
            smap = status_map(res)
            self.assertEqual(smap['derived-maps'], 'na')
            self.assertEqual(smap['hexagonal-boundaries'], 'pass')
            self.assertEqual(smap['tamper-resistance'], 'pass')

    def test_passing_cellular_js_repo_with_pnpm_expansion(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            make_cellular_js_repo(root)
            res = check_convictions.run(root)
            self.assertTrue(res['ok'], res['convictions'])
            self.assertTrue(all(v == 'pass' for v in status_map(res).values()))

    def test_runtime_parity_rejects_latest_placeholder_and_unmatched_ci(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            make_python_repo(root)
            write_file(
                root,
                'mise.toml',
                '[tools]\npython = "latest"\n\n'
                '[settings]\nlockfile = true\n\n'
                '[tasks.setup]\nrun = "echo setup here"\n\n'
                '[tasks.lint]\nrun = "ruff check ."\n\n'
                '[tasks.test]\nrun = "python3 -m unittest"\n\n'
                '[tasks.check]\ndepends = ["lint", "test"]\n',
            )
            write_file(root, '.github/workflows/ci.yml', 'jobs:\n  check:\n    steps:\n      - run: echo hi\n')
            res = check_convictions.run(root)
            self.assertIn('runtime-parity', res['failed'])

    def test_unwired_boundary_tool_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            make_cellular_js_repo(root)
            write_file(
                root,
                'package.json',
                json.dumps({'scripts': {'arch': 'echo nope', 'lint': 'biome ci src && tsc && knip', 'test': 'vitest'}}),
            )
            res = check_convictions.run(root)
            self.assertIn('hexagonal-boundaries', res['failed'])

    def test_non_cellular_file_ceiling_and_stale_maps_fail(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            make_python_repo(root)
            write_file(root, 'scripts/huge.py', 'x = 1\n' * 405)
            res = check_convictions.run(root)
            self.assertIn('topology-budgets', res['failed'])

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            make_cellular_js_repo(root)
            write_file(root, 'src/features/billing/index.ts', 'export const changed = 2;\n')
            res = check_convictions.run(root)
            self.assertIn('derived-maps', res['failed'])

    def test_ts_static_hygiene_requires_tsc_and_knip(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            make_cellular_js_repo(root)
            write_file(
                root,
                'package.json',
                json.dumps({'scripts': {'arch': 'depcruise src', 'lint': 'biome ci src', 'test': 'vitest'}}),
            )
            res = check_convictions.run(root)
            self.assertIn('static-hygiene', res['failed'])

    def test_secrets_hygiene_catches_tracked_env_and_artifacts(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            make_python_repo(root)
            write_file(root, '.env', 'SECRET=1\n')
            write_file(root, '.agents/artifacts/guard/gate.json', '{"status":"pass"}\n')
            subprocess.run(['git', 'add', '-f', '.env', '.agents/artifacts/guard/gate.json'], cwd=root, check=True)
            res = check_convictions.run(root)
            self.assertIn('secrets-hygiene', res['failed'])
            self.assertIn('tamper-resistance', res['failed'])

    def test_na_override_and_invalid_record(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            make_python_repo(root)
            (root / '.github' / 'CODEOWNERS').unlink()
            write_file(root, '.agents/foundation.json', json.dumps({'na': ['tamper-resistance']}))
            res = check_convictions.run(root)
            self.assertTrue(res['ok'], res['convictions'])
            self.assertEqual(status_map(res)['tamper-resistance'], 'na')

            write_file(root, '.agents/foundation.json', '{bad json')
            bad = check_convictions.run(root)
            self.assertIn('foundation-record', bad['failed'])

    def test_cli_root_flag_ignores_unrelated_cwd(self) -> None:
        with tempfile.TemporaryDirectory() as target_tmp, tempfile.TemporaryDirectory() as other_tmp:
            target = Path(target_tmp)
            make_python_repo(target)
            proc = subprocess.run(
                [sys.executable, str(SCRIPTS / 'check_convictions.py'), '--root', str(target), '--json'],
                cwd=other_tmp,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            payload = json.loads(proc.stdout)
            self.assertTrue(payload['ok'])
            self.assertEqual(Path(payload['root']).resolve(), target.resolve())


if __name__ == '__main__':
    unittest.main()
