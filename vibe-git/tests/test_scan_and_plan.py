"""Scan packet facts, watch-out flags, and upfront CommitPlan validation."""
from __future__ import annotations

import json
import unittest

from support import SKILL_DIR, RepoCase, cli, commit_spec, git

from git_ops import StatusEntry, normalize_repo_path
from validate_plan import COMMIT_KEYS, validate_commit_plan


class ScanTests(RepoCase):
    def test_clean_tree(self) -> None:
        res = cli(self.repo, "scan")
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertIn("working tree clean", res.stdout)

    def test_staged_rename_reports_old_path_and_commits(self) -> None:
        git(self.repo, "mv", "base.txt", "renamed.txt")
        packet = self.scan()
        self.assertEqual([(c["path"], c.get("oldPath")) for c in packet["changes"]], [("renamed.txt", "base.txt")])
        res = self.commit({"snapshotId": packet["snapshotId"], "commits": [commit_spec("mv", ["renamed.txt"])]})
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual(git(self.repo, "status", "--porcelain"), "")
        self.assertEqual(sorted(git(self.repo, "ls-files").splitlines()), ["renamed.txt"])

    def test_numstat_counts_tracked_and_untracked(self) -> None:
        self.write("base.txt", "base\nmore\n")
        self.write("new.py", "a = 1\nb = 2\n")
        by_path = {c["path"]: c for c in self.scan()["changes"]}
        self.assertEqual((by_path["base.txt"]["insertions"], by_path["base.txt"]["deletions"]), (1, 0))
        self.assertEqual(by_path["new.py"]["insertions"], 2)
        self.assertEqual(by_path["new.py"]["status"], "untracked")

    def test_baseline_marks_preexisting_and_later_edits(self) -> None:
        self.write("wip.txt", "human notes\n")
        self.write("touched.txt", "human\n")
        self.assertEqual(cli(self.repo, "baseline").returncode, 0)
        self.write("touched.txt", "human\nagent\n")
        self.write("agent.txt", "agent\n")
        by_path = {c["path"]: c for c in self.scan()["changes"]}
        self.assertTrue(by_path["wip.txt"]["preexisting"])
        self.assertFalse(by_path["wip.txt"]["editedSinceBaseline"])
        self.assertTrue(by_path["touched.txt"]["editedSinceBaseline"])
        self.assertFalse(by_path["agent.txt"]["preexisting"])

    def test_flags_secret_dependency_and_test_weakened(self) -> None:
        self.write("package.json", '{"dependencies": {"a": "1"}}\n')
        self.write("tests/test_x.py", "".join(f"assert {i}\n" for i in range(10)))
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-q", "-m", "deps")
        self.write("package.json", '{"dependencies": {"a": "1", "left-pad": "2"}}\n')
        self.write("tests/test_x.py", "assert 1\n")
        self.write("app.py", "x = 1\n")
        self.write(".env", "TOKEN=abc\n")
        self.write(".env.example", "TOKEN=\n")
        packet = self.scan()
        self.assertTrue({"SECRET_RISK", "NEW_DEPENDENCY", "TEST_WEAKENED"} <= self.flags(packet))
        self.assertEqual(packet["newDependencies"], ["left-pad"])
        self.assertEqual(packet["reversibility"], "hard")
        secret = next(f for f in packet["flags"] if f["flag"] == "SECRET_RISK")
        self.assertEqual(secret["paths"], [".env"])

    def test_packet_matches_schema_keys(self) -> None:
        git(self.repo, "mv", "base.txt", "moved.txt")
        cli(self.repo, "baseline")
        self.write("x.py", "x = 1\n")
        packet = self.scan()
        schema = json.loads((SKILL_DIR / "schemas" / "scan-packet.v1.schema.json").read_text(encoding="utf-8"))
        self.assertEqual(set(packet), set(schema["properties"]))
        self.assertTrue(set(schema["required"]) <= set(packet))
        change_schema = schema["properties"]["changes"]["items"]
        for change in packet["changes"]:
            self.assertTrue(set(change) <= set(change_schema["properties"]), change)
            self.assertTrue(set(change_schema["required"]) <= set(change))
        plan_schema = json.loads((SKILL_DIR / "schemas" / "commit-plan.v1.schema.json").read_text(encoding="utf-8"))
        self.assertEqual(set(plan_schema["properties"]["commits"]["items"]["properties"]), COMMIT_KEYS)

    def test_body_secret_and_unverified_large(self) -> None:
        self.write("src/big.py", "".join(f"v{i} = {i}\n" for i in range(40)))
        self.write("src/cfg.py", "KEY = 'AKIA" + "A" * 16 + "'\n")
        flags = self.flags(self.scan())
        self.assertIn("SECRET_RISK", flags)
        self.assertIn("UNVERIFIED_LARGE", flags)


class UnbornTests(RepoCase):
    unborn = True

    def test_unborn_repo_scan_and_first_commit(self) -> None:
        self.write("a.txt", "one\ntwo\n")
        packet = self.scan()
        self.assertIsNone(packet["head"])
        self.assertTrue(packet["snapshotId"].startswith("unborn:"))
        self.assertEqual(packet["changes"][0]["insertions"], 2)
        res = self.commit({"snapshotId": packet["snapshotId"], "commits": [commit_spec("init", ["a.txt"])]})
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual(self.log(), ["Commit init"])
        self.assertEqual(git(self.repo, "status", "--porcelain"), "")


