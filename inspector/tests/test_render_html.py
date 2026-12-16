"""Tests for offline HTML rendering, Build Log views, stacked appendices, and escaping."""
from __future__ import annotations

import copy
import tempfile
import unittest
from pathlib import Path

from support import (
    build_multilang_repo, commit_all, init_git_repo,
    make_valid_files, make_valid_map,
)
import render_html
import scan_facts
import validate


class RenderHtmlTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        init_git_repo(self.root)
        build_multilang_repo(self.root)
        self.rev = commit_all(self.root, "initial repo")
        self.facts = scan_facts.scan_repo(self.root, bridge=None)
        self.map_data = make_valid_map(self.facts)
        self.files_data = make_valid_files(self.facts)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def _sample_ledger(self, rev: str) -> list[dict]:
        return [
            {
                "schema": "inspector.ledger-entry/1",
                "entryType": "commit",
                "rev": rev,
                "includedRevs": [rev],
                "date": "2026-12-15T14:00:00Z",
                "branch": "main",
                "sessionId": "sess_alpha",
                "kind": "feature",
                "metrics": {
                    "locDelta": 85, "filesChanged": 2, "blastDeltaPct": 20,
                    "newDeps": [], "reversibility": "moderate",
                    "flags": ["COUPLING_JUMP"], "coverage": "remember_partial",
                },
                "narrative": {
                    "headline": "Connected gatekeeper to rule engine",
                    "summary": "Added direct order validation call during intake.",
                    "capabilities": ["entry_gate", "rule_core"],
                    "what_changed": ["Linked Request Gatekeeper directly into Core Rule Engine."],
                    "strengths": ["Orders fail fast before reaching background workers."],
                    "watchouts": [{
                        "flag": "COUPLING_JUMP",
                        "severity": "high",
                        "plain": "Request Gatekeeper now depends directly on internal rule code.",
                        "pushback": "Introduce a narrow validation contract between entry_gate and rule_core.",
                    }],
                },
                "evidence": {"files": ["src/entry.ts", "schemas/order.schema.json"], "sessionRefs": ["rec1@5#aa"]},
            },
            {
                "schema": "inspector.ledger-entry/1",
                "entryType": "commit",
                "rev": "a" * 40,
                "includedRevs": ["a" * 40],
                "date": "2026-12-14T10:00:00Z",
                "branch": "main",
                "sessionId": "sess_old",
                "kind": "chore",
                "metrics": {
                    "locDelta": 4, "filesChanged": 1, "blastDeltaPct": 0,
                    "newDeps": [], "reversibility": "easy",
                    "flags": [], "coverage": "fallback_regex",
                },
                "narrative": {
                    "headline": "Minor readme formatting pass",
                    "summary": "Cleaned up spacing in top-level notes.",
                    "capabilities": ["entry_gate"],
                    "what_changed": ["Tidied introductory notes."],
                    "strengths": [],
                    "watchouts": [],
                },
                "evidence": {"files": ["README.md"], "sessionRefs": []},
            },
        ]

    def test_renders_tabs_stacked_appendices_drawers_and_badges(self) -> None:
        ledger = self._sample_ledger(self.rev)
        caps, _, squashed = validate.validate_all(
            self.root, self.facts, self.map_data, self.files_data, ledger, strict=True
        )
        # Unreachable fake SHA should be tracked in squashed without failing validation
        self.assertIn("a" * 40, squashed)

        html = render_html.render_report_html(self.facts, self.map_data, self.files_data, ledger, caps, squashed)
        self.assertIn("<!doctype html>", html)
        self.assertIn("System Map", html)
        self.assertIn("Build Log (2)", html)
        self.assertIn("Scan: fallback_regex (partial)", html)

        # Build Log features: copyable pushback, partial coverage pill, chore collapse, grouped+flat views
        self.assertIn("Copy prompt", html)
        self.assertIn("remember partial", html)
        self.assertIn("chore-row", html)
        self.assertIn('id="log-grouped"', html)
        self.assertIn('id="log-flat"', html)

        # Stacked appendices appear in order: Product Code first, Supporting Blueprint right underneath
        idx_prod = html.index("Technical Appendix: Product Code &amp; Fragility Ledger")
        idx_ref = html.index("Supporting Blueprint: Schemas, Config &amp; Guardrails")
        self.assertLess(idx_prod, idx_ref)

        # Inline expandable file drawers and cross-links
        self.assertIn('id="appFilter"', html)
        self.assertIn("Inside this file:", html)
        self.assertIn("Key rules and sections:", html)
        self.assertIn("scoreOrder", html)
        self.assertIn("Core Settings Block", html)
        self.assertIn('data-jump-cap="entry_gate"', html)
        self.assertIn(f'data-jump-rev="{self.rev}"', html)
        self.assertIn('data-jump-file="src/entry.ts"', html)

    def test_omits_second_appendix_when_no_reference_files(self) -> None:
        facts = copy.deepcopy(self.facts)
        facts["referenceFiles"] = []
        files_data = make_valid_files(facts)
        caps, _, squashed = validate.validate_all(
            self.root, facts, self.map_data, files_data, [], strict=True
        )
        html = render_html.render_report_html(facts, self.map_data, files_data, [], caps, squashed)
        self.assertIn("Technical Appendix: Product Code &amp; Fragility Ledger", html)
        self.assertNotIn("Supporting Blueprint: Schemas, Config &amp; Guardrails", html)

    def test_escapes_html_and_json_script_tags(self) -> None:
        map_data = copy.deepcopy(self.map_data)
        map_data["title"] = "Demo <script>alert(1)</script>"
        caps, _, squashed = validate.validate_all(
            self.root, self.facts, map_data, self.files_data, [], strict=True
        )
        html = render_html.render_report_html(self.facts, map_data, self.files_data, [], caps, squashed)
        self.assertNotIn("<script>alert(1)</script>", html)
        self.assertIn("Demo &lt;script&gt;alert(1)&lt;/script&gt;", html)


if __name__ == "__main__":
    unittest.main()

