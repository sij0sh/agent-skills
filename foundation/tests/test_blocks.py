"""Unit and regression tests for foundation/blocks/*.py."""
from __future__ import annotations

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

BLOCKS = Path(__file__).resolve().parent.parent / 'blocks'
if str(BLOCKS) not in sys.path:
    sys.path.insert(0, str(BLOCKS))

import ci_feedback  # noqa: E402
import ci_parity  # noqa: E402
import core  # noqa: E402
import loc_budget  # noqa: E402
import maps_cellular  # noqa: E402
import secrets_hygiene  # noqa: E402


def write_file(root: Path, rel: str, content: str) -> Path:
    target = root / rel
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding='utf-8')
    return target


def init_git(root: Path) -> None:
    subprocess.run(['git', 'init', '-q'], cwd=root, check=True, capture_output=True)


class TestLocBudget(unittest.TestCase):
    def test_go_and_rust_oversized_files_fail_and_tests_ignored(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_file(root, 'pkg/main.go', '\n'.join(f'var x{i} = {i}' for i in range(405)) + '\n')
            write_file(root, 'pkg/main_test.go', '\n'.join(f'var t{i} = {i}' for i in range(600)) + '\n')
            write_file(root, 'vendor/dep.go', '\n'.join(f'var v{i} = {i}' for i in range(600)) + '\n')
            status, details = loc_budget.check_loc_budget(root, {'loc_budget': {'max_file_loc': 400}})
            self.assertEqual(status, 'fail')
            self.assertTrue(any('pkg/main.go' in d for d in details))
            self.assertFalse(any('main_test.go' in d or 'vendor/' in d for d in details))

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_file(root, 'src/lib.rs', '\n'.join(f'const X{i}: i32 = {i};' for i in range(405)) + '\n')
            write_file(root, 'target/gen.rs', '\n'.join(f'const G{i}: i32 = {i};' for i in range(600)) + '\n')
            status, details = loc_budget.check_loc_budget(root, {'loc_budget': {'max_file_loc': 400}})
            self.assertEqual(status, 'fail')
            self.assertTrue(any('src/lib.rs' in d for d in details))
            self.assertFalse(any('target/' in d for d in details))

    def test_zero_files_refuses_silent_pass(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            status, details = loc_budget.check_loc_budget(root, {'loc_budget': {'max_file_loc': 400}})
            self.assertEqual(status, 'fail')
            self.assertTrue(any('Refusing silent PASS' in d for d in details))
            status_allow, _ = loc_budget.check_loc_budget(
                root, {'loc_budget': {'max_file_loc': 400, 'allow_empty_repo': True}},
            )
            self.assertEqual(status_allow, 'skip')

    def test_brownfield_baseline_ratchet(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            cfg = {'loc_budget': {'max_file_loc': 400, 'baseline_ratchet': {'legacy.go': 612}}}
            write_file(root, 'legacy.go', '\n'.join(f'var x{i} = {i}' for i in range(612)) + '\n')
            st, _ = loc_budget.check_loc_budget(root, cfg)
            self.assertEqual(st, 'pass')

            write_file(root, 'legacy.go', '\n'.join(f'var x{i} = {i}' for i in range(613)) + '\n')
            st, details = loc_budget.check_loc_budget(root, cfg)
            self.assertEqual(st, 'fail')
            self.assertTrue(any('Ratchet breached' in d for d in details))

            write_file(root, 'legacy.go', '\n'.join(f'var x{i} = {i}' for i in range(580)) + '\n')
            st, details = loc_budget.check_loc_budget(root, cfg)
            self.assertEqual(st, 'pass')
            self.assertTrue(any('Ratchet shrunk' in d for d in details))

            write_file(root, 'legacy.go', '\n'.join(f'var x{i} = {i}' for i in range(390)) + '\n')
            st, details = loc_budget.check_loc_budget(root, cfg)
            self.assertEqual(st, 'pass')
            self.assertTrue(any('Ratchet cleared' in d for d in details))


class TestCiParityAndSecrets(unittest.TestCase):
    def test_commented_yaml_and_if_false_rejected(self) -> None:
        yaml_text = (
            'name: ci\non: [push]\njobs:\n  check:\n    runs-on: ubuntu-latest\n    steps:\n'
            '      # - run: make check\n'
            '      - if: false\n'
            '        run: gitleaks detect\n'
            '      - if: ${{ false }}\n'
            '        run: golangci-lint run\n'
            '      - run: |\n'
            '          # gitleaks detect\n'
            '          echo placeholder\n'
        )
        self.assertEqual(core.extract_active_workflow_commands(yaml_text), [])

    def test_makefile_and_pytest_parity_passes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_file(root, 'Makefile', 'check:\n\tpytest tests/test_imports.py\n\truff check .\n')
            write_file(
                root, '.github/workflows/ci.yml',
                'name: ci\non: [push]\njobs:\n  check:\n    runs-on: ubuntu-latest\n    steps:\n'
                '      - run: make check\n',
            )
            cfg = {
                'runner': {'kind': 'make'},
                'ci': {'required_ci_tokens': ['make check'], 'required_linter_tokens': ['ruff']},
                'boundaries': {'required_tokens': ['pytest', 'unittest']},
            }
            st, _ = ci_parity.check_ci_parity(root, cfg)
            self.assertEqual(st, 'pass')

    def test_mise_multiline_and_array_tasks_parsed(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_file(
                root, 'mise.toml',
                '[tools]\npython = "3.14"\n\n[settings]\nlockfile = true\n\n'
                '[tasks.check]\nrun = ["ruff check .", "pytest -q"]\n',
            )
            mise = core.parse_mise_toml(root)
            self.assertTrue(mise['lockfile'])
            self.assertIn('ruff check .', mise['tasks']['check']['run'])
            self.assertIn('pytest -q', mise['tasks']['check']['run'])

    def test_secrets_hygiene_rejects_commented_gitignore_and_scanner(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            init_git(root)
            write_file(root, '.gitignore', '# .env\n!.env.local\n')
            write_file(
                root, '.github/workflows/ci.yml',
                'name: ci\njobs:\n  c:\n    steps:\n      # - run: gitleaks detect\n',
            )
            st, details = secrets_hygiene.check_secrets_hygiene(
                root, {'runner': {'kind': 'none'}, 'ci': {'required_secret_tokens': ['gitleaks']}},
            )
            self.assertEqual(st, 'fail')
            self.assertTrue(any('.gitignore' in d for d in details))
            self.assertTrue(any('secret scanner' in d for d in details))


class TestCiFeedback(unittest.TestCase):
    def test_skipped_and_neutral_runs_fail(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_file(root, '.github/workflows/ci.yml', 'name: ci\n')
            for concl in ('skipped', 'neutral', None):
                git_vals = [(0, ''), (0, 'abc1234567890'), (0, 'origin/main'), (0, 'https://github.com/o/r.git')]
                payload = {'workflow_runs': [{'name': 'ci', 'status': 'completed', 'conclusion': concl}]}
                with (
                    mock.patch.object(ci_feedback, 'git_cmd', side_effect=git_vals),
                    mock.patch.object(ci_feedback, '_gh_api_get', return_value=(payload, None)),
                ):
                    st, details = ci_feedback.check_ci_feedback(root, {'ci': {'required_workflows': ['ci']}}, wait=False)
                self.assertEqual(st, 'fail', f'Expected fail for conclusion={concl!r}, got {st}: {details}')

    def test_success_with_non_required_skipped_passes_with_note(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_file(root, '.github/workflows/ci.yml', 'name: ci\n')
            git_vals = [(0, ''), (0, 'abc1234567890'), (0, 'origin/main'), (0, 'https://github.com/o/r.git')]
            payload = {
                'workflow_runs': [
                    {'name': 'ci', 'status': 'completed', 'conclusion': 'success'},
                    {'name': 'docs', 'status': 'completed', 'conclusion': 'skipped'},
                ],
            }
            with (
                mock.patch.object(ci_feedback, 'git_cmd', side_effect=git_vals),
                mock.patch.object(ci_feedback, '_gh_api_get', return_value=(payload, None)),
            ):
                st, details = ci_feedback.check_ci_feedback(root, {'ci': {'required_workflows': ['ci']}}, wait=False)
            self.assertEqual(st, 'pass')
            self.assertTrue(any('docs [skipped]' in d for d in details))


class TestMapsCellular(unittest.TestCase):
    def test_write_and_verify_maps(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_file(root, 'src/features/billing/index.ts', 'export const charge = () => 1;\n')
            cfg = {'maps': {'enabled': True}}
            st, details = maps_cellular.check_maps_cellular(root, cfg, write=False)
            self.assertEqual(st, 'fail')
            self.assertTrue(any('is stale' in d for d in details))

            st_w, _ = maps_cellular.check_maps_cellular(root, cfg, write=True)
            self.assertEqual(st_w, 'pass')
            self.assertTrue((root / '.agents' / 'maps' / 'root.map.json').is_file())
            self.assertTrue((root / 'src/features/billing/cell.map.json').is_file())

            st_ok, _ = maps_cellular.check_maps_cellular(root, cfg, write=False)
            self.assertEqual(st_ok, 'pass')


if __name__ == '__main__':
    unittest.main()