class PlanValidationTests(RepoCase):
    def test_stale_snapshot_rejected_without_mutation(self) -> None:
        self.write("a.txt", "v1\n")
        packet = self.scan()
        self.write("a.txt", "v2\n")
        res = self.commit({"snapshotId": packet["snapshotId"], "commits": [commit_spec("c1", ["a.txt"])]})
        self.assertNotEqual(res.returncode, 0)
        self.assertIn("stale or invalid snapshotId", res.stderr)
        self.assertEqual(self.log(), ["base"])
        self.assertEqual(git(self.repo, "for-each-ref", "refs/vibe-git"), "")

    def test_staging_after_scan_invalidates_snapshot(self) -> None:
        self.write("a.txt", "v1\n")
        packet = self.scan()
        git(self.repo, "add", "a.txt")
        res = self.commit({"snapshotId": packet["snapshotId"], "commits": [commit_spec("c1", ["a.txt"])]})
        self.assertIn("stale or invalid snapshotId", res.stderr)

    def test_coverage_duplicates_and_unknown_paths(self) -> None:
        self.write("a.txt", "a\n")
        self.write("b.txt", "b\n")
        snap = self.scan()["snapshotId"]
        res = self.commit({"snapshotId": snap, "commits": [commit_spec("c1", ["a.txt", "zzz.txt"])],
                           "deferred": [{"path": "a.txt", "reason": "dup"}]})
        errors = json.loads(res.stderr)["errors"]
        self.assertTrue(any("zzz.txt" in e for e in errors))
        self.assertTrue(any("assigned twice" in e for e in errors))
        self.assertTrue(any("missing from plan" in e and "b.txt" in e for e in errors))

    def test_mixed_staged_requires_ack_and_deferred_wip_survives(self) -> None:
        self.write("wip.txt", "human notes\n")
        self.write("mixed.txt", "staged\n")
        git(self.repo, "add", "mixed.txt")
        self.write("mixed.txt", "staged\nunstaged\n")
        packet = self.scan()
        self.assertIn("MIXED_STAGED", self.flags(packet))
        plan = {"snapshotId": packet["snapshotId"], "commits": [commit_spec("c1", ["mixed.txt"])],
                "deferred": [{"path": "wip.txt", "reason": "preexisting user notes"}]}
        denied = self.commit(plan)
        self.assertIn("ackMixedStaged=true", denied.stderr)
        plan["commits"][0]["ackMixedStaged"] = True
        ok = self.commit(plan)
        self.assertEqual(ok.returncode, 0, ok.stderr)
        self.assertEqual(git(self.repo, "show", "HEAD:mixed.txt"), "staged\nunstaged")
        self.assertEqual(git(self.repo, "status", "--porcelain=v1", "--untracked-files=all"), "?? wip.txt")

    def test_secret_requires_ack(self) -> None:
        self.write(".env", "TOKEN=abc\n")
        snap = self.scan()["snapshotId"]
        res = self.commit({"snapshotId": snap, "commits": [commit_spec("c1", [".env"])]})
        self.assertIn("ackSecretRisk=true", res.stderr)
        self.assertEqual(self.log(), ["base"])

    def test_dry_run_returns_topological_order(self) -> None:
        self.write("a.txt", "a\n")
        self.write("b.txt", "b\n")
        snap = self.scan()["snapshotId"]
        plan = {"snapshotId": snap, "commits": [commit_spec("second", ["b.txt"], ["first"]),
                                                 commit_spec("first", ["a.txt"])]}
        res = cli(self.repo, "commit", "--plan", "-", "--dry-run", stdin=json.dumps(plan))
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual(json.loads(res.stdout)["order"], ["first", "second"])
        self.assertEqual(self.log(), ["base"])


class PureValidationTests(unittest.TestCase):
    entries = [StatusEntry("a.txt", None, "?", "?", "untracked", False),
               StatusEntry("b.txt", None, "?", "?", "untracked", False)]

    def validate(self, commits: list[dict]) -> list[str]:
        errors, _ = validate_commit_plan({"snapshotId": "snap-000000", "commits": commits},
                                         expected_snapshot="snap-000000", status_entries=self.entries)
        return errors

    def test_cycle_and_unknown_dependency(self) -> None:
        errors = self.validate([commit_spec("a", ["a.txt"], ["b"]), commit_spec("b", ["b.txt"], ["a", "ghost"])])
        self.assertTrue(any("cycle" in e for e in errors))
        self.assertTrue(any("unknown commit: ghost" in e for e in errors))

    def test_field_rules(self) -> None:
        bad = commit_spec("Bad ID", ["a.txt"], kind="oops", subject="x\ny", extra=1)
        errors = self.validate([bad, commit_spec("b", ["b.txt"])])
        for needle in ("id must match", "kind must be", "subject must be", "unknown field: extra"):
            self.assertTrue(any(needle in e for e in errors), needle)

    def test_path_normalization(self) -> None:
        self.assertEqual(normalize_repo_path("./src\\a.py"), "src/a.py")
        for bad in ("../x", "/etc/passwd", "C:/x", ".git/config", "a//b", ""):
            with self.assertRaises(ValueError, msg=bad):
                normalize_repo_path(bad)


if __name__ == "__main__":
    unittest.main()
