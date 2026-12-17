"""context: emits remember's ContextPacket v1 (tests/schemas/context-packet.v1.json is the contract)."""
import json
import subprocess
import tempfile
import unittest
from pathlib import Path

from schema_check import validate
from support import invoke
import test_investigate as investigate_tests


MINIMAL = {"schema_version": 1, "query": {"goal": "g", "paths": []}, "files": [],
           "budget": {"max_read_bytes": 1, "max_single_file_bytes": 1, "used_bytes": 0}}


class SchemaTests(unittest.TestCase):
    def test_validator_accepts_minimal_and_rejects_drift(self):
        self.assertEqual(validate(MINIMAL), [])
        for bad in ({**MINIMAL, "schema_version": 2}, {**MINIMAL, "closing_anchor": {"say": "x"}},
                    {**MINIMAL, "files": ["src/a.py"]},
                    {**MINIMAL, "files": [{"path": "a", "reason": "ranked", "bytes": 1, "ranges": []}]}):
            self.assertTrue(validate(bad), bad)


class ContextTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.repo, self.cache = self.home / "repo", self.home / "cache"
        files = {"package.json": json.dumps({"scripts": {"test": "node --test"}}),
                 "src/core.py": "def compute(x):\n    return x + 1\n",
                 "src/api.py": "from src.core import compute\n\ndef run():\n    return compute(1)\n",
                 "tests/test_core.py": "from src.core import compute\n\nassert compute(1) == 2\n"}
        for name, text in files.items():
            (self.repo / name).parent.mkdir(parents=True, exist_ok=True)
            (self.repo / name).write_text(text, encoding="utf-8")

    def git_init(self):
        for args in (("init", "-q"), ("add", "."), ("commit", "-qm", "initial")):
            subprocess.run(["git", "-C", str(self.repo), "-c", "user.name=T", "-c", "user.email=t@example.com",
                            *args], check=True)

    def run_context(self, *args):
        p = invoke(["context", *args, "--no-sessions", "--repo", self.repo, "--cache", self.cache])
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        doc = p.json()
        self.assertEqual(validate(doc), [])
        return doc

    def test_emits_valid_v1_with_impact_ordering(self):
        self.git_init()
        doc = self.run_context("Update", "compute", "behavior", "--path", "src/core.py")
        self.assertEqual(doc["schema_version"], 1)
        self.assertEqual(doc["query"], {"goal": "Update compute behavior", "paths": ["src/core.py"]})
        self.assertEqual(doc["test_cmd"], "npm test")
        self.assertEqual(doc["files"][0], {"path": "src/core.py", "reason": "target",
                                           "bytes": (self.repo / "src/core.py").stat().st_size})
        paths = [f["path"] for f in doc["files"]]
        self.assertIn("tests/test_core.py", paths)
        self.assertIn("src/api.py", paths)
        self.assertEqual(doc["budget"]["used_bytes"], sum(f["bytes"] for f in doc["files"]))
        self.assertIs(doc["repo"]["dirty"], False)
        self.assertRegex(doc["repo"]["head"], r"^[0-9a-f]{40}$")
        self.assertFalse({"closing_anchor", "recommended_thinking", "task", "options"} & set(doc))
        self.assertEqual(doc["verification_targets"],
                         [{"path": "tests/test_core.py", "reason": "TESTS", "via": ["src/core.py"]}])
        self.assertEqual(doc["coverage"], {"graph_complete": True, "recordings_complete": False,
                                           "views": dict.fromkeys(("pitfall", "invariant", "task", "decision"),
                                                                  "not_searched")})
        self.assertFalse({"invariants", "prior_recordings"} & set(doc))

    def test_flags(self):
        self.git_init()
        doc = self.run_context("Refactor", "compute", "--path", "src/core.py", "--no-test-cmd",
                               "--max-read-bytes", "32000")
        self.assertNotIn("test_cmd", doc)
        self.assertEqual(doc["budget"]["max_read_bytes"], 32000)
        self.assertEqual(doc["budget"]["max_single_file_bytes"], 14000)

    def test_non_git_directory_omits_repo(self):
        doc = self.run_context("Adjust", "compute", "--path", "src/core.py", "--test-cmd", "make test")
        self.assertNotIn("repo", doc)
        self.assertEqual(doc["test_cmd"], "make test")
        self.assertEqual(doc["files"][0]["path"], "src/core.py")

    def test_generic_goal_still_succeeds(self):
        self.git_init()
        p = invoke(["context", "add", "--path", "src/core.py", "--repo", self.repo, "--cache", self.cache,
                    "--recordings", self.home / "none.jsonl"])
        self.assertEqual(p.returncode, 0, p.stdout)
        self.assertEqual(validate(p.json()), [])

    def test_goal_required(self):
        p = invoke(["context", "--repo", self.repo, "--cache", self.cache, "--no-sessions"])
        self.assertEqual(p.returncode, 2)
        self.assertIn("GOAL", p.json()["error"])

    def test_curated_and_workflow_tables_removed(self):
        names = {row["name"] for row in invoke(["describe", "--format", "json", "--max-bytes", "200000"]).json()
                 ["results"] if row.get("kind") == "table"}
        self.assertIn("sessions", names)
        self.assertFalse(names & {"notes", "assets", "workflow_runs", "workflow_decisions", "recon_snapshots"})


