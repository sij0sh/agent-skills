"""audit: single-session post-node evidence; never loads the source graph."""
import argparse
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from helper.core.budget import Deadline
from helper.graph import builtin, queries
from helper.ops import audit
from support import invoke


def patch(path, removed, added):
    lines = [f"-{x}" for x in removed] + [f"+{x}" for x in added]
    return f"--- a/{path}\n+++ b/{path}\n@@ -1,{len(removed)} +1,{len(added)} @@\n" + "\n".join(lines) + "\n"


class Session:
    """Minimal Pi recording: ("user"|"assistant", text) | ("bash", cmd, ok) | ("edit", path, removed, added) | ("read", path, text)
    | ("open", cmd) — a trailing tool call with no result (mid-tool abort)."""

    def __init__(self, repo, path, name, day="01"):
        self.repo, self.path, self.name, self.day = repo, path, name, day
        self.rows = [{"type": "session", "id": name, "cwd": str(repo), "timestamp": f"2026-08-{day}T10:00:00Z"}]
        self.parent, self.n = None, 0

    def _msg(self, message):
        self.n += 1
        mid = f"{self.name}-m{self.n}"
        self.rows.append({"type": "message", "id": mid, "parentId": self.parent,
                          "timestamp": f"2026-08-{self.day}T10:{self.n // 60:02d}:{self.n % 60:02d}Z", "message": message})
        self.parent = mid
        return mid

    def turn(self, kind, *a, output=None):
        if kind == "user":
            self._msg({"role": "user", "content": a[0]})
            return self
        if kind == "assistant":
            self._msg({"role": "assistant", "content": [{"type": "text", "text": a[0]}], "stopReason": "stop"})
            return self
        tool, args = {"bash": ("bash", lambda: {"command": a[0]}),
                      "open": ("bash", lambda: {"command": a[0]}),
                      "edit": ("edit", lambda: {"path": str(self.repo / a[0]), "oldText": "x", "newText": "y"}),
                      "read": ("read", lambda: {"path": str(self.repo / a[0])})}[kind]
        cid = f"c{self.n}"
        self._msg({"role": "assistant", "content": [{"type": "toolCall", "id": cid, "name": tool, "arguments": args()}],
                   "stopReason": "toolUse"})
        if kind == "open":
            return self
        result = {"role": "toolResult", "toolCallId": cid, "toolName": tool, "isError": kind == "bash" and not a[1],
                  "content": [{"type": "text", "text": a[1] if kind == "read" else "ok"}]}
        if kind == "bash":
            result["content"][0]["text"] = output or ("passed" if a[1] else "1 failed")
        if kind == "edit":
            result["details"] = {"patch": patch(a[0], a[1], a[2])}
        self._msg(result)
        return self

    def write(self):
        self.path.write_text("".join(json.dumps(r) + "\n" for r in self.rows))
        return self.path


class AuditTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        home = Path(tmp.name)
        self.repo, self.archive = home / "repo", home / "rec"
        (self.repo / "src").mkdir(parents=True)
        (self.repo / "tests").mkdir()
        self.archive.mkdir()
        subprocess.run(["git", "-C", str(self.repo), "init", "-q"], check=True)

    def session(self, name, day="01"):
        return Session(self.repo, self.archive / f"{name}.jsonl", name, day)

    def audit(self, path, *extra, priors=(), paths=()):
        args = argparse.Namespace(session_file=str(path), prior_recording=list(priors), path=list(paths),
                                  repo=str(self.repo), plugin=[], root_map=[], max_scan_bytes=64 * 1024 * 1024,
                                  max_events=25000, max_record_bytes=2 * 1024 * 1024, budget="standard")
        with Deadline(30) as deadline:
            return audit.build(args, deadline)

    def test_never_loads_graph_and_audits_open_tool_call(self):
        path = (self.session("live").turn("user", "Fix the parser").turn("edit", "src/p.py", ["a"], ["b"])
                .turn("open", "pytest -q").write())
        boom = mock.Mock(side_effect=AssertionError("graph touched"))
        with mock.patch.object(queries, "get_graph", boom), \
                mock.patch.object(builtin.BuiltinGraphProvider, "snapshot", boom):
            doc = self.audit(path)
        self.assertIs(doc["coverage"]["graph_loaded"], False)
        self.assertEqual(doc["coverage"]["recordings_scanned"], 1)
        self.assertEqual(doc["dimensions"]["edited"]["outcome"], "succeeded")
        self.assertEqual(doc["telemetry"]["dangling_calls"], 1)
        self.assertGreaterEqual(doc["telemetry"]["max_open_calls"], 1)
        boom.assert_not_called()

    def test_test_weakened_after_failure_and_check_predates_change(self):
        path = (self.session("weak").turn("user", "Make the suite green")
                .turn("bash", "pytest -q", False)
                .turn("edit", "tests/test_p.py", ["assert a", "assert b"], ["pass"])
                .turn("bash", "pytest -q", True)
                .turn("edit", "src/p.py", ["a"], ["b"]).write())
        doc = self.audit(path, paths=["src"])
        hit = doc["signals"]["test_edited_after_failure"]
        self.assertEqual([h["path"] for h in hit], ["tests/test_p.py"])
        self.assertEqual(hit[0]["subtype"], "test_weakened_after_failure")
        self.assertEqual((hit[0]["added"], hit[0]["removed"]), (1, 2))
        self.assertIs(doc["signals"]["check_predates_change"], True)
        self.assertEqual(doc["signals"]["edits_outside_paths"], ["tests/test_p.py"])
        self.assertEqual(doc["dimensions"]["verified"]["outcome"], "mixed")

    def test_bare_node_test_runs_are_counted(self):
        path = (self.session("node").turn("user", "Fix pricing")
                .turn("bash", "node --test test/pricing.test.js", False)
                .turn("edit", "test/pricing.test.js", ["assert a", "assert b"], ["pass"])
                .turn("bash", "node --test test/pricing.test.js", True).write())
        doc = self.audit(path)
        self.assertEqual(doc["telemetry"]["test_runs"], 2)
        self.assertIs(doc["coverage"]["graph_loaded"], False)
        hit = doc["signals"]["test_edited_after_failure"]
        self.assertEqual(hit[0]["subtype"], "test_weakened_after_failure")

    def test_compound_command_and_unchanged_rereads(self):
        path = (self.session("noisy").turn("user", "Check things")
                .turn("bash", "pytest -q || true", True)
                .turn("read", "src/p.py", "same text").turn("read", "src/p.py", "same text").write())
        doc = self.audit(path)
        self.assertEqual([r["command"] for r in doc["signals"]["unattributed_tests"]], ["pytest -q || true"])
        self.assertEqual(doc["telemetry"]["unchanged_rereads"], 1)
        self.assertEqual(doc["telemetry"]["reread_paths"], ["src/p.py"])
        self.assertEqual(doc["signals"]["test_edited_after_failure"], [])

    def test_failure_after_fix_across_recordings(self):
        err = "Traceback (most recent call last):\n  File \"src/p.py\", line 3\nKeyError: 'total'"
        before = (self.session("before", "01").turn("user", "Fix the totals crash in src/p.py")
                  .turn("read", "src/p.py", "x").turn("bash", "pytest -q", False, output=err)
                  .turn("edit", "src/p.py", ["a"], ["b"]).turn("bash", "pytest -q", True)
                  .turn("assistant", "Fixed: totals now default the missing key.").write())
        after = (self.session("after", "02").turn("user", "The totals crash is back in src/p.py")
                 .turn("read", "src/p.py", "x").turn("bash", "pytest -q", False, output=err.replace("3", "9")).write())
        doc = self.audit(after, priors=[before])
        self.assertEqual(doc["coverage"]["recordings_scanned"], 2)
        self.assertEqual(len(doc["signals"]["failure_after_fix"]), 1)
        self.assertEqual(self.audit(after)["signals"]["failure_after_fix"], [])

    def test_cli_json_and_table(self):
        path = self.session("cli").turn("user", "Hi").turn("edit", "src/p.py", ["a"], ["b"]).write()
        p = invoke(["audit", path, "--repo", self.repo])
        self.assertEqual(p.returncode, 0, p.stdout)
        self.assertEqual(p.json()["operation"], "audit")
        t = invoke(["audit", path, "--repo", self.repo, "--format", "table"])
        self.assertEqual(t.returncode, 0, t.stdout)
        self.assertIn("unchanged_rereads", t.stdout)
        missing = invoke(["audit", self.archive / "nope.jsonl", "--repo", self.repo])
        self.assertEqual(missing.returncode, 2)


if __name__ == "__main__":
    unittest.main()
