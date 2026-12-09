"""Hybrid slice ranking, pooling, adaptive gates, and subprocess ML worker tests."""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from helper.ops import slice_rank
from support import invoke

ENV_DROP = ("PI_SESSION_FILE", "PI_SESSION_ID", "CODEX_THREAD_ID", "CLAUDE_SESSION_ID", "CLAUDE_CODE_SESSION_ID",
            "DSH_SESSION_ID", "ANTIGRAVITY_CONVERSATION_ID")


class FakeML:
    """Deterministic MLClient stub for gate unit tests."""
    available = True
    backend = "mock"
    cuda = True

    def __init__(self, probs_by_substring):
        self.probs = probs_by_substring
        self.calls = 0

    def rerank(self, query, texts):
        self.calls += 1
        out = []
        for t in texts:
            score = 0.05
            for key, val in self.probs.items():
                if key in t:
                    score = max(score, val)
            out.append(score)
        return out


class HybridRankUnitTests(unittest.TestCase):
    def test_pool_formula_07_max_plus_03_top2_mean(self):
        self.assertAlmostEqual(slice_rank.pool([]), 0.0)
        self.assertAlmostEqual(slice_rank.pool([0.8]), 0.8)
        # 0.7 * 0.9 + 0.3 * ((0.9 + 0.5) / 2) = 0.63 + 0.21 = 0.84
        self.assertAlmostEqual(slice_rank.pool([0.1, 0.5, 0.9]), 0.84)

    def test_question_stopword_filtering_keeps_content_and_fallback(self):
        self.assertEqual(slice_rank.filter_goal_words(["what", "does", "rand", "cleanse"]), ["rand", "cleanse"])
        self.assertEqual(slice_rank.filter_goal_words(["what", "does"]), ["what", "does"])

    def test_rerank_yield_gate_floats_depth_and_stops_on_decay(self):
        # 35 slices: first 12 hit (yield 100%, then 20%), remaining 23 miss (< eps 0.1 for 2 batches)
        ordered = [f"slice:{i:012x}" for i in range(35)]
        passages = {sid: [{"passage_idx": 0, "source_kind": "read_content",
                           "text": f"hit_{i}" if i < 12 else f"miss_{i}"}]
                    for i, sid in enumerate(ordered)}
        ml = FakeML({"hit_": 0.92})
        admitted, info, scores = slice_rank.gate_rerank(
            ordered, passages, {}, ml, "q", tau=0.5, per_slice=3, batch=10, eps=0.1, patience=2, min_probe=20
        )
        self.assertEqual(len(admitted), 12)
        self.assertTrue(info["stopped_early"])
        # Batch 0 (0..9): 10/10 hits -> low=0; Batch 1 (10..19): 2/10 -> low=0;
        # Batch 2 (20..29): 0/10 -> low=1; Batch 3 (30..34): 0/5 -> low=2 -> stop!
        #Wait: 30..34 is the last chunk anyway, try 50 slices to prove early stop before end!
        ordered50 = [f"slice:{i:012x}" for i in range(50)]
        passages50 = {sid: [{"passage_idx": 0, "source_kind": "read_content",
                             "text": f"hit_{i}" if i < 12 else f"miss_{i}"}]
                      for i, sid in enumerate(ordered50)}
        admitted50, info50, _ = slice_rank.gate_rerank(
            ordered50, passages50, {}, ml, "q", tau=0.5, per_slice=3, batch=10, eps=0.1, patience=2, min_probe=20
        )
        self.assertEqual(len(admitted50), 12)
        self.assertEqual(info50["probed"], 40)
        self.assertTrue(info50["stopped_early"])

    def test_rerank_and_dense_z_reject_nulls(self):
        ordered = [f"slice:{i:012x}" for i in range(25)]
        passages = {sid: [{"passage_idx": 0, "source_kind": "read_content", "text": "unrelated"}] for sid in ordered}
        ml = FakeML({"needle": 0.95})
        admitted, info, _ = slice_rank.gate_rerank(ordered, passages, {}, ml, "moria", tau=0.5, min_probe=20)
        self.assertEqual(admitted, [])
        self.assertTrue(info["stopped_early"])

        # Uniform noise -> z < 3.0 rejects all
        dense = {sid: (0.20 + (i % 3) * 0.01, ["dense"]) for i, sid in enumerate(ordered)}
        adm_z, _, _ = slice_rank.gate_dense_z(ordered, dense, {}, {}, z=3.0)
        self.assertEqual(adm_z, [])


