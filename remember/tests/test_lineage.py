"""Lineage: exact parent chains, byte totals, tool-call balance and protocol-valid cut kinds."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from helper.facts import lineage
from support import invoke

ENV_DROP = ("PI_SESSION_FILE", "PI_SESSION_ID", "CODEX_THREAD_ID", "CLAUDE_SESSION_ID", "CLAUDE_CODE_SESSION_ID",
            "DSH_SESSION_ID", "ANTIGRAVITY_CONVERSATION_ID")


def msg(mid, parent, role, content, **extra):
    return {"type": "message", "id": mid, "parentId": parent, "timestamp": "2026-11-20T10:00:00Z",
            "message": {"role": role, "content": content, **extra}}


def call(mid, parent, cid):
    return msg(mid, parent, "assistant", [{"type": "toolCall", "id": cid, "name": "read",
                                           "arguments": {"path": "a.py"}}], stopReason="toolUse")


def result(mid, parent, cid):
    return {"type": "message", "id": mid, "parentId": parent, "timestamp": "2026-11-20T10:00:01Z",
            "message": {"role": "toolResult", "toolCallId": cid, "toolName": "read", "isError": False,
                        "content": [{"type": "text", "text": "x = 1\n"}]}}


def stop(mid, parent, text):
    return msg(mid, parent, "assistant", [{"type": "text", "text": text}], stopReason="stop")


class LineageCliTests(unittest.TestCase):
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

    def rows(self, entries):
        header = {"type": "session", "version": 3, "id": "s1", "timestamp": "2026-11-20T10:00:00Z",
                  "cwd": str(self.repo)}
        path = self.archive / "s1.jsonl"
        path.write_text("\n".join(json.dumps(e) for e in [header, *entries]) + "\n")
        env = {"TRACE_SESSIONS_SETTINGS": str(self.settings), **{name: None for name in ENV_DROP}}
        out = invoke(["query", "SELECT * FROM lineage", "--repo", self.repo, "--cache", self.cache,
                      "--recordings", path, "--limit", 200], env=env)
        self.assertEqual(out.returncode, 0, out.stdout)
        return {row["entry_id"]: row for row in out.json()["results"]}

    def test_branches_bytes_balance_and_cut_kinds(self):
        rows = self.rows([
            msg("u1", None, "user", [{"type": "text", "text": "Read a.py"}]),
            call("a1", "u1", "c1"), result("t1", "a1", "c1"), stop("a2", "t1", "a.py sets x."),
            msg("u2", "a2", "user", [{"type": "text", "text": "Branch A"}]), stop("a3", "u2", "Done A."),
            msg("u3", "a2", "user", [{"type": "text", "text": "Branch B"}]), call("a4", "u3", "c2"),
        ])
        self.assertEqual((rows["a1"]["open_tool_calls"], rows["a1"]["cut_kind"]), (1, None))
        self.assertEqual((rows["t1"]["open_tool_calls"], rows["t1"]["cut_kind"]), (0, "tool_turn_end"))
        self.assertEqual(rows["a2"]["cut_kind"], "clean_stop")
        self.assertEqual((rows["a4"]["open_tool_calls"], rows["a4"]["cut_kind"]), (1, None))
        self.assertEqual(rows["a3"]["depth"], 5)
        chain = ("u1", "a1", "t1", "a2", "u2", "a3")
        self.assertEqual(rows["a3"]["cumulative_bytes"], sum(rows[e]["record_bytes"] for e in chain))
        self.assertTrue(all(rows[e]["ancestry_status"] == "complete" for e in rows))
        self.assertEqual({rows[e]["ancestry_basis"] for e in rows}, {"recorded"})

    def test_missing_parent_is_incomplete_and_never_a_cut(self):
        rows = self.rows([
            msg("u1", None, "user", [{"type": "text", "text": "Start"}]), stop("a1", "u1", "Ok."),
            stop("a9", "ghost", "Orphan reply."),
        ])
        self.assertEqual(rows["a1"]["cut_kind"], "clean_stop")
        self.assertEqual((rows["a9"]["ancestry_status"], rows["a9"]["cut_kind"]), ("missing_ancestry", None))

    def test_compaction_counts_on_chain(self):
        rows = self.rows([
            msg("u1", None, "user", [{"type": "text", "text": "Start"}]), stop("a1", "u1", "Ok."),
            {"type": "compaction", "id": "k1", "parentId": "a1", "summary": "## Goal\nStart",
             "firstKeptEntryId": "a1", "tokensBefore": 10},
            msg("u2", "k1", "user", [{"type": "text", "text": "Next"}]), stop("a2", "u2", "Ok again."),
        ])
        self.assertEqual((rows["a1"]["compactions"], rows["a2"]["compactions"]), (0, 1))


class LinearLineageTests(unittest.TestCase):
    def test_linear_recording_uses_event_order(self):
        events = [
            {"recording_id": "r", "event_id": "e1", "message_id": "m1", "kind": "user_message", "role": "user",
             "order": 1, "lane": "l", "ref": {"length": 10}},
            {"recording_id": "r", "event_id": "e2", "message_id": "m2", "kind": "tool_call", "role": "assistant",
             "call_id": "c1", "order": 2, "lane": "l", "ref": {"length": 20}},
            {"recording_id": "r", "event_id": "e3", "message_id": "m3", "kind": "tool_result", "role": "tool",
             "call_id": "c1", "order": 3, "lane": "l", "ref": {"length": 30}},
            {"recording_id": "r", "event_id": "e4", "message_id": "m4", "kind": "assistant_message",
             "role": "assistant", "order": 4, "lane": "l", "ref": {"length": 40}},
        ]
        rows = {row["entry_id"]: row for row in lineage.rows_for({"file": "r", "events": events})}
        self.assertEqual(rows["m2"]["parent_id"], "m1")
        self.assertEqual(rows["m3"]["cut_kind"], "tool_turn_end")
        self.assertEqual(rows["m4"]["cut_kind"], "clean_stop")
        self.assertEqual(rows["m4"]["cumulative_bytes"], 100)
        self.assertEqual(rows["m4"]["ancestry_basis"], "linear")


if __name__ == "__main__":
    unittest.main()
