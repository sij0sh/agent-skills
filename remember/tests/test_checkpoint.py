"""checkpoint: emits retcon's CuratedCheckpoint v2 (vendored schema is the contract)."""
import json
import subprocess
import tempfile
import unittest
from pathlib import Path

from schema_check import SCHEMAS, validate
from support import invoke


class SchemaTests(unittest.TestCase):
    def test_validator_agrees_with_retcon_fixtures(self):
        for path in sorted((SCHEMAS / "fixtures").glob("*.json")):
            errs = validate(json.loads(path.read_text(encoding="utf-8")))
            self.assertEqual(not errs, path.name.startswith("valid-"), (path.name, errs))


class CheckpointTests(unittest.TestCase):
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

    def run_checkpoint(self, *args):
        p = invoke(["checkpoint", *args, "--no-sessions", "--repo", self.repo, "--cache", self.cache])
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        doc = p.json()
        self.assertEqual(validate(doc), [])
        return doc

    def test_emits_valid_v2_with_impact_ordering(self):
        self.git_init()
        doc = self.run_checkpoint("Update", "compute", "behavior", "--path", "src/core.py")
        self.assertEqual(doc["recommended_thinking"], "low")
        self.assertEqual(doc["baseline_cmd"], "npm test")
        self.assertEqual(doc["files"][0], "src/core.py")
        self.assertIn("tests/test_core.py", doc["files"])
        self.assertIn("src/api.py", doc["files"])
        self.assertIs(doc["repo"]["dirty"], False)
        self.assertRegex(doc["repo"]["head"], r"^[0-9a-f]{40}$")
        self.assertIn("think", doc["closing_anchor"])
        self.assertNotIn("verified_invariants", doc)

    def test_thinking_off_and_flags(self):
        self.git_init()
        doc = self.run_checkpoint("Refactor", "compute", "--path", "src/core.py", "--write-path", "src/core.py",
                                  "--thinking", "off", "--prompt-style", "contract", "--no-baseline",
                                  "--max-read-bytes", "32000")
        self.assertNotIn("orient_think", doc)
        self.assertNotIn("think", doc["closing_anchor"])
        self.assertNotIn("baseline_cmd", doc)
        self.assertEqual(doc["task"]["write_paths"], ["src/core.py"])
        self.assertEqual(doc["options"], {"maxReadBytes": 32000, "prompt_style": "contract"})

    def test_non_git_directory_omits_repo(self):
        doc = self.run_checkpoint("Adjust", "compute", "--path", "src/core.py", "--baseline", "make test")
        self.assertNotIn("repo", doc)
        self.assertEqual(doc["baseline_cmd"], "make test")
        self.assertEqual(doc["files"][0], "src/core.py")

    def test_generic_goal_still_succeeds(self):
        self.git_init()
        p = invoke(["checkpoint", "add", "--path", "src/core.py", "--repo", self.repo, "--cache", self.cache,
                    "--recordings", self.home / "none.jsonl"])
        self.assertEqual(p.returncode, 0, p.stdout)
        self.assertEqual(validate(p.json()), [])

    def test_goal_required(self):
        p = invoke(["checkpoint", "--repo", self.repo, "--cache", self.cache, "--no-sessions"])
        self.assertEqual(p.returncode, 2)
        self.assertIn("GOAL", p.json()["error"])

    def test_curated_and_workflow_tables_removed(self):
        names = {row["name"] for row in invoke(["describe", "--format", "json", "--max-bytes", "200000"]).json()
                 ["results"] if row.get("kind") == "table"}
        self.assertIn("sessions", names)
        self.assertFalse(names & {"notes", "assets", "workflow_runs", "workflow_decisions", "recon_snapshots"})



class GoalMapTests(unittest.TestCase):
    """Goal-ranked files, symbol slices for large files, repo_map (retcon B-map)."""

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

    def checkpoint(self, *args):
        p = invoke(["checkpoint", *args, "--no-sessions", "--no-baseline", "--repo", self.repo, "--cache", self.cache])
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        doc = p.json()
        self.assertEqual(validate(doc), [])
        return doc

    def test_goal_ranking_beats_monolith(self):
        doc = self.checkpoint("simplify", "default", "thinking", "level", "role", "presets", "for", "agent")
        paths = [f if isinstance(f, str) else f["path"] for f in doc["files"]]
        self.assertEqual(paths[0], "src/config.py")
        self.assertIsInstance(doc["files"][0], str)
        self.assertNotIn("src/other.py", paths)
        if "src/agent.py" in paths:
            self.assertLess(paths.index("src/config.py"), paths.index("src/agent.py"))
            self.assertTrue(all(isinstance(f, dict) for f in doc["files"] if f == "src/agent.py" or
                                (isinstance(f, dict) and f["path"] == "src/agent.py")))

    def test_large_file_slices_innermost_method(self):
        doc = self.checkpoint("fix", "queued", "midflight", "configure", "--path", "src/session.py")
        slices = [f for f in doc["files"] if isinstance(f, dict) and f["path"] == "src/session.py"]
        self.assertNotIn("src/session.py", doc["files"])
        self.assertTrue(slices)
        hit = next(s for s in slices if "Conversation.configure_midflight" in s.get("symbols", ()))
        self.assertGreater(hit["offset"], 150)
        self.assertLessEqual(hit["limit"], 90)

    def test_repo_map_and_opt_out(self):
        doc = self.checkpoint("fix", "queued", "midflight", "configure", "--path", "src/session.py")
        rmap = doc["repo_map"]
        self.assertEqual(rmap["tree_paths"], ["src"])
        line = next(x for x in rmap["symbols"] if x.startswith("src/session.py: "))
        self.assertRegex(line, r"Conversation\.configure_midflight\(\d+-\d+\)")
        self.assertIn("Conversation.flush(", line)  # sibling of the matched member
        self.assertFalse(any(x.startswith("src/config.py") for x in rmap["symbols"]))  # whole reads need no map
        bare = self.checkpoint("fix", "queued", "midflight", "configure", "--path", "src/session.py",
                               "--no-repo-map", "--max-single-file-bytes", "100000")
        self.assertNotIn("repo_map", bare)
        self.assertIn("src/session.py", bare["files"])
        self.assertEqual(bare["options"]["maxSingleFileBytes"], 100000)

    def test_read_budget_overflow_goes_to_map(self):
        doc = self.checkpoint("fix", "queued", "midflight", "configure", "default", "thinking", "presets",
                              "--path", "src/session.py", "--max-read-bytes", "50")
        paths = [f if isinstance(f, str) else f["path"] for f in doc["files"]]
        self.assertNotIn("src/config.py", paths)  # over budget: not emitted for retcon to drop silently
        self.assertTrue(any(x.startswith("src/config.py: ") for x in doc["repo_map"]["symbols"]))
        self.assertEqual(doc["options"]["maxReadBytes"], 50)


if __name__ == "__main__":
    unittest.main()