class SubprocessMLCliTests(unittest.TestCase):
    def test_cli_with_mock_ml_python_runs_dense_and_rerank_gate(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            repo, cache, archive = home / "repo", home / "cache", home / "recordings"
            empty = home / "empty"
            for d in (repo, archive, empty):
                d.mkdir()
            (repo / "app.py").write_text("x = 1\n")
            settings = home / "settings.json"
            settings.write_text(json.dumps({"recordings": {
                "pi": [str(archive)], "codex": [str(empty)], "claude-code": [str(empty)],
                "dsh": [str(empty)], "antigravity": [str(empty)]}}))

            # Create 2 sessions: one about Asmodean, one unrelated
            for sid, body in (("s1", "Asmodean died in a dark pantry"), ("s2", "Baking sourdough bread recipe")):
                entries = [
                    {"type": "session", "version": 3, "id": sid, "timestamp": "2026-11-20T10:00:00Z", "cwd": str(repo)},
                    {"type": "message", "id": "u1", "parentId": None, "timestamp": "2026-11-20T10:00:01Z",
                     "message": {"role": "user", "content": [{"type": "text", "text": "Read note"}]}},
                    {"type": "message", "id": "c1", "parentId": "u1", "timestamp": "2026-11-20T10:00:02Z",
                     "message": {"role": "assistant", "stopReason": "toolUse",
                                 "content": [{"type": "toolCall", "id": "t1", "name": "read", "arguments": {"path": "app.py"}}]}},
                    {"type": "message", "id": "r1", "parentId": "c1", "timestamp": "2026-11-20T10:00:03Z",
                     "message": {"role": "toolResult", "toolCallId": "t1", "toolName": "read", "isError": False,
                                 "content": [{"type": "text", "text": body}]}},
                    {"type": "message", "id": "a1", "parentId": "r1", "timestamp": "2026-11-20T10:00:04Z",
                     "message": {"role": "assistant", "stopReason": "stop", "content": [{"type": "text", "text": "Done."}]}},
                ]
                (archive / f"{sid}.jsonl").write_text("\n".join(json.dumps(e) for e in entries) + "\n")

            # Mock ML python wrapper that intercepts worker_main() RPC
            fake_ml = home / "fake_ml.py"
            fake_ml.write_text("""#!/usr/bin/env python3
import base64, json, struct, sys

def vec(text):
    t = text.lower()
    return [1.0, 0.0] if ("asmodean" in t or "pantry" in t) else [0.0, 1.0]

for line in sys.stdin:
    if not line.strip():
        continue
    req = json.loads(line)
    op = req.get("op")
    if op == "quit":
        print(json.dumps({"ok": True}), flush=True)
        break
    elif op == "ping":
        print(json.dumps({"ok": True, "cuda": True, "device": "cuda"}), flush=True)
    elif op == "embed_passages":
        texts = req["texts"]
        flat = [v for t in texts for v in vec(t)]
        raw = struct.pack("<" + "e" * len(flat), *flat)
        print(json.dumps({"ok": True, "dim": 2, "data_b64": base64.b64encode(raw).decode()}), flush=True)
    elif op == "score_dense":
        qv = vec(req["query"])
        dim = req["dim"]
        data = open(req["emb_path"], "rb").read()
        rows = struct.unpack("<" + "e" * (len(data) // 2), data)
        scores = [rows[r * dim] * qv[0] + rows[r * dim + 1] * qv[1] for r in req["emb_rows"]]
        print(json.dumps({"ok": True, "scores": scores, "extra_scores": []}), flush=True)
    elif op == "rerank":
        q = req["query"].lower()
        scores = [0.95 if ("asmodean" in q and "asmodean" in t.lower()) else 0.02 for t in req["texts"]]
        print(json.dumps({"ok": True, "scores": scores}), flush=True)
""", encoding="utf-8")
            fake_py = home / "fake_python.sh"
            fake_py.write_text(f"#!/usr/bin/env bash\nexec {sys.executable} {fake_ml}\n", encoding="utf-8")
            os.chmod(fake_py, 0o755)

            env = {"TRACE_SESSIONS_SETTINGS": str(settings), **{name: None for name in ENV_DROP}}
            out = invoke(["slices", "Who killed Asmodean", "--ml-python", fake_py,
                          "--repo", repo, "--cache", cache], env=env)
            self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
            doc = out.json()
            self.assertNotIn("schema_version", doc)
            self.assertIn("stage1_rank", doc["slices"][0]["relevance"])
            self.assertEqual(doc["gate"]["mode"], "rerank")
            self.assertEqual(doc["gate"]["ml_backend"], "subprocess")
            self.assertEqual(len(doc["slices"]), 1)
            self.assertEqual(Path(doc["slices"][0]["recording_file"]).name, "s1.jsonl")
            self.assertIn("dense", doc["slices"][0]["relevance"]["channels"])
            self.assertGreaterEqual(doc["slices"][0]["relevance"]["gate_score"], 0.9)

            # Null query -> 0 slices admitted by rerank gate
            out_null = invoke(["slices", "Gandalf Moria", "--ml-python", fake_py,
                               "--repo", repo, "--cache", cache], env=env)
            self.assertEqual(out_null.returncode, 0, out_null.stdout + out_null.stderr)
            null_doc = out_null.json()
            self.assertEqual(null_doc["slices"], [])
            self.assertTrue(null_doc["coverage"]["none_found"])


if __name__ == "__main__":
    unittest.main()
