"""Enforce stdlib-only imports, module boundaries, and portability in scripts/."""
from __future__ import annotations

import ast
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / 'scripts'

ALLOWED_SCRIPTS = {'topology', 'check_convictions', 'check_guardrails'}
LOCAL_EDGES = {
    'topology': set(),
    'check_convictions': {'topology'},
    'check_guardrails': {'check_convictions'},
}
STDLIB_ALLOWLIST = {
    '__future__', 'argparse', 'ast', 'json', 'math', 'os',
    'pathlib', 're', 'shutil', 'subprocess', 'sys', 'time', 'typing', 'urllib',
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
    def test_expected_script_surface(self) -> None:
        found = {p.stem for p in SCRIPTS.glob('*.py')}
        self.assertEqual(found, ALLOWED_SCRIPTS)

    def test_stdlib_only_and_allowed_edges(self) -> None:
        for mod, allowed_local in LOCAL_EDGES.items():
            imports = imported_roots(SCRIPTS / f'{mod}.py')
            allowed = STDLIB_ALLOWLIST | allowed_local
            unexpected = imports - allowed
            self.assertEqual(unexpected, set(), f'{mod}.py has disallowed imports: {sorted(unexpected)}')

    def test_topology_never_spawns_subprocesses(self) -> None:
        self.assertNotIn('subprocess', imported_roots(SCRIPTS / 'topology.py'))

    def test_no_shell_true_in_scripts(self) -> None:
        for py_file in sorted(SCRIPTS.glob('*.py')):
            tree = ast.parse(py_file.read_text(encoding='utf-8'), filename=str(py_file))
            for node in ast.walk(tree):
                if isinstance(node, ast.Call):
                    for kw in node.keywords:
                        if kw.arg == 'shell' and isinstance(kw.value, ast.Constant) and kw.value.value is True:
                            self.fail(f'{py_file.name} invokes subprocess with shell=True')

    def test_no_operator_specific_paths(self) -> None:
        targets = [*sorted(SCRIPTS.glob('*.py')), ROOT / 'SKILL.md']
        for path in targets:
            if not path.is_file():
                continue
            text = path.read_text(encoding='utf-8')
            for pat in OPERATOR_PATTERNS:
                self.assertIsNone(pat.search(text), f'{path.name} matches operator path pattern {pat.pattern}')


if __name__ == '__main__':
    unittest.main()
