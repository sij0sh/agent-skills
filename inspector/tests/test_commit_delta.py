"""Tests for commit_delta flags, remember --include-current, and reportflow CLI."""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from support import (
    REPORTFLOW, build_multilang_repo, commit_all, init_git_repo,
    make_valid_files, make_valid_map, write_file, write_mock_remember,
)
import commit_delta
import remember_bridge
import reportflow
import scan_facts


class CommitDeltaTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        init_git_repo(self.root)
        build_multilang_repo(self.root)
        self.base_rev = commit_all(self.root, "initial commit")
        self.base_facts = scan_facts.scan_repo(self.root, bridge=None)
        self.map_data = make_valid_map(self.base_facts)
        self.files_data = make_valid_files(self.base_facts)

    def tearDown(self) -> None:
        shutil.rmtree(reportflow.run_dir(self.root), ignore_errors=True)
        self._tmp.cleanup()

    def test_fallback_flags_bloat_dep_unverified_and_weakened_tests(self) -> None:
        # Grow core.ts past 500 lines, add a new npm dependency, and shrink test file
        filler = "\n".join(f"export const v{i} = {i};" for i in range(510))
        write_file(self.root, "src/core.ts", f'import {{ z }} from "zod";\nexport function scoreOrder(id: string) {{ return z.string().parse(id); }}\n{filler}\n')
        write_file(self.root, "package.json", """
            {
              "name": "polyglot-demo",
              "version": "1.0.0",
              "main": "dist/entry.js",
              "dependencies": { "zod": "^3.23.0", "lodash": "^4.17.21" }
            }
        """)
        write_file(self.root, "tests/core.test.ts", "// deleted assertions\n")
        rev = commit_all(self.root, "big unverified refactor")

        facts = scan_facts.scan_repo(self.root, bridge=None)
        pkt = commit_delta.build_commit_packet(self.root, rev, facts, self.map_data, self.files_data, bridge=None)
        flags = set(pkt["metrics"]["flags"])
        self.assertEqual(pkt["coverage"], "fallback_regex")
        self.assertFalse(pkt["trivial"])
        self.assertIn("BLOAT_CEILING", flags)
        self.assertIn("NEW_DEPENDENCY", flags)
        self.assertIn("TEST_WEAKENED", flags)
        self.assertEqual(pkt["metrics"]["newDeps"], ["lodash"])
        self.assertEqual(pkt["metrics"]["reversibility"], "hard")
        self.assertIn("src/core.ts", pkt["staleBlurbs"])
        self.assertIn("package.json", pkt["staleBlurbs"])

    def test_trivial_chore_commit(self) -> None:
        write_file(self.root, "README.md", "# Polyglot Demo\n\nUpdated line.\n")
        rev = commit_all(self.root, "docs tweak")
        facts = scan_facts.scan_repo(self.root, bridge=None)
        pkt = commit_delta.build_commit_packet(self.root, rev, facts, self.map_data, self.files_data, bridge=None)
        self.assertTrue(pkt["trivial"])
        self.assertEqual(pkt["metrics"]["flags"], [])
        self.assertEqual(pkt["metrics"]["reversibility"], "easy")

    def test_remember_bridge_flags_and_include_current(self) -> None:
        # Modify 40 product lines with no test change
        body = "\n".join(f"export const step{i} = {i};" for i in range(40))
        write_file(self.root, "src/entry.ts", f'import {{ scoreOrder }} from "./core.js";\nexport function handleRequest(id: string) {{ return scoreOrder(id); }}\n{body}\n')
        rev = commit_all(self.root, "add retry loop")

        mock_dir = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: shutil.rmtree(mock_dir, ignore_errors=True))
        script, log_path = write_mock_remember(mock_dir, {
            "partial": True,
            "edges_page1": [{"src": "src/entry.ts", "dst": "src/core.ts", "pred": "IMPORTS"}],
            "trace": [
                {"session": "sess_live_42", "section": "observation", "dimension": "verified", "outcome": "failed", "ref": "rec1@10#aa"},
            ],
            "inspect": [
                {"section": "preflight", "kind": "historical_scar", "excerpt": "Retry loop previously deadlocked on shutdown"},
                {"kind": "cross_cutting_sibling", "path": "py_worker/runner.py"},
            ],
            "signals": [
                {"categories": ["failure_after_fix"], "excerpt": "still failing", "ref": "rec1@12#bb"},
                {"categories": ["correction_candidate", "test_weakened_after_failure"], "excerpt": "revert that", "ref": "rec1@14#cc"},
            ],
            "presets": {
                "test_weakening_sessions": [{"session": "sess_live_42"}],
                "vision_drift_tests": [{"revised_paths": ["src/entry.ts"]}],
            },
            "digests": [{"session": "sess_live_42", "user_prompts": "Add an automatic retry loop for stalled runs"}],
            "revisions": [{"relation": "possible_revision", "matched": ["src/entry.ts"]}],
        })
        bridge = remember_bridge.RememberBridge(self.root, remember_bin=str(script))
        facts = scan_facts.scan_repo(self.root, bridge=bridge)
        pkt = commit_delta.build_commit_packet(self.root, rev, facts, self.map_data, self.files_data, bridge=bridge)

        self.assertEqual(pkt["coverage"], "remember_partial")
        self.assertEqual(pkt["sessionId"], "sess_live_42")
        self.assertEqual(pkt["sessionContext"]["verifiedOutcome"], "failed")
        self.assertEqual(pkt["sessionContext"]["scars"], ["Retry loop previously deadlocked on shutdown"])
        self.assertEqual(pkt["sessionContext"]["userPrompts"], ["Add an automatic retry loop for stalled runs"])
        flags = set(pkt["metrics"]["flags"])
        self.assertTrue({"COUPLING_JUMP", "TEST_WEAKENED", "UNVERIFIED_CHANGE", "SESSION_THRASH", "DESIGN_REVERSAL"} <= flags)

        # Verify --include-current was passed to trace, inspect, signals, and presets
        calls = [json.loads(ln) for ln in log_path.read_text(encoding="utf-8").splitlines()]
        history_ops = [c for c in calls if any(op in c for op in ("trace", "inspect", "signals", "--preset"))]
        self.assertGreaterEqual(len(history_ops), 4)
        for call in history_ops:
            self.assertIn("--include-current", call)

        # Merge immutability: agent draft cannot tamper with metrics.flags or locDelta
        draft = {
            "kind": "feature",
            "metrics": {"flags": [], "locDelta": 0},
            "narrative": {"headline": "Added retry loop", "summary": "Retries stalled jobs.", "capabilities": ["entry_gate"], "what_changed": ["Added retry step."], "strengths": [], "watchouts": []},
        }
        merged = commit_delta.merge_ledger_entry(pkt, draft)
        self.assertEqual(merged["metrics"]["flags"], pkt["metrics"]["flags"])
        self.assertEqual(merged["metrics"]["locDelta"], pkt["metrics"]["locDelta"])

    def test_reportflow_cli_end_to_end_and_temp_cleanup(self) -> None:
        # Commit initial map.json and files.json
        ddir = self.root / "docs" / "report-data"
        ddir.mkdir(parents=True)
        (ddir / "map.json").write_text(json.dumps(self.map_data, indent=2), encoding="utf-8")
        (ddir / "files.json").write_text(json.dumps(self.files_data, indent=2), encoding="utf-8")
        rev = commit_all(self.root, "seed report blueprints")

        def run_cli(*args: str) -> subprocess.CompletedProcess:
            return subprocess.run(
                [sys.executable, str(REPORTFLOW), "--root", str(self.root), *args],
                capture_output=True, text=True,
            )

        res = run_cli("prep-commit", "--rev", rev)
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertTrue((reportflow.run_dir(self.root) / "commit-packet.json").is_file())

        draft_path = self.root / "tmp_draft.json"
        draft_path.write_text(json.dumps({
            "kind": "chore",
            "narrative": {
                "headline": "Seeded initial simple terms blueprints",
                "summary": "Recorded baseline capability map and file descriptions.",
                "capabilities": ["entry_gate"],
                "what_changed": ["Initialized baseline capability and file descriptions."],
                "strengths": ["Creates a baseline for tracking future changes."],
                "watchouts": [],
            },
        }), encoding="utf-8")

        res = run_cli("append", "--draft", str(draft_path))
        self.assertEqual(res.returncode, 0, res.stderr)
        draft_path.unlink()

        res = run_cli("verify")
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertIn("PASS:", res.stdout)
        self.assertTrue((self.root / "docs" / "report.html").is_file())
        self.assertFalse(reportflow.run_dir(self.root).exists())


if __name__ == "__main__":
    unittest.main()

