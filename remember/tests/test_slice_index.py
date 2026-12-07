"""slice_passages and incremental sidecar slice_index tests."""
import json
import os
import struct
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from helper.core.budget import Deadline
from helper.facts import slice_index, slice_passages
from helper.graph.resolve import resolve_provider
from helper.query.providers import Providers
from support import invoke

ENV_DROP = ("PI_SESSION_FILE", "PI_SESSION_ID", "CODEX_THREAD_ID", "CLAUDE_SESSION_ID", "CLAUDE_CODE_SESSION_ID",
            "DSH_SESSION_ID", "ANTIGRAVITY_CONVERSATION_ID")


def _write_pi(path, repo, mid_prefix, user_text, read_path, read_text, reply_text):
    entries = [
        {"type": "session", "version": 3, "id": mid_prefix, "timestamp": "2026-11-20T10:00:00Z", "cwd": str(repo)},
        {"type": "message", "id": f"{mid_prefix}u", "parentId": None, "timestamp": "2026-11-20T10:00:01Z",
         "message": {"role": "user", "content": [{"type": "text", "text": user_text}]}},
        {"type": "message", "id": f"{mid_prefix}c", "parentId": f"{mid_prefix}u", "timestamp": "2026-11-20T10:00:02Z",
         "message": {"role": "assistant", "stopReason": "toolUse",
                     "content": [{"type": "toolCall", "id": "tc1", "name": "read", "arguments": {"path": read_path}}]}},
        {"type": "message", "id": f"{mid_prefix}r", "parentId": f"{mid_prefix}c", "timestamp": "2026-11-20T10:00:03Z",
         "message": {"role": "toolResult", "toolCallId": "tc1", "toolName": "read", "isError": False,
                     "content": [{"type": "text", "text": read_text}]}},
        {"type": "message", "id": f"{mid_prefix}a", "parentId": f"{mid_prefix}r", "timestamp": "2026-11-20T10:00:04Z",
         "message": {"role": "assistant", "stopReason": "stop", "content": [{"type": "text", "text": reply_text}]}},
    ]
    path.write_text("\n".join(json.dumps(e) for e in entries) + "\n", encoding="utf-8")


class SlicePassagesTests(unittest.TestCase):
    def test_strips_frontmatter_and_truncation_notices_and_packs_paragraphs(self):
        p1 = "Paragraph one " + ("alpha " * 120)
        p2 = "Paragraph two " + ("beta " * 120)
        p3 = "Paragraph three " + ("gamma " * 120)
        raw = f"---\ntitle: Chapter 1\n---\n{p1}\n\n{p2}\n\n{p3}\n\n[Showing lines 1-40 of 200. Use offset=41]"
        events = [
            {"event_id": "e1", "order": 1, "kind": "user_message", "text": "Read chapter 1"},
            {"event_id": "e2", "order": 2, "kind": "tool_result", "text_state": "full", "text": raw},
            {"event_id": "e3", "order": 3, "kind": "assistant_message", "text": "Read complete."},
        ]
        ops = [{"operation_id": "op1", "order": 2, "action": "file_read", "outcome": "succeeded",
                "path": "chapters/01.md", "result_event_id": "e2"}]
        out = slice_passages.build({"slice_id": "slice:0"}, events, ops, [], lambda s: ("", []), [], lambda op: op.get("path"))
        reads = [p for p in out if p["source_kind"] == "read_content"]
        self.assertGreaterEqual(len(reads), 2)
        self.assertFalse(any("title: Chapter 1" in p["text"] for p in reads))
        self.assertFalse(any("Showing lines" in p["text"] for p in reads))
        self.assertTrue(all(p["char_len"] <= slice_passages.PASSAGE_CHARS for p in reads))


class SliceIndexTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        home = Path(tmp.name)
        self.repo, self.cache, self.archive = home / "repo", home / "cache", home / "recordings"
        empty = home / "empty"
        for d in (self.repo, self.archive, empty):
            d.mkdir()
        (self.repo / "a.py").write_text("x = 1\n")
        self.settings = home / "settings.json"
        self.settings.write_text(json.dumps({"recordings": {
            "pi": [str(self.archive)], "codex": [str(empty)], "claude-code": [str(empty)],
            "dsh": [str(empty)], "antigravity": [str(empty)]}}))

    def _sync(self, reindex=False):
        args = SimpleNamespace(
            recordings=[str(self.archive)], project_root=[], root_map=[], exclude_session=[], include_current=False,
            max_candidates=50000, max_scan_bytes=64 * 1024 * 1024, max_events=25000,
            max_record_bytes=2 * 1024 * 1024, repo=str(self.repo), cache=str(self.cache),
        )
        store = resolve_provider(str(self.repo), str(self.cache), None)
        with Deadline(30) as dl:
            providers = Providers(args, store, dl)
            return slice_index.sync(args, providers, dl, reindex=reindex)

    def test_incremental_sync_reuse_update_and_prune(self):
        s1 = self.archive / "s1.jsonl"
        s2 = self.archive / "s2.jsonl"
        _write_pi(s1, self.repo, "s1", "First question", "a.py", "alpha unique keyword", "done")
        _write_pi(s2, self.repo, "s2", "Second question", "a.py", "beta unique keyword", "done")

        conn, stats, _ = self._sync()
        try:
            self.assertEqual((stats["recordings_total"], stats["recordings_indexed"], stats["recordings_reused"]), (2, 2, 0))
            self.assertEqual(stats["slices_indexed"], 2)
        finally:
            conn.close()

        # Unchanged -> 0 indexed, 2 reused.
        conn, stats, _ = self._sync()
        try:
            self.assertEqual((stats["recordings_indexed"], stats["recordings_reused"]), (0, 2))
        finally:
            conn.close()

        # Modify s1 and delete s2 -> 1 indexed, 1 pruned.
        _write_pi(s1, self.repo, "s1", "First question updated", "a.py", "gamma unique keyword", "done")
        s2.unlink()
        conn, stats, _ = self._sync()
        try:
            self.assertEqual((stats["recordings_total"], stats["recordings_indexed"], stats["recordings_pruned"]), (1, 1, 1))
            self.assertEqual(slice_index.search_passages_fts(conn, '"beta"'), [])
            self.assertEqual(len(slice_index.search_passages_fts(conn, '"gamma"')), 1)
        finally:
            conn.close()

    def test_indexes_more_than_old_100_recording_cap(self):
        for i in range(115):
            _write_pi(self.archive / f"r{i:03d}.jsonl", self.repo, f"r{i}",
                      f"Read doc {i}", "a.py", f"passage body for chapter_{i:03d}", "ok")
        env = {"TRACE_SESSIONS_SETTINGS": str(self.settings), **{name: None for name in ENV_DROP}}
        out = invoke(["slices", "chapter_000", "--no-dense", "--repo", self.repo, "--cache", self.cache], env=env)
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        doc = out.json()
        self.assertEqual(doc["coverage"]["index"]["recordings_total"], 115)
        self.assertEqual(len(doc["slices"]), 1)

    def test_embeddings_append_and_model_reset(self):
        _write_pi(self.archive / "s1.jsonl", self.repo, "s1", "Q", "a.py", "hello world", "ok")
        conn, _, _ = self._sync()
        emb_dir = slice_index.index_dir(resolve_provider(str(self.repo), str(self.cache), None).path)
        try:
            pending = slice_index.unembedded_passages(conn, emb_dir, "m1")
            self.assertGreater(len(pending), 0)
            dim = 4
            buf = struct.pack("<" + "e" * (len(pending) * dim), *([0.5] * (len(pending) * dim)))
            slice_index.append_embeddings(conn, emb_dir, "m1", dim, [p[0] for p in pending], buf)
            self.assertEqual(slice_index.unembedded_passages(conn, emb_dir, "m1"), [])
            self.assertEqual(len(slice_index.indexed_embedding_rows(conn)), len(pending))
            # Switching model clears emb_row so new model re-embeds cleanly.
            reset = slice_index.unembedded_passages(conn, emb_dir, "m2")
            self.assertEqual(len(reset), len(pending))
        finally:
            conn.close()


