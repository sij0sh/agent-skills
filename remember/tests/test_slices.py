"""remember slices: compaction-bounded slices ranked by hybrid passage index; anchors, aliases, snapshots, cache."""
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
SCHEMA = json.loads((SCHEMAS / "historic-slice-set.json").read_text(encoding="utf-8"))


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

    def compacted(self, sha, at):
        """Fix session cut by a compaction after a2; the summary alone names the mutex decision."""
        return [*self.fix_session(sha, at)[:6],
                {"type": "compaction", "id": "k1", "parentId": "a2", "timestamp": at(),
                 "summary": "## Decisions\nUse a mutex instead of a queue for the widget deadlock in app.py",
                 "firstKeptEntryId": "a2", "tokensBefore": 900},
                user("u2", "k1", "Continue", at), stop("a3", "u2", "Continued.", at)]

    def slices(self, *args):
        env = {"TRACE_SESSIONS_SETTINGS": str(self.settings), **{name: None for name in ENV_DROP}}
        out = invoke(["slices", *args, "--no-dense", "--repo", self.repo, "--cache", self.cache], env=env)
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        doc = out.json()
        self.assertEqual(validate(doc, SCHEMA), [])
        return doc

    def test_whole_session_is_one_slice_with_witnessed_anchor(self):
        sha = self.commit_fix()
        self.session("s1", self.fix_session(sha, Clock()))
        doc = self.slices("widget", "deadlock", "--path", "app.py")
        self.assertEqual(len(doc["slices"]), 1)
        item = doc["slices"][0]
        self.assertEqual((item["start_entry_id"], item["end_entry_id"]), ("u1", "a4"))
        self.assertEqual((item["start_kind"], item["end_kind"], item["index"]), ("root", "clean_stop", 0))
        self.assertEqual((item["as_of"]["sha"], item["as_of"]["basis"]), (sha, "witnessed_commit"))
        self.assertEqual(item["as_of"]["dirty_paths"], [])
        self.assertTrue(item["native_branch_eligible"])
        self.assertIn("app.py", item["files_at_x"])
        self.assertIn("edit:app.py", item["relevance"]["evidence"])
        self.assertEqual(set(item["relevance"]["channels"]), {"structural", "lexical"})
        self.assertTrue(item["first_request"].startswith("Fix the widget deadlock"))

    def test_fork_copy_yields_one_slice(self):
        sha = self.commit_fix()
        entries = self.fix_session(sha, Clock())
        parent = self.session("s1", entries)
        at = Clock("2026-11-21")
        self.session("s2", [*entries, user("u9", "a4", "Fix the widget deadlock regression in app.py", at),
                            stop("a9", "u9", "Nothing regressed.", at)], parent=parent)
        doc = self.slices("widget", "deadlock", "--path", "app.py")
        self.assertEqual([(s["start_entry_id"], s["end_entry_id"]) for s in doc["slices"]], [("u1", "a9")])

    def test_rename_alias_finds_old_path_session(self):
        sha = self.commit_fix()
        self.session("s1", self.fix_session(sha, Clock()))
        self.git("mv", "app.py", "core.py")
        self.git("commit", "-qm", "rename app to core")
        doc = self.slices("--path", "core.py")
        self.assertEqual(doc["query"]["historical_aliases"], ["app.py"])
        self.assertEqual([s["end_entry_id"] for s in doc["slices"]], ["a4"])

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

    def test_compaction_splits_the_session(self):
        sha = self.commit_fix()
        self.session("s5", self.compacted(sha, Clock()))
        doc = self.slices("widget", "deadlock", "--path", "app.py")
        spans = sorted((s["start_entry_id"], s["end_entry_id"], s["start_kind"], s["end_kind"]) for s in doc["slices"])
        self.assertEqual(spans, [("k1", "a3", "compaction", "clean_stop"), ("u1", "a2", "root", "compaction")])
        pre = next(s for s in doc["slices"] if s["start_kind"] == "root")
        self.assertEqual(pre["relevance"]["rank"], 1)  # the edit and commit live before the compaction

    def test_summary_alone_surfaces_the_post_compaction_slice(self):
        sha = self.commit_fix()
        self.session("s5", self.compacted(sha, Clock()))
        doc = self.slices("mutex", "queue")
        self.assertEqual([(s["start_kind"], s["end_entry_id"]) for s in doc["slices"]], [("compaction", "a3")])
        self.assertEqual(doc["slices"][0]["relevance"]["channels"].keys(), {"lexical"})
        self.assertIn("kind:summary", doc["slices"][0]["relevance"]["evidence"])

    def test_structural_edit_outranks_a_prose_mention(self):
        sha = self.commit_fix()
        self.session("s1", self.fix_session(sha, Clock()))
        at = Clock("2026-11-23")
        self.session("s6", [user("u1", None, "Someday revisit the widget deadlock notes about app.py", at),
                             stop("a1", "u1", "Noted the widget deadlock for later.", at)])
        doc = self.slices("widget", "deadlock", "--path", "app.py")
        by_rank = sorted(doc["slices"], key=lambda s: s["relevance"]["rank"])
        self.assertEqual([Path(s["recording_file"]).name for s in by_rank], ["s1.jsonl", "s6.jsonl"])

    def test_no_match_is_none_found(self):
        sha = self.commit_fix()
        self.session("s1", self.fix_session(sha, Clock()))
        doc = self.slices("zebra", "giraffe")
        self.assertEqual(doc["slices"], [])
        self.assertTrue(doc["coverage"]["none_found"])

    def test_card_collapses_reads_and_sidecar_index_is_reused(self):
        sha = self.commit_fix()
        at = Clock()
        noise = "\n".join(f"line {i}: widget filler text" for i in range(400))
        entries = self.compacted(sha, at)
        entries = [*entries[:5], *tool("r1", "b1r", "read", {"path": "app.py"}, noise, at),
                   stop("a2", "r1r", CLOSING, at), *entries[6:]]
        self.session("s7", entries)
        first = self.slices("widget", "deadlock", "--path", "app.py", "--cards", "--include-passages")
        pre = next(s for s in first["slices"] if s["start_kind"] == "root")
        self.assertIn("[read app.py: 399 lines]", pre["card"]["skeleton"])
        self.assertNotIn("filler", pre["card"]["skeleton"])
        self.assertTrue(pre["passages"])
        self.assertEqual(first["coverage"]["index"]["recordings_indexed"], 1)
        self.assertEqual(first["coverage"]["index"]["recordings_reused"], 0)
        self.assertTrue(list(self.cache.rglob("slice-index/index.sqlite")))
        second = self.slices("widget", "deadlock", "--path", "app.py")
        self.assertEqual(second["coverage"]["index"]["recordings_indexed"], 0)
        self.assertEqual(second["coverage"]["index"]["recordings_reused"], 1)

    def test_read_content_alone_surfaces_reading_session(self):
        at = Clock("2026-11-24")
        self.session("s8", [
            user("u1", None, "Read notes/lore.md", at),
            *tool("r1", "u1", "read", {"path": "notes/lore.md"},
                  "Asmodean was killed in a dark pantry by Graendal after opening the door.", at),
            stop("a1", "r1r", "Done reading.", at),
        ])
        doc = self.slices("Asmodean", "pantry", "--include-passages")
        self.assertEqual(len(doc["slices"]), 1)
        self.assertIn("kind:read_content", doc["slices"][0]["relevance"]["evidence"])
        self.assertTrue(any(p["source_kind"] == "read_content" and "Asmodean" in p["text"]
                            for p in doc["slices"][0]["passages"]))

    def test_token_cap_only_clears_native_eligibility(self):
        sha = self.commit_fix()
        self.session("s1", self.fix_session(sha, Clock()))
        item = self.slices("widget", "deadlock", "--path", "app.py", "--max-prefix-tokens", "10")["slices"][0]
        self.assertFalse(item["native_branch_eligible"])
        self.assertGreater(item["est_tokens"], 10)

    def test_requires_a_signal(self):
        env = {"TRACE_SESSIONS_SETTINGS": str(self.settings), **{name: None for name in ENV_DROP}}
        out = invoke(["slices", "--repo", self.repo, "--cache", self.cache], env=env)
        self.assertEqual(out.returncode, 2)
        self.assertIn("needs", out.json()["error"])


if __name__ == "__main__":
    unittest.main()
