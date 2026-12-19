"""Savepoints leave HEAD/index/stash alone; rewind restores files and is itself undoable."""
from __future__ import annotations

import json
import os
import unittest

from support import RepoCase, cli, git


class SavepointTests(RepoCase):
    def savepoints(self) -> list[dict]:
        res = cli(self.repo, "savepoint", "--list")
        self.assertEqual(res.returncode, 0, res.stderr)
        return json.loads(res.stdout)["savepoints"]

    def test_savepoint_touches_nothing_visible(self) -> None:
        self.write("base.txt", "edited\n")
        self.write("new.txt", "new\n")
        git(self.repo, "add", "new.txt")
        before = (git(self.repo, "rev-parse", "HEAD"), git(self.repo, "ls-files", "-s"),
                  git(self.repo, "status", "--porcelain"))
        res = cli(self.repo, "savepoint", "--label", "Before Refactor!")
        self.assertEqual(res.returncode, 0, res.stderr)
        after = (git(self.repo, "rev-parse", "HEAD"), git(self.repo, "ls-files", "-s"),
                 git(self.repo, "status", "--porcelain"))
        self.assertEqual(before, after)
        self.assertEqual(git(self.repo, "stash", "list"), "")
        sp = self.savepoints()[0]
        self.assertEqual(sp["label"], "Before Refactor!")
        self.assertTrue(sp["name"].endswith("before-refactor"))
        self.assertEqual(git(self.repo, "show", f"{sp['sha']}:new.txt"), "new")

    def test_savepoint_sees_same_size_rewrite_with_preserved_mtime(self) -> None:
        git(self.repo, "config", "core.trustctime", "false")
        path = self.repo / "base.txt"
        old_ns = 946684800 * 10**9
        os.utime(path, ns=(old_ns, old_ns))
        git(self.repo, "update-index", "--refresh")
        self.write("base.txt", "good\n")
        os.utime(path, ns=(old_ns, old_ns))
        res = cli(self.repo, "savepoint", "--label", "stat-cache")
        self.assertEqual(res.returncode, 0, res.stderr)
        sp = self.savepoints()[0]
        self.assertEqual(git(self.repo, "show", f"{sp['sha']}:base.txt"), "good")

    def test_same_label_twice_gets_unique_refs(self) -> None:
        for _ in range(2):
            self.assertEqual(cli(self.repo, "savepoint", "--label", "x").returncode, 0)
        names = [s["name"] for s in self.savepoints()]
        self.assertEqual(len(set(names)), 2)

    def test_partial_rewind_keeps_index_and_other_files(self) -> None:
        self.write("base.txt", "good\n")
        self.write("other.txt", "keep me\n")
        cli(self.repo, "savepoint", "--label", "good")
        name = self.savepoints()[0]["name"]
        self.write("base.txt", "broken\n")
        self.write("other.txt", "keep me too\n")
        index_before = git(self.repo, "ls-files", "-s")
        res = cli(self.repo, "rewind", "--to", name, "--paths", "base.txt")
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual(self.read("base.txt"), "good\n")
        self.assertEqual(self.read("other.txt"), "keep me too\n")
        self.assertEqual(git(self.repo, "ls-files", "-s"), index_before)

    def test_full_rewind_removes_added_files_and_can_be_undone(self) -> None:
        cli(self.repo, "savepoint", "--label", "clean")
        target = self.savepoints()[0]["name"]
        self.write("base.txt", "broken\n")
        self.write("junk/deep/file.txt", "junk\n")
        dry = cli(self.repo, "rewind", "--to", target, "--dry-run")
        self.assertIn("would_rewind: 2 path(s)", dry.stdout)
        self.assertTrue((self.repo / "junk/deep/file.txt").exists())

        res = cli(self.repo, "rewind", "--to", target)
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual(self.read("base.txt"), "base\n")
        self.assertFalse((self.repo / "junk").exists())
        self.assertEqual(git(self.repo, "status", "--porcelain"), "")
        safety = [s for s in self.savepoints() if "auto-before-rewind" in s["name"]]
        self.assertEqual(len(safety), 1)

        undo = cli(self.repo, "rewind", "--to", safety[0]["name"])
        self.assertEqual(undo.returncode, 0, undo.stderr)
        self.assertEqual(self.read("base.txt"), "broken\n")
        self.assertEqual(self.read("junk/deep/file.txt"), "junk\n")

    def test_rewind_to_revision_and_unknown_target(self) -> None:
        self.write("base.txt", "edited\n")
        res = cli(self.repo, "rewind", "--to", "HEAD")
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual(self.read("base.txt"), "base\n")
        bad = cli(self.repo, "rewind", "--to", "no-such-savepoint")
        self.assertNotEqual(bad.returncode, 0)
        self.assertIn("unknown savepoint or revision", bad.stderr)

    def test_drop_savepoint(self) -> None:
        cli(self.repo, "savepoint", "--label", "tmp")
        name = self.savepoints()[0]["name"]
        self.assertEqual(cli(self.repo, "savepoint", "--drop", name).returncode, 0)
        self.assertEqual(self.savepoints(), [])

    def test_root_accepted_after_subcommand(self) -> None:
        res = cli(self.repo, "status", "--root", str(self.repo), "--json")
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertFalse(json.loads(res.stdout)["dirty"])


if __name__ == "__main__":
    unittest.main()
