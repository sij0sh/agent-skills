"""Atomic multi-commit execution, hook respect, and rollback."""
from __future__ import annotations

import json
import stat
import unittest

from support import RepoCase, commit_spec, git

HOOK_REJECT_BAD = """#!/bin/sh
if git diff --cached --name-only | grep -qx 'bad.txt'; then
  echo 'hook: bad.txt is not allowed' >&2
  exit 1
fi
exit 0
"""


class AtomicCommitTests(RepoCase):
    def install_hook(self, body: str, name: str = "pre-commit") -> None:
        hook = self.repo / ".git" / "hooks" / name
        hook.parent.mkdir(parents=True, exist_ok=True)
        hook.write_text(body, encoding="utf-8")
        hook.chmod(hook.stat().st_mode | stat.S_IXUSR)

    def test_dag_order_messages_and_cleanup(self) -> None:
        self.write("lib.py", "x = 1\n")
        self.write("app.py", "import lib\n")
        packet = self.scan()
        plan = {"snapshotId": packet["snapshotId"],
                "commits": [commit_spec("app", ["app.py"], ["lib"]), commit_spec("lib", ["lib.py"], kind="refactor")]}
        res = self.commit(plan)
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual(self.log(), ["Commit app", "Commit lib", "base"])
        self.assertIn("Vibe-Kind: refactor", git(self.repo, "log", "-1", "--format=%B", "HEAD~1"))
        self.assertIn("safety_savepoint:", res.stdout)
        self.assertEqual(git(self.repo, "status", "--porcelain"), "")

    def test_hook_failure_on_second_commit_rolls_back_first(self) -> None:
        self.write("ok.txt", "ok\n")
        self.write("bad.txt", "bad\n")
        self.write("staged.txt", "user staged\n")
        git(self.repo, "add", "staged.txt")
        index_before = git(self.repo, "ls-files", "-s")
        self.install_hook(HOOK_REJECT_BAD)
        packet = self.scan()
        plan = {"snapshotId": packet["snapshotId"],
                "commits": [commit_spec("first", ["ok.txt"]), commit_spec("second", ["bad.txt"], ["first"])],
                "deferred": [{"path": "staged.txt", "reason": "user staged work"}]}
        res = self.commit(plan)
        self.assertNotEqual(res.returncode, 0)
        err = json.loads(res.stderr)
        self.assertTrue(err["rolledBack"])
        self.assertEqual(err["failedAt"], "second")
        self.assertEqual(err["undoneCommits"], 1)
        self.assertIn("bad.txt is not allowed", err["error"])
        self.assertEqual(self.log(), ["base"])
        self.assertEqual(git(self.repo, "ls-files", "-s"), index_before)
        self.assertEqual(self.read("ok.txt"), "ok\n")
        self.assertEqual(self.read("bad.txt"), "bad\n")

    def test_commit_msg_hook_runs(self) -> None:
        self.install_hook("#!/bin/sh\necho 'Hooked: yes' >> \"$1\"\n", "commit-msg")
        self.write("a.txt", "a\n")
        packet = self.scan()
        res = self.commit({"snapshotId": packet["snapshotId"], "commits": [commit_spec("c1", ["a.txt"])]})
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertIn("Hooked: yes", git(self.repo, "log", "-1", "--format=%B"))

    def test_unrelated_staged_entries_preserved(self) -> None:
        self.write("mine.txt", "agent\n")
        self.write("theirs.txt", "user staged\n")
        git(self.repo, "add", "theirs.txt")
        packet = self.scan()
        res = self.commit({"snapshotId": packet["snapshotId"], "commits": [commit_spec("c1", ["mine.txt"])],
                           "deferred": [{"path": "theirs.txt", "reason": "user staged work"}]})
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual(git(self.repo, "show", "--name-only", "--format=", "HEAD"), "mine.txt")
        self.assertEqual(git(self.repo, "status", "--porcelain"), "A  theirs.txt")

    def test_deletion_commit(self) -> None:
        (self.repo / "base.txt").unlink()
        packet = self.scan()
        res = self.commit({"snapshotId": packet["snapshotId"], "commits": [commit_spec("rm", ["base.txt"])]})
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual(git(self.repo, "ls-files"), "")
        self.assertEqual(git(self.repo, "status", "--porcelain"), "")

    def test_unsafe_operation_blocks_commit(self) -> None:
        self.write("a.txt", "a\n")
        packet = self.scan()
        (self.repo / ".git" / "MERGE_HEAD").write_text(git(self.repo, "rev-parse", "HEAD") + "\n", encoding="utf-8")
        res = self.commit({"snapshotId": packet["snapshotId"], "commits": [commit_spec("c1", ["a.txt"])]})
        self.assertNotEqual(res.returncode, 0)
        self.assertIn("merge-head", res.stderr)
        self.assertEqual(self.log(), ["base"])


if __name__ == "__main__":
    unittest.main()
