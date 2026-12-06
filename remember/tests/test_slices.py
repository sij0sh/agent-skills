"""remember slices: historic cut points, Git anchors, fork dedupe, aliases, snapshots, token cap."""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from schema_check import SCHEMAS, validate
from support import invoke

ENV_DROP = ("PI_SESSION_FILE", "PI_SESSION_ID", "CODEX_THREAD_ID", "CLAUDE_SESSION_ID", "CLAUDE_CODE_SESSION_ID",
            "DSH_SESSION_ID", "ANTIGRAVITY_CONVERSATION_ID")
SCHEMA = json.loads((SCHEMAS / "historic-slice-set.v1.json").read_text(encoding="utf-8"))


class Clock:
    def __init__(self, day="2026-11-20"):
        self.day, self.n = day, 0

    def __call__(self):
        self.n += 1
        return f"{self.day}T10:{self.n // 60:02d}:{self.n % 60:02d}Z"


def user(mid, parent, text, at):
    return {"type": "message", "id": mid, "parentId": parent, "timestamp": at(),
            "message": {"role": "user", "content": [{"type": "text", "text": text}]}}


def stop(mid, parent, text, at):
    return {"type": "message", "id": mid, "parentId": parent, "timestamp": at(),
            "message": {"role": "assistant", "content": [{"type": "text", "text": text}], "stopReason": "stop"}}


def tool(mid, parent, name, arguments, text, at):
    return [{"type": "message", "id": mid, "parentId": parent, "timestamp": at(),
             "message": {"role": "assistant", "stopReason": "toolUse", "content": [
                 {"type": "toolCall", "id": mid + "c", "name": name, "arguments": arguments}]}},
            {"type": "message", "id": mid + "r", "parentId": mid, "timestamp": at(),
             "message": {"role": "toolResult", "toolCallId": mid + "c", "toolName": name, "isError": False,
                         "content": [{"type": "text", "text": text}]}}]


CLOSING = ("Fixed the widget deadlock: run() no longer waits on the init lock before the first prompt, "
           "so the startup path cannot block. Committed as the widget deadlock fix.")


class SlicesTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        home = Path(tmp.name)
        self.repo, self.cache, self.archive = home / "repo", home / "cache", home / "recordings"
        empty = home / "empty"
        for d in (self.repo, self.archive, empty):
            d.mkdir()
        self.settings = home / "settings.json"
        self.settings.write_text(json.dumps({"recordings": {
            "pi": [str(self.archive)], "codex": [str(empty)], "claude-code": [str(empty)],
            "dsh": [str(empty)], "antigravity": [str(empty)]}}))
        self.git("init", "-q")
        self.git("config", "user.email", "t@example.com")
        self.git("config", "user.name", "Test")
        (self.repo / "app.py").write_text("def run():\n    return 1\n")
        self.git("add", "app.py")
        self.git("commit", "-q", "-m", "init", "--date", "2026-11-19T10:00:00Z", env_date="2026-11-19T10:00:00Z")

    def git(self, *args, env_date=None):
        import os
        env = dict(os.environ)
        if env_date:
            env["GIT_COMMITTER_DATE"] = env_date
        return subprocess.run(["git", *args], cwd=self.repo, check=True, capture_output=True, text=True,
                              env=env).stdout.strip()

    def commit_fix(self):
        (self.repo / "app.py").write_text("def run():\n    return 2\n")
        self.git("commit", "-qam", "fix widget deadlock", "--date", "2026-11-20T10:00:30Z",
                 env_date="2026-11-20T10:00:30Z")
        return self.git("rev-parse", "HEAD")

    def session(self, name, entries, parent=None):
        header = {"type": "session", "version": 3, "id": name, "timestamp": "2026-11-20T10:00:00Z",
                  "cwd": str(self.repo)}
        if parent:
            header["parentSession"] = str(parent)
        path = self.archive / f"{name}.jsonl"
        path.write_text("\n".join(json.dumps(e) for e in [header, *entries]) + "\n")
        return path

    def fix_session(self, sha, at):
        branch = self.git("rev-parse", "--abbrev-ref", "HEAD")
        return [user("u1", None, "Fix the widget deadlock in app.py", at),
                *tool("e1", "u1", "edit", {"path": "app.py", "oldText": "return 1", "newText": "return 2"},
                      "Successfully replaced text in app.py.", at),
                *tool("b1", "e1r", "bash", {"command": "git commit -am 'fix widget deadlock'"},
                      f"[{branch} {sha[:7]}] fix widget deadlock\n 1 file changed, 1 insertion(+)", at),
                stop("a2", "b1r", CLOSING, at),
                user("u2", "a2", "Update the README wording", at), stop("a3", "u2", "README updated.", at),
                user("u3", "a3", "Tidy the changelog entries", at), stop("a4", "u3", "Changelog tidied.", at)]

    def slices(self, *args):
        env = {"TRACE_SESSIONS_SETTINGS": str(self.settings), **{name: None for name in ENV_DROP}}
        out = invoke(["slices", *args, "--repo", self.repo, "--cache", self.cache], env=env)
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        doc = out.json()
        self.assertEqual(validate(doc, SCHEMA), [])
        return doc

    def test_arc_end_clean_stop_with_witnessed_anchor_and_no_drift(self):
        sha = self.commit_fix()
        self.session("s1", self.fix_session(sha, Clock()))
        doc = self.slices("widget", "deadlock", "--path", "app.py")
        self.assertEqual(len(doc["slices"]), 1)
        item = doc["slices"][0]
        self.assertEqual((item["entry_id"], item["cut_kind"]), ("a2", "clean_stop"))
        self.assertIn(item["cut_reason"], ("arc_end", "milestone_end"))
        self.assertEqual((item["as_of"]["sha"], item["as_of"]["basis"]), (sha, "witnessed_commit"))
        self.assertEqual(item["as_of"]["dirty_paths"], [])
        self.assertTrue(item["prefix"]["native_branch_eligible"])
        self.assertIn("app.py", item["files_at_x"])
        self.assertIn("edit:app.py", item["arc"]["matched_signals"])

    def test_fork_copies_yield_one_slice_per_independent_session(self):
        sha = self.commit_fix()
        entries = self.fix_session(sha, Clock())
        parent = self.session("s1", entries)
        at = Clock("2026-11-21")
        self.session("s2", [*entries, user("u9", "a4", "Fix the widget deadlock regression in app.py", at),
                            stop("a9", "u9", "Nothing regressed.", at)], parent=parent)
        doc = self.slices("widget", "deadlock", "--path", "app.py")
        self.assertEqual(len(doc["slices"]), 1)

    def test_rename_alias_finds_old_path_session(self):
        sha = self.commit_fix()
        self.session("s1", self.fix_session(sha, Clock()))
        self.git("mv", "app.py", "core.py")
        self.git("commit", "-qm", "rename app to core")
        doc = self.slices("--path", "core.py")
        self.assertEqual(doc["query"]["historical_aliases"], ["app.py"])
        self.assertEqual([s["entry_id"] for s in doc["slices"]], ["a2"])

    def test_dirty_file_snapshot_and_inferred_anchor(self):
        at = Clock("2026-11-22")
        content = "def run():\n    return 3\n"
        self.session("s3", [user("u1", None, "Rewrite the widget run loop in app.py", at),
                             *tool("w1", "u1", "write", {"path": "app.py", "content": content},
                                   "Successfully wrote 24 bytes to app.py", at),
                             stop("a1", "w1r", "Rewrote run() in app.py; not committed yet.", at)])
        doc = self.slices("widget", "run", "loop", "--path", "app.py", "--export-snapshots")
        item = doc["slices"][0]
        self.assertEqual(item["as_of"]["basis"], "timestamp_inferred")
        self.assertEqual(item["as_of"]["sha"], self.git("rev-parse", "HEAD"))
        self.assertEqual(item["as_of"]["dirty_paths"], ["app.py"])
        self.assertEqual(item["file_snapshots"], {"app.py": content})

    def test_token_cap_prefers_decision_peak_over_bloated_arc_end(self):
        at = Clock()
        noise = "\n".join(f"line {i}: widget filler text" for i in range(400))
        entries = [user("u1", None, "Fix the widget deadlock in app.py", at),
                   stop("a1", "u1", "We'll go with a mutex instead of a queue for the widget deadlock.", at),
                   user("u2", "a1", "Run the widget deadlock checks against app.py", at)]
        parent = "u2"
        for i in range(8):
            entries += tool(f"r{i}", parent, "read", {"path": "app.py"}, noise, at)
            parent = f"r{i}r"
        entries.append(stop("a2", parent, "Checks finished.", at))
        self.session("s4", entries)
        doc = self.slices("widget", "deadlock", "--path", "app.py", "--max-prefix-tokens", "500")
        item = doc["slices"][0]
        self.assertEqual((item["cut_reason"], item["entry_id"]), ("decision_peak", "a1"))
        self.assertLessEqual(item["prefix"]["est_tokens"], 500)

    def test_compaction_closes_arc_and_blocks_native_slice_when_inside(self):
        sha = self.commit_fix()
        at = Clock()
        entries = self.fix_session(sha, at)[:6]  # u1..a2
        entries += [{"type": "compaction", "id": "k1", "parentId": "a2", "timestamp": at(),
                     "summary": "## Goal\nFix the widget deadlock", "firstKeptEntryId": "a2", "tokensBefore": 900},
                    user("u2", "k1", "Continue the widget deadlock fix in app.py", at),
                    *tool("e2", "u2", "edit", {"path": "app.py", "oldText": "return 2", "newText": "return 2  # ok"},
                          "Successfully replaced text in app.py.", at),
                    stop("a3", "e2r", "Added the note.", at)]
        self.session("s5", entries)
        doc = self.slices("widget", "deadlock", "--path", "app.py")
        self.assertEqual(doc["coverage"]["arcs"], 2)
        item = doc["slices"][0]
        self.assertEqual(item["prefix"]["compactions_in_arc"], 0)
        if item["entry_id"] == "a3":
            self.assertEqual(item["prefix"]["compactions_before_arc"], 1)

    def test_requires_a_signal(self):
        env = {"TRACE_SESSIONS_SETTINGS": str(self.settings), **{name: None for name in ENV_DROP}}
        out = invoke(["slices", "--repo", self.repo, "--cache", self.cache], env=env)
        self.assertEqual(out.returncode, 2)
        self.assertIn("needs", out.json()["error"])


if __name__ == "__main__":
    unittest.main()
