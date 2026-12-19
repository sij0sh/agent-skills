"""Enforce monorepo skill isolation: no cross-skill imports between skills."""
from __future__ import annotations

import ast
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SKILLS = ("foundation", "readme", "remember", "inspector", "vibe-git")


def imported_roots(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    names: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                names.add(alias.name.split(".", 1)[0])
        elif isinstance(node, ast.ImportFrom) and node.module:
            names.add(node.module.split(".", 1)[0])
    return names


class MonorepoBoundaryTests(unittest.TestCase):
    def test_skills_do_not_cross_import(self) -> None:
        violations: list[str] = []
        for skill in SKILLS:
            skill_dir = ROOT / skill
            if not skill_dir.is_dir():
                continue
            other_skills = set(SKILLS) - {skill}
            for py_file in sorted(skill_dir.rglob("*.py")):
                if ".agents" in py_file.parts or "__pycache__" in py_file.parts:
                    continue
                bad = imported_roots(py_file) & other_skills
                if bad:
                    rel = py_file.relative_to(ROOT).as_posix()
                    violations.append(f"{rel} imports {sorted(bad)}")
        self.assertEqual(violations, [])


if __name__ == "__main__":
    unittest.main()
