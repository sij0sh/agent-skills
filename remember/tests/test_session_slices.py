"""session_slices: leaf chains cut at compactions; aborted ends; branch and fork dedupe."""
import json
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from helper.facts import session_slices
from support import invoke

ENV_DROP = ("PI_SESSION_FILE", "PI_SESSION_ID", "CODEX_THREAD_ID", "CLAUDE_SESSION_ID", "CLAUDE_CODE_SESSION_ID",
            "DSH_SESSION_ID", "ANTIGRAVITY_CONVERSATION_ID")


def msg(mid, parent, role, content, **extra):
    return {"type": "message", "id": mid, "parentId": parent, "timestamp": "2026-11-20T10:00:00Z",
            "message": {"role": role, "content": content, **extra}}


def user(mid, parent, text):
    return msg(mid, parent, "user", [{"type": "text", "text": text}])


def stop(mid, parent, text):
    return msg(mid, parent, "assistant", [{"type": "text", "text": text}], stopReason="stop")


def call(mid, parent, cid):
    return msg(mid, parent, "assistant", [{"type": "toolCall", "id": cid, "name": "read",
                                           "arguments": {"path": "a.py"}}], stopReason="toolUse")


def compaction(mid, parent):
    return {"type": "compaction", "id": mid, "parentId": parent, "timestamp": "2026-11-20T10:00:00Z",
            "summary": "## Goal\nKeep going", "firstKeptEntryId": parent, "tokensBefore": 10}


class SessionSlicesCliTests(unittest.TestCase):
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

    def write(self, name, entries, parent=None, age=None):
        header = {"type": "session", "version": 3, "id": name, "timestamp": "2026-11-20T10:00:00Z",
                  "cwd": str(self.repo)}
        if parent:
            header["parentSession"] = str(parent)
        path = self.archive / f"{name}.jsonl"
        path.write_text("\n".join(json.dumps(e) for e in [header, *entries]) + "\n")
        if age:
            stamp = time.time() - age
            os.utime(path, (stamp, stamp))
        return path

    def slices(self, *paths):
        env = {"TRACE_SESSIONS_SETTINGS": str(self.settings), **{name: None for name in ENV_DROP}}
        args = ["query", "SELECT * FROM session_slices ORDER BY recording_id, leaf_entry_id, \"index\"",
                "--repo", self.repo, "--cache", self.cache, "--limit", 200]
        for path in paths:
            args += ["--recordings", path]
        out = invoke(args, env=env)
        self.assertEqual(out.returncode, 0, out.stdout)
        return out.json()["results"]

    @staticmethod
    def spans(rows):
        return [(r["start_entry_id"], r["end_entry_id"], r["start_kind"], r["end_kind"]) for r in rows]

    def test_no_compaction_is_one_slice_root_to_end(self):
        path = self.write("s1", [user("u1", None, "Start"), stop("a1", "u1", "Ok."),
                                 user("u2", "a1", "More"), stop("a2", "u2", "Done.")], age=7200)
        rows = self.slices(path)
        self.assertEqual(self.spans(rows), [("u1", "a2", "root", "clean_stop")])
        self.assertEqual((rows[0]["entries"], rows[0]["closed"]), (4, 1))
        self.assertGreater(rows[0]["est_tokens"], 0)

    def test_one_compaction_splits_before_and_from_the_summary(self):
        path = self.write("s1", [user("u1", None, "Start"), stop("a1", "u1", "Ok."), compaction("k1", "a1"),
                                 user("u2", "k1", "Next"), stop("a2", "u2", "Ok again.")])
        rows = self.slices(path)
        self.assertEqual(self.spans(rows), [("u1", "a1", "root", "compaction"),
                                            ("k1", "a2", "compaction", "clean_stop")])
        self.assertEqual([r["closed"] for r in rows], [1, 0])  # the live tail is still open

    def test_two_compactions_make_three_slices(self):
        path = self.write("s1", [user("u1", None, "Start"), stop("a1", "u1", "Ok."), compaction("k1", "a1"),
                                 user("u2", "k1", "Next"), stop("a2", "u2", "Ok."), compaction("k2", "a2"),
                                 user("u3", "k2", "Last"), stop("a3", "u3", "Ok.")])
        rows = self.slices(path)
        self.assertEqual([(r["start_entry_id"], r["end_entry_id"]) for r in rows],
                         [("u1", "a1"), ("k1", "a2"), ("k2", "a3")])
        self.assertEqual([r["index"] for r in rows], [0, 1, 2])

    def test_aborted_session_ends_at_its_last_entry(self):
        path = self.write("s1", [user("u1", None, "Start"), stop("a1", "u1", "Ok."),
                                 user("u2", "a1", "Read it"), call("a2", "u2", "c1")])
        self.assertEqual(self.spans(self.slices(path)), [("u1", "a2", "root", "aborted")])

    def test_branches_share_a_compacted_slice_once(self):
        path = self.write("s1", [user("u1", None, "Start"), stop("a1", "u1", "Ok."), compaction("k1", "a1"),
                                 user("u2", "k1", "Branch A"), stop("a2", "u2", "A."),
                                 user("u3", "k1", "Branch B"), stop("a3", "u3", "B.")])
        rows = self.slices(path)
        self.assertEqual(sorted((r["start_entry_id"], r["end_entry_id"]) for r in rows),
                         [("k1", "a2"), ("k1", "a3"), ("u1", "a1")])

    def test_fork_copy_is_subsumed_by_the_longer_fork(self):
        entries = [user("u1", None, "Start"), stop("a1", "u1", "Ok.")]
        parent = self.write("s1", entries)
        child = self.write("s2", [*entries, user("u2", "a1", "Continue"), stop("a2", "u2", "Done.")], parent=parent)
        rows = self.slices(parent, child)
        self.assertEqual([(r["start_entry_id"], r["end_entry_id"]) for r in rows], [("u1", "a2")])
        self.assertEqual(Path(rows[0]["recording_id"]).name, "s2.jsonl")


