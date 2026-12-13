"""Enforce stdlib-only imports, module boundaries, and portability in scripts/ and blocks/."""
from __future__ import annotations

import ast
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / 'scripts'
BLOCKS = ROOT / 'blocks'

ALLOWED_SCRIPTS = {'discover', 'generate', 'self_test'}
ALLOWED_BLOCKS = {'core', 'loc_budget', 'ci_parity', 'secrets_hygiene', 'ci_feedback', 'maps_cellular'}
SCRIPT_LOCAL_EDGES = {
    'discover': {'core', 'loc_budget'},
    'generate': {'discover'},
    'self_test': set(),
}
BLOCK_LOCAL_EDGES = {
    'core': set(),
    'loc_budget': set(),
    'ci_parity': {'core'},
    'secrets_hygiene': {'core'},
    'ci_feedback': {'core'},
    'maps_cellular': set(),
}
STDLIB_ALLOWLIST = {
    '__future__', 'argparse', 'ast', 'importlib', 'json', 'math', 'os', 'pathlib',
    'pprint', 're', 'shutil', 'subprocess', 'sys', 'tempfile', 'time', 'tomllib',
    'typing', 'unittest', 'urllib',
}
OPERATOR_PATTERNS = (
    re.compile(r'/home/[A-Za-z0-9._-]+/'),
    re.compile(r'/Users/[A-Za-z0-9._-]+/'),
    re.compile(r'[A-Z]:\\Users\\'),
)


def imported_roots(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding='utf-8'), filename=str(path))
    names: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                names.add(alias.name.split('.', 1)[0])
        elif isinstance(node, ast.ImportFrom) and node.module:
            names.add(node.module.split('.', 1)[0])
    return names


class TestImports(unittest.TestCase):
    def test_expected_surface(self) -> None:
        self.assertEqual({p.stem for p in SCRIPTS.glob('*.py')}, ALLOWED_SCRIPTS)
        self.assertEqual({p.stem for p in BLOCKS.glob('*.py')}, ALLOWED_BLOCKS)

    def test_stdlib_only_and_allowed_edges(self) -> None:
        for mod, allowed_local in SCRIPT_LOCAL_EDGES.items():
            unexpected = imported_roots(SCRIPTS / f'{mod}.py') - (STDLIB_ALLOWLIST | allowed_local)
            self.assertEqual(unexpected, set(), f'scripts/{mod}.py has disallowed imports: {sorted(unexpected)}')
        for mod, allowed_local in BLOCK_LOCAL_EDGES.items():
            unexpected = imported_roots(BLOCKS / f'{mod}.py') - (STDLIB_ALLOWLIST | allowed_local)
            self.assertEqual(unexpected, set(), f'blocks/{mod}.py has disallowed imports: {sorted(unexpected)}')

    def test_pure_blocks_never_spawn_subprocesses(self) -> None:
        for name in ('loc_budget.py', 'maps_cellular.py'):
            self.assertNotIn('subprocess', imported_roots(BLOCKS / name))

    def test_no_shell_true(self) -> None:
        for py_file in [*sorted(SCRIPTS.glob('*.py')), *sorted(BLOCKS.glob('*.py'))]:
            tree = ast.parse(py_file.read_text(encoding='utf-8'), filename=str(py_file))
            for node in ast.walk(tree):
                if isinstance(node, ast.Call):
                    for kw in node.keywords:
                        if kw.arg == 'shell' and isinstance(kw.value, ast.Constant) and kw.value.value is True:
                            self.fail(f'{py_file.name} invokes subprocess with shell=True')

    def test_no_operator_specific_paths(self) -> None:
        targets = [*sorted(SCRIPTS.glob('*.py')), *sorted(BLOCKS.glob('*.py')), ROOT / 'SKILL.md']
        for path in targets:
            if not path.is_file():
                continue
            text = path.read_text(encoding='utf-8')
            for pat in OPERATOR_PATTERNS:
                self.assertIsNone(pat.search(text), f'{path.name} matches operator path pattern {pat.pattern}')


if __name__ == '__main__':
    unittest.main()