class Phase2QueryConsolidationTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        home = Path(tmp.name)
        self.repo, self.cache, self.archive = home / "repo", home / "cache", home / "recordings"
        empty = home / "empty"
        for d in (self.repo, self.archive, empty):
            d.mkdir()
        (self.repo / "target.py").write_text("def run():\n    return 1\n")
        (self.repo / "other.py").write_text("x = 1\n")
        import subprocess
        subprocess.run(["git", "init", "-q"], cwd=self.repo, check=True)
        subprocess.run(["git", "config", "user.email", "t@example.com"], cwd=self.repo, check=True)
        subprocess.run(["git", "config", "user.name", "Test"], cwd=self.repo, check=True)
        subprocess.run(["git", "add", "."], cwd=self.repo, check=True)
        subprocess.run(["git", "commit", "-q", "-m", "init"], cwd=self.repo, check=True)
        self.sha = subprocess.run(["git", "rev-parse", "HEAD"], cwd=self.repo, check=True,
                                  capture_output=True, text=True).stdout.strip()
        self.settings = home / "settings.json"
        self.settings.write_text(json.dumps({"recordings": {
            "pi": [str(self.archive)], "codex": [str(empty)], "claude-code": [str(empty)],
            "dsh": [str(empty)], "antigravity": [str(empty)]}}))

    def _session(self, name, mtime, user_text, tool_name, tool_args, tool_out, reply_text):
        entries = [
            {"type": "session", "version": 3, "id": name, "timestamp": "2026-11-20T10:00:00Z", "cwd": str(self.repo)},
            {"type": "message", "id": f"{name}u", "parentId": None, "timestamp": "2026-11-20T10:00:01Z",
             "message": {"role": "user", "content": [{"type": "text", "text": user_text}]}},
            {"type": "message", "id": f"{name}c", "parentId": f"{name}u", "timestamp": "2026-11-20T10:00:02Z",
             "message": {"role": "assistant", "stopReason": "toolUse",
                         "content": [{"type": "toolCall", "id": "tc1", "name": tool_name, "arguments": tool_args}]}},
            {"type": "message", "id": f"{name}r", "parentId": f"{name}c", "timestamp": "2026-11-20T10:00:03Z",
             "message": {"role": "toolResult", "toolCallId": "tc1", "toolName": tool_name, "isError": False,
                         "content": [{"type": "text", "text": tool_out}]}},
            {"type": "message", "id": f"{name}a", "parentId": f"{name}r", "timestamp": "2026-11-20T10:00:04Z",
             "message": {"role": "assistant", "stopReason": "stop", "content": [{"type": "text", "text": reply_text}]}},
        ]
        p = self.archive / f"{name}.jsonl"
        p.write_text("\n".join(json.dumps(e) for e in entries) + "\n", encoding="utf-8")
        os.utime(p, (mtime, mtime))
        return p

    def test_activity_signals_trace_and_investigate_reach_old_sessions_and_filter_reads(self):
        base = 1_700_000_000.0
        # Old target session: edited target.py, witnessed commit, recorded decision.
        self._session("old_target", base, "Fix target.py invariant: never bypass lock",
                      "edit", {"path": "target.py", "oldText": "return 1", "newText": "return 2"},
                      "ok", f"[main {self.sha[:7]}] init")
        self._session("old_commit", base + 10, "Commit target work",
                      "bash", {"command": "git commit -am init"},
                      f"[main {self.sha[:7]}] init\n 1 file changed", "Verified commit.")
        # Newer noise sessions with read_content mentioning "quasar" (must be ignored by investigate's FTS filter).
        for i in range(6):
            self._session(f"noise_{i}", base + 100 + i * 10, f"Unrelated work {i}",
                          "read", {"path": "other.py"}, f"quasar_read_only_token_{i}", "Done.")

        env = {"TRACE_SESSIONS_SETTINGS": str(self.settings), **{name: None for name in ENV_DROP}}

        # 1. activity with --max-recordings 2 reaches old_target via slice_index.
        act = invoke(["activity", "target.py", "--max-recordings", "2", "--repo", self.repo, "--cache", self.cache], env=env)
        self.assertEqual(act.returncode, 0, act.stdout + act.stderr)
        self.assertGreaterEqual(act.json()["coverage"]["activity"]["matched_operations"], 1)

        # 2. trace with --max-recordings 2 finds old_commit via slice_index_commit (0 files read in targeted_search).
        tr = invoke(["trace", self.sha, "--max-recordings", "2", "--repo", self.repo, "--cache", self.cache], env=env)
        self.assertEqual(tr.returncode, 0, tr.stdout + tr.stderr)
        tr_doc = tr.json()
        self.assertEqual(tr_doc["coverage"]["targeted_search"]["basis"], "slice_index_commit")
        self.assertEqual(tr_doc["coverage"]["targeted_search"]["files_read"], 0)
        self.assertGreaterEqual(tr_doc["coverage"]["targeted_search"]["files_matched"], 1)

        # 3. investigate excludes read_content from its FTS5 candidate hits.
        inv = invoke(["investigate", "bypass", "lock", "--max-recordings", "2", "--repo", self.repo, "--cache", self.cache], env=env)
        self.assertEqual(inv.returncode, 0, inv.stdout + inv.stderr)
        self.assertTrue(any("never bypass lock" in r.get("excerpt", "") for r in inv.json()["results"]))

        args = SimpleNamespace(
            recordings=[str(self.archive)], project_root=[], root_map=[], exclude_session=[], include_current=False,
            max_candidates=50000, max_scan_bytes=64 * 1024 * 1024, max_events=25000,
            max_record_bytes=2 * 1024 * 1024, max_recordings=2, repo=str(self.repo), cache=str(self.cache),
        )
        store = resolve_provider(str(self.repo), str(self.cache), None)
        with Deadline(30) as dl:
            prov = Providers(args, store, dl)
            hits_read, _ = slice_index.recordings_for_investigate(args, prov, dl, ["quasar_read_only_token_0"])
            hits_real, _ = slice_index.recordings_for_investigate(args, prov, dl, ["bypass", "lock"])
        self.assertEqual(hits_read, {})
        self.assertTrue(any("old_target" in k for k in hits_real))


if __name__ == "__main__":
    unittest.main()