class StitchTests(unittest.TestCase):
    def test_compaction_restart_stitches_through_logical_parent(self):
        def row(entry, parent, order, **extra):
            return {"recording_id": "/nonexistent/r", "entry_id": entry, "parent_id": parent, "order": order,
                    "record_bytes": 36, "ancestry_status": "complete", "ancestry_basis": "recorded",
                    "cut_kind": "clean_stop" if entry.startswith("a") else None,
                    "role": {"u": "user", "a": "assistant"}.get(entry[0]), **extra}
        lineage = [row("u1", None, 1), row("a1", "u1", 2),
                   row("b1", None, 3, is_compaction=1, logical_parent_id="a1"),  # Claude Code compact_boundary
                   row("u2", "b1", 4), row("a2", "u2", 5)]
        rows, members, _ = session_slices.build(lineage, [{"recording_id": "/nonexistent/r", "session": "s"}])
        self.assertEqual([(r["start_entry_id"], r["end_entry_id"], r["end_kind"]) for r in rows],
                         [("u1", "a1", "compaction"), ("b1", "a2", "clean_stop")])
        self.assertEqual(rows[1]["est_tokens"], 30)
        self.assertEqual(members[rows[0]["slice_id"]], ["u1", "a1"])

    def test_parallel_tool_result_sibling_is_not_a_branch_and_trailing_system_is_trimmed(self):
        def row(entry, parent, order, role, **extra):
            return {"recording_id": "/nonexistent/r", "entry_id": entry, "parent_id": parent, "order": order,
                    "record_bytes": 10, "ancestry_status": "complete", "ancestry_basis": "recorded",
                    "role": role, **extra}
        lineage = [row("u1", None, 1, "user"),
                   row("t1", "u1", 2, "assistant"), row("t2", "t1", 3, "assistant"),  # one message, two calls
                   row("r2", "t2", 4, "user", tool_results=1),  # side result, forks two records up
                   row("r1", "t1", 5, "user", tool_results=1),
                   row("a1", "r1", 6, "assistant", cut_kind="clean_stop"), row("x1", "a1", 7, None)]
        rows, _, _ = session_slices.build(lineage, [{"recording_id": "/nonexistent/r", "session": "s"}])
        self.assertEqual([(r["leaf_entry_id"], r["end_entry_id"], r["end_kind"]) for r in rows],
                         [("x1", "a1", "clean_stop")])

    def test_incomplete_tail_or_truncated_root_marks_aborted(self):
        def row(entry, parent, order, role, status="complete", cut=None, **extra):
            return {"recording_id": "/nonexistent/r", "entry_id": entry, "parent_id": parent, "order": order,
                    "record_bytes": 20, "ancestry_status": status, "ancestry_basis": "recorded",
                    "role": role, "cut_kind": cut, **extra}
        # Tail entry after clean_stop lost ancestry -> end_kind becomes aborted.
        rows, _, _ = session_slices.build(
            [row("u1", None, 1, "user"), row("a1", "u1", 2, "assistant", cut="clean_stop"),
             row("x2", "a1", 3, "user", status="missing_ancestry")],
            [{"recording_id": "/nonexistent/r", "session": "s"}],
        )
        self.assertEqual([(r["start_entry_id"], r["end_entry_id"], r["end_kind"]) for r in rows],
                         [("u1", "a1", "aborted")])

        # Entire recording missing root parent -> still recovered as aborted instead of dropped.
        rows2, _, _ = session_slices.build(
            [row("u1", "missing_head", 1, "user", status="missing_ancestry"),
             row("a1", "u1", 2, "assistant", status="missing_ancestry")],
            [{"recording_id": "/nonexistent/r2", "session": "s2"}],
        )
        self.assertEqual([(r["start_entry_id"], r["end_entry_id"], r["end_kind"]) for r in rows2],
                         [("u1", "a1", "aborted")])

    def test_codex_and_dsh_compactions_split_slices(self):
        from helper.facts import lineage
        codex = {"file": "codex.jsonl", "record_ancestry": None, "events": [
            {"recording_id": "codex.jsonl", "event_id": "e1", "message_id": "m1", "kind": "user_message",
             "role": "user", "order": 1, "lane": "l", "ref": {"length": 20}},
            {"recording_id": "codex.jsonl", "event_id": "e2", "message_id": "m2", "kind": "assistant_message",
             "role": "assistant", "order": 2, "lane": "l", "ref": {"length": 20}},
            {"recording_id": "codex.jsonl", "event_id": "e3", "message_id": "m3", "kind": "summary",
             "role": "assistant", "native_type": "compacted", "purpose": "compaction",
             "order": 3, "lane": "l", "ref": {"length": 20}},
            {"recording_id": "codex.jsonl", "event_id": "e4", "message_id": "m4", "kind": "user_message",
             "role": "user", "order": 4, "lane": "l", "ref": {"length": 20}},
            {"recording_id": "codex.jsonl", "event_id": "e5", "message_id": "m5", "kind": "assistant_message",
             "role": "assistant", "order": 5, "lane": "l", "ref": {"length": 20}},
        ]}
        l_rows = lineage.rows_for(codex)
        s_rows, _, _ = session_slices.build(l_rows, [{"recording_id": "codex.jsonl", "session": "c1"}])
        self.assertEqual([(r["start_entry_id"], r["end_entry_id"], r["start_kind"], r["end_kind"]) for r in s_rows],
                         [("m1", "m2", "root", "compaction"), ("m3", "m5", "compaction", "clean_stop")])


if __name__ == "__main__":
    unittest.main()