class HistoryEvidenceTests(unittest.TestCase):
    """--include-invariants, prior_recordings and recording coverage from investigate."""

    _base = investigate_tests.InvestigateTests  # reuse its repo + Pi recording builders, not its tests
    setUp, git, commit, session = _base.setUp, _base.git, _base.commit, _base.session

    def context(self, *args):
        p = invoke(["context", *args, "--recordings", self.archive, "--repo", self.repo, "--cache", self.cache],
                   env={name: None for name in investigate_tests.ENV_DROP})
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        doc = p.json()
        self.assertEqual(validate(doc), [])
        return doc

    def test_human_invariant_with_backing_recording(self):
        rec = self.session("old", [("user", "Timestamps in exports must stay UTC; the billing team parses them."),
                                   ("assistant", "Understood.")])
        doc = self.context("export", "button", "table", "--include-invariants")
        self.assertEqual(len(doc["invariants"]), 1)
        inv = doc["invariants"][0]
        self.assertIn("must stay UTC", inv["text"])
        self.assertEqual((inv["authority"], inv["source"]), ("human", "session"))
        self.assertIn("@", inv["cite"])
        self.assertEqual([Path(p).name for p in doc["prior_recordings"]], [rec.name])
        self.assertEqual(doc["coverage"]["views"]["invariant"], "leads_found")
        self.assertIs(doc["coverage"]["recordings_complete"], True)
        bare = self.context("export", "button", "table")
        self.assertFalse({"invariants", "prior_recordings"} & set(bare))


class GoalMapTests(unittest.TestCase):
    """Goal-ranked files, symbol ranges for large files, repo_map."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.repo, self.cache = Path(tmp.name) / "repo", Path(tmp.name) / "cache"
        filler = "".join(f"def helper_{i}(agent):\n    return agent  # {'x' * 60}\n\n\n" for i in range(220))
        convo = "".join(f"    def step_{i}(self):\n        return {i}  # {'y' * 60}\n\n" for i in range(160))
        files = {
            # 25 KB orchestrator that mentions the generic repo word everywhere
            "src/agent.py": "class Agent:\n    def run(self):\n        return 1\n\n\n" + filler,
            "src/config.py": "def default_thinking_level():\n    return 'low'\n\n\ndef load_role_presets():\n    return {}\n",
            "src/other.py": "def unrelated():\n    return 0\n",
            # > 14 KB: a small target method deep inside a long class
            "src/session.py": "class Conversation:\n" + convo + "    def configure_midflight(self):\n"
                              "        return 'queued'\n\n    def flush(self):\n        return None\n",
        }
        for name, text in files.items():
            (self.repo / name).parent.mkdir(parents=True, exist_ok=True)
            (self.repo / name).write_text(text, encoding="utf-8")

    def context(self, *args):
        p = invoke(["context", *args, "--no-sessions", "--no-test-cmd", "--repo", self.repo, "--cache", self.cache])
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        doc = p.json()
        self.assertEqual(validate(doc), [])
        return doc

    def test_goal_ranking_beats_monolith(self):
        doc = self.context("simplify", "default", "thinking", "level", "role", "presets", "for", "agent")
        paths = [f["path"] for f in doc["files"]]
        self.assertEqual(paths[0], "src/config.py")
        self.assertNotIn("ranges", doc["files"][0])
        self.assertEqual(doc["files"][0]["reason"], "ranked")
        self.assertNotIn("src/other.py", paths)
        if "src/agent.py" in paths:
            self.assertLess(paths.index("src/config.py"), paths.index("src/agent.py"))
            self.assertIn("ranges", doc["files"][paths.index("src/agent.py")])

    def test_large_file_slices_innermost_method(self):
        doc = self.context("fix", "queued", "midflight", "configure", "--path", "src/session.py")
        entry = next(f for f in doc["files"] if f["path"] == "src/session.py")
        self.assertEqual(entry["reason"], "target")
        self.assertGreater(entry["bytes"], 14000)
        hit = next(s for s in entry["ranges"] if "Conversation.configure_midflight" in s.get("symbols", ()))
        self.assertGreater(hit["offset"], 150)
        self.assertLessEqual(hit["limit"], 90)

    def test_repo_map_and_opt_out(self):
        doc = self.context("fix", "queued", "midflight", "configure", "--path", "src/session.py")
        rmap = doc["repo_map"]
        self.assertEqual(rmap["tree_paths"], ["src"])
        line = next(x for x in rmap["symbols"] if x.startswith("src/session.py: "))
        self.assertRegex(line, r"Conversation\.configure_midflight\(\d+-\d+\)")
        self.assertIn("Conversation.flush(", line)  # sibling of the matched member
        self.assertFalse(any(x.startswith("src/config.py") for x in rmap["symbols"]))  # whole reads need no map
        bare = self.context("fix", "queued", "midflight", "configure", "--path", "src/session.py",
                               "--no-repo-map", "--max-single-file-bytes", "100000")
        self.assertNotIn("repo_map", bare)
        whole = next(f for f in bare["files"] if f["path"] == "src/session.py")
        self.assertNotIn("ranges", whole)
        self.assertEqual(bare["budget"]["max_single_file_bytes"], 100000)

    def test_read_budget_overflow_goes_to_map(self):
        doc = self.context("fix", "queued", "midflight", "configure", "default", "thinking", "presets",
                           "--path", "src/session.py", "--max-read-bytes", "50")
        paths = [f["path"] for f in doc["files"]]
        self.assertNotIn("src/config.py", paths)  # over budget: mapped, not emitted
        self.assertTrue(any(x.startswith("src/config.py: ") for x in doc["repo_map"]["symbols"]))
        self.assertEqual(doc["budget"]["max_read_bytes"], 50)
        self.assertLessEqual(doc["budget"]["used_bytes"], 50)


if __name__ == "__main__":
    unittest.main()
