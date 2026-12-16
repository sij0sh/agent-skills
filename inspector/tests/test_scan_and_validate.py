"""Tests for multi-language scanning, remember bridge paging, and strict validation."""
from __future__ import annotations

import copy
import json
import tempfile
import unittest
from pathlib import Path

from support import (
    build_multilang_repo, commit_all, init_git_repo,
    make_valid_files, make_valid_map, write_mock_remember,
)
import remember_bridge
import scan_facts
import validate


class ScanAndValidateTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        init_git_repo(self.root)
        build_multilang_repo(self.root)
        commit_all(self.root, "initial polyglot repo")

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_multilang_fallback_scan_edges_tests_and_refs(self) -> None:
        facts = scan_facts.scan_repo(self.root, bridge=None)
        self.assertEqual(facts["schema"], "inspector.facts/2")
        self.assertEqual(facts["provenance"]["provider"], "fallback_regex")

        prod_paths = {f["path"] for f in facts["files"]}
        self.assertEqual(prod_paths, {
            "src/entry.ts", "src/core.ts",
            "py_worker/runner.py", "py_worker/rules.py",
            "crates/engine/src/lib.rs", "crates/engine/src/math.rs",
        })
        edge_pairs = {(e["from"], e["to"]) for e in facts["edges"]}
        self.assertIn(("src/entry.ts", "src/core.ts"), edge_pairs)
        self.assertIn(("py_worker/runner.py", "py_worker/rules.py"), edge_pairs)
        self.assertIn(("crates/engine/src/lib.rs", "crates/engine/src/math.rs"), edge_pairs)

        # Inline Rust tests detected; test helpers excluded from targets
        by_path = {f["path"]: f for f in facts["files"]}
        self.assertTrue(by_path["crates/engine/src/math.rs"]["hasInlineTests"])
        self.assertEqual(by_path["src/core.ts"]["testFiles"], ["tests/core.test.ts"])
        helper = next(t for t in facts["tests"] if t["path"] == "tests/_helpers.ts")
        self.assertTrue(helper["isHelper"])
        self.assertEqual(helper["targets"], [])

        # Reference files include manifest, schema, README; exclude lockfile
        ref_paths = {r["path"] for r in facts["referenceFiles"]}
        self.assertIn("package.json", ref_paths)
        self.assertIn("schemas/order.schema.json", ref_paths)
        self.assertIn("README.md", ref_paths)
        self.assertNotIn("package-lock.json", ref_paths)
        self.assertIn("zod", facts["externalDeps"])
        self.assertIn("serde", facts["externalDeps"])

    def test_remember_bridge_paging_and_ast_snapshot(self) -> None:
        mock_dir = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: __import__("shutil").rmtree(mock_dir, ignore_errors=True))
        script, log_path = write_mock_remember(mock_dir, {
            "edges_page1": [
                {"src": "src/entry.ts", "dst": "src/core.ts", "pred": "CALLS_STATIC"},
                {"src": "tests/core.test.ts", "dst": "src/core.ts", "pred": "TESTS"},
            ],
            "edges_page2": [
                {"src": "py_worker/runner.py", "dst": "py_worker/rules.py", "pred": "IMPORTS"},
                {"src": "src/entry.ts", "dst": "schemas/order.schema.json", "pred": "REFERENCES"},
            ],
            "symbols": [
                {"path": "src/core.ts", "name": "scoreOrder", "kind": "function", "line": 2, "end_line": 4},
            ],
            "gaps": [{"kind": "unresolved_import", "n": 2}],
        })
        bridge = remember_bridge.RememberBridge(self.root, remember_bin=str(script))
        facts = scan_facts.scan_repo(self.root, bridge=bridge)

        self.assertEqual(facts["provenance"]["provider"], "remember")
        self.assertEqual(facts["provenance"]["status"], "ok")
        self.assertEqual(facts["provenance"]["gapsCount"], 2)
        self.assertIn({"from": "src/entry.ts", "to": "src/core.ts", "kind": "CALLS_STATIC"}, facts["edges"])
        self.assertIn({"from": "py_worker/runner.py", "to": "py_worker/rules.py", "kind": "IMPORTS"}, facts["edges"])
        schema_ref = next(r for r in facts["referenceFiles"] if r["path"] == "schemas/order.schema.json")
        self.assertEqual(schema_ref["referencedBy"], ["src/entry.ts"])

        # Confirm continuation ref was followed via `show continue:page2`
        calls = [json.loads(ln) for ln in log_path.read_text(encoding="utf-8").splitlines()]
        self.assertTrue(any("show" in c and "continue:page2" in c for c in calls))

    def test_validate_all_passes_clean_fixture(self) -> None:
        facts = scan_facts.scan_repo(self.root, bridge=None)
        map_data = make_valid_map(facts)
        files_data = make_valid_files(facts)
        caps, warnings, squashed = validate.validate_all(self.root, facts, map_data, files_data, [], strict=True)
        self.assertEqual(len(caps), 2)
        self.assertEqual(warnings, [])
        self.assertEqual(squashed, set())

    def test_strict_validation_refusals(self) -> None:
        facts = scan_facts.scan_repo(self.root, bridge=None)
        base_map = make_valid_map(facts)
        base_files = make_valid_files(facts)

        # 1. Unassigned product file
        bad_map = copy.deepcopy(base_map)
        bad_map["capabilities"][0]["files"].pop()
        with self.assertRaisesRegex(ValueError, "unassigned product file"):
            validate.validate_all(self.root, facts, bad_map, base_files, [], strict=True)

        # 2. Unbacked flow arrow (reversed direction has no edge)
        bad_map = copy.deepcopy(base_map)
        bad_map["flows"].append({"from": "rule_core", "to": "entry_gate", "label": "fake arrow"})
        with self.assertRaisesRegex(ValueError, "unbacked flow"):
            validate.validate_all(self.root, facts, bad_map, base_files, [], strict=True)

        # 3. Jargon (backticks) and measured digits refused under --strict
        bad_map = copy.deepcopy(base_map)
        bad_map["summary"] = "Runs `scoreOrder` across 3 languages."
        with self.assertRaisesRegex(ValueError, "jargon|measured number"):
            validate.validate_all(self.root, facts, bad_map, base_files, [], strict=True)

        # 4. Non-ASCII refused
        bad_map = copy.deepcopy(base_map)
        bad_map["title"] = "Polyglot \u2014 Demo"
        with self.assertRaisesRegex(ValueError, "non-ASCII"):
            validate.validate_all(self.root, facts, bad_map, base_files, [], strict=True)

        # 5. Stale blobSha refused under --strict
        bad_files = copy.deepcopy(base_files)
        bad_files["entries"]["src/core.ts"]["blobSha"] = "0" * 40
        with self.assertRaisesRegex(ValueError, "stale blurb"):
            validate.validate_all(self.root, facts, base_map, bad_files, [], strict=True)

        # 6. Unknown symbol on script refused
        bad_files = copy.deepcopy(base_files)
        bad_files["entries"]["src/core.ts"]["pieces"][0]["symbol"] = "doesNotExist"
        with self.assertRaisesRegex(ValueError, "unknown symbol"):
            validate.validate_all(self.root, facts, base_map, bad_files, [], strict=True)

        # 7. Non-null symbol on reference file refused
        bad_files = copy.deepcopy(base_files)
        bad_files["entries"]["package.json"]["pieces"][0]["symbol"] = "main"
        with self.assertRaisesRegex(ValueError, "symbol=null"):
            validate.validate_all(self.root, facts, base_map, bad_files, [], strict=True)

        # 8. Missing Watch-Out for triggered ledger flag refused
        bad_ledger = [{
            "schema": "inspector.ledger-entry/1",
            "entryType": "commit",
            "rev": facts["provenance"]["headSha"],
            "includedRevs": [facts["provenance"]["headSha"]],
            "date": "2026-12-15T12:00:00Z",
            "branch": "main",
            "sessionId": None,
            "kind": "feature",
            "metrics": {
                "locDelta": 40, "filesChanged": 2, "blastDeltaPct": 25,
                "newDeps": [], "reversibility": "moderate",
                "flags": ["COUPLING_JUMP"], "coverage": "fallback_regex",
            },
            "narrative": {
                "headline": "Added shortcut between layers",
                "summary": "Connected request handling directly into internal rules.",
                "capabilities": ["entry_gate"],
                "what_changed": ["Updated the request gatekeeper flow."],
                "strengths": ["Shipped quickly."],
                "watchouts": [],
            },
            "evidence": {"files": ["src/entry.ts"], "sessionRefs": []},
        }]
        with self.assertRaisesRegex(ValueError, "triggered flag COUPLING_JUMP missing"):
            validate.validate_all(self.root, facts, base_map, base_files, bad_ledger, strict=True)


if __name__ == "__main__":
    unittest.main()

