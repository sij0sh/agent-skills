"""Optional ML backend for dense passage embeddings (`Qwen3-Embedding-0.6B`) and
cross-encoder yield gating (`Qwen3-Reranker-0.6B` with `logits_to_keep=1`).

Preserves remember's stdlib-only core invariant:
1. If `--ml-python` / `$REMEMBER_ML_PYTHON` / `settings.json["ml"]["python"]` is configured,
   spawns a persistent JSON-RPC worker subprocess on that Python environment.
2. Otherwise, checks if `torch`, `transformers`, `sentence_transformers`, and `numpy` are
   importable in-process.
3. Otherwise returns an unavailable client so callers fall back cleanly to CPU BM25.
"""
import base64
import importlib.util
import json
import os
import subprocess
import sys
from pathlib import Path

from ..core.paths import DEFAULT_SETTINGS, SCRIPTS_ROOT

EMB_MODEL = "Qwen/Qwen3-Embedding-0.6B"
RR_MODEL = "Qwen/Qwen3-Reranker-0.6B"
EMB_TASK = ("Given a query about a software engineering or reading session, "
            "retrieve session passages that help answer it")
RR_TASK = ("Judge whether this session passage contains information, decisions, "
           "errors, or evidence that helps answer the query")

_SETTINGS_PATH = Path(os.environ.get("TRACE_SESSIONS_SETTINGS") or DEFAULT_SETTINGS)
_CACHE = {}


def configured_ml_python(explicit=None):
    """Resolve explicit `--ml-python`, `$REMEMBER_ML_PYTHON`, or `settings.json['ml']['python']`."""
    if explicit:
        return str(Path(explicit).expanduser())
    env_py = os.environ.get("REMEMBER_ML_PYTHON")
    if env_py:
        return str(Path(env_py).expanduser())
    settings_path = Path(os.environ.get("TRACE_SESSIONS_SETTINGS") or _SETTINGS_PATH)
    if settings_path.is_file():
        try:
            data = json.loads(settings_path.read_text(encoding="utf-8"))
            ml = data.get("ml") if isinstance(data, dict) else None
            if isinstance(ml, dict) and isinstance(ml.get("python"), str) and ml["python"].strip():
                return str(Path(os.path.expandvars(ml["python"])).expanduser())
        except (OSError, ValueError):
            pass
    return None


def inprocess_available():
    return all(importlib.util.find_spec(pkg) is not None
               for pkg in ("numpy", "torch", "transformers", "sentence_transformers"))


# ---------------------------------------------------------------- model execution (runs inside ML python)

MIN_CUDA_FREE_BYTES = int(1.6 * 1024 * 1024 * 1024)


def _select_device():
    import torch
    if not torch.cuda.is_available():
        return "cpu"
    try:
        free_bytes, _ = torch.cuda.mem_get_info()
        if free_bytes >= MIN_CUDA_FREE_BYTES:
            return "cuda"
    except Exception:
        pass
    return "cpu"


def _load_embedder(model_name):
    key = ("emb", model_name)
    if key not in _CACHE:
        import torch
        from sentence_transformers import SentenceTransformer
        device = _select_device()
        kwargs = {"torch_dtype": torch.float16} if device == "cuda" else {}
        emb = SentenceTransformer(model_name, device=device, model_kwargs=kwargs)
        emb.max_seq_length = 1024
        _CACHE[key] = emb
    return _CACHE[key]


def _load_reranker(model_name):
    key = ("rr", model_name)
    if key not in _CACHE:
        import torch
        from transformers import AutoModelForCausalLM, AutoTokenizer
        device = _select_device()
        dtype = torch.float16 if device == "cuda" else torch.float32
        tok = AutoTokenizer.from_pretrained(model_name, padding_side="left")
        model = AutoModelForCausalLM.from_pretrained(model_name, torch_dtype=dtype).to(device).eval()
        prefix = ("<|im_start|>system\nJudge whether the Document meets the requirements based on the Query "
                  "and the Instruct provided. Note that the answer can only be \"yes\" or \"no\"."
                  "<|im_end|>\n<|im_start|>user\n")
        suffix = "<|im_end|>\n<|im_start|>assistant\n<think>\n\n</think>\n\n"
        _CACHE[key] = (
            tok, model, device,
            tok(prefix, add_special_tokens=False)["input_ids"],
            tok(suffix, add_special_tokens=False)["input_ids"],
            tok.convert_tokens_to_ids("yes"),
            tok.convert_tokens_to_ids("no"),
        )
    return _CACHE[key]


def _handle_request(req):
    import numpy as np
    import torch

    op = req.get("op")
    if op == "ping":
        device = _select_device()
        return {"ok": True, "cuda": device == "cuda", "device": device}

    if op == "embed_passages":
        texts = req.get("texts") or []
        model_name = req.get("model") or EMB_MODEL
        batch_size = int(req.get("batch_size") or 64)
        target_dim = req.get("embedding_dim")
        if not texts:
            return {"ok": True, "dim": 0, "data_b64": ""}
        emb = _load_embedder(model_name)
        order = np.argsort([len(t) for t in texts])
        vecs = emb.encode([texts[int(k)] for k in order], batch_size=batch_size,
                          normalize_embeddings=True, show_progress_bar=False, convert_to_numpy=True)
        out = np.empty_like(vecs)
        out[order] = vecs
        if target_dim and int(target_dim) < out.shape[1]:
            out = out[:, :int(target_dim)]
            norms = np.linalg.norm(out, axis=1, keepdims=True)
            out = out / np.maximum(norms, 1e-12)
        f16 = np.ascontiguousarray(out, dtype="<f2")
        return {"ok": True, "dim": int(f16.shape[1]), "data_b64": base64.b64encode(f16.tobytes()).decode("ascii")}

    if op == "score_dense":
        model_name = req.get("model") or EMB_MODEL
        task = req.get("task") or EMB_TASK
        query = req.get("query") or ""
        emb_path = req.get("emb_path")
        emb_rows = req.get("emb_rows") or []
        dim = int(req.get("dim") or 0)
        extra_texts = req.get("extra_texts") or []
        emb = _load_embedder(model_name)
        q_vec = emb.encode([f"Instruct: {task}\nQuery: {query}"], normalize_embeddings=True,
                           show_progress_bar=False, convert_to_numpy=True)[0].astype(np.float32)
        if dim and dim < q_vec.shape[0]:
            q_vec = q_vec[:dim]
            q_vec = q_vec / max(float(np.linalg.norm(q_vec)), 1e-12)
        scores = []
        if emb_path and emb_rows and dim:
            mm = np.memmap(emb_path, dtype="<f2", mode="r")
            total = len(mm) // dim
            mat = mm[:total * dim].reshape(total, dim)
            idx = np.asarray(emb_rows, dtype=np.int64)
            sims = mat[idx].astype(np.float32) @ q_vec
            scores = [float(x) for x in sims]
        extra_scores = []
        if extra_texts:
            ex_vecs = emb.encode(extra_texts, batch_size=64, normalize_embeddings=True,
                                 show_progress_bar=False, convert_to_numpy=True).astype(np.float32)
            if dim and dim < ex_vecs.shape[1]:
                ex_vecs = ex_vecs[:, :dim]
                norms = np.linalg.norm(ex_vecs, axis=1, keepdims=True)
                ex_vecs = ex_vecs / np.maximum(norms, 1e-12)
            extra_scores = [float(x) for x in (ex_vecs @ q_vec)]
        return {"ok": True, "scores": scores, "extra_scores": extra_scores}

    if op == "rerank":
        model_name = req.get("model") or RR_MODEL
        task = req.get("task") or RR_TASK
        query = req.get("query") or ""
        texts = req.get("texts") or []
        batch_size = int(req.get("batch_size") or 32)
        max_len = int(req.get("max_len") or 640)
        if not texts:
            return {"ok": True, "scores": []}
        tok, model, device, pre, suf, yes_id, no_id = _load_reranker(model_name)
        order = np.argsort([len(t) for t in texts])
        scores = np.zeros(len(texts), dtype=np.float32)
        with torch.no_grad():
            for b in range(0, len(texts), batch_size):
                idx = order[b:b + batch_size]
                bodies = [f"<Instruct>: {task}\n<Query>: {query}\n<Document>: {texts[int(k)]}" for k in idx]
                enc = tok(bodies, padding=False, truncation="longest_first", return_attention_mask=False,
                          max_length=max_len - len(pre) - len(suf), add_special_tokens=False)
                enc["input_ids"] = [pre + ids + suf for ids in enc["input_ids"]]
                enc = tok.pad(enc, padding=True, return_tensors="pt").to(device)
                logits = model(**enc, logits_to_keep=1).logits[:, -1, :]
                pair = torch.stack([logits[:, no_id], logits[:, yes_id]], dim=1).float()
                scores[idx] = torch.softmax(pair, dim=1)[:, 1].cpu().numpy()
        return {"ok": True, "scores": [float(x) for x in scores]}

    return {"ok": False, "error": f"unknown op: {op}"}


def worker_main():
    """Line-delimited JSON RPC loop executed inside the configured ML Python interpreter."""
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            req = json.loads(line)
            if req.get("op") == "quit":
                sys.stdout.write(json.dumps({"ok": True}) + "\n")
                sys.stdout.flush()
                break
            resp = _handle_request(req)
        except Exception as exc:  # pragma: no cover - surfaced to caller over RPC
            resp = {"ok": False, "error": f"{type(exc).__name__}: {exc}"}
        sys.stdout.write(json.dumps(resp) + "\n")
        sys.stdout.flush()


# ---------------------------------------------------------------- client interface

class MLClient:
    """Unified interface over subprocess ML worker, in-process ML, or unavailable fallback."""

    def __init__(self, backend="unavailable", python_path=None, reason=None):
        self.backend = backend
        self.python_path = python_path
        self.reason = reason
        self.cuda = False
        self.device = "none"
        self._proc = None

    @property
    def available(self):
        return self.backend in ("subprocess", "inprocess")

    def start(self):
        if self.backend == "subprocess":
            boot = (f"import sys; sys.path.insert(0, {str(SCRIPTS_ROOT)!r}); "
                    "from helper.ops.ml_models import worker_main; worker_main()")
            self._proc = subprocess.Popen(
                [self.python_path, "-u", "-c", boot],
                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                text=True, encoding="utf-8",
            )
            info = self._rpc({"op": "ping"})
            self.cuda = bool(info.get("cuda"))
            self.device = info.get("device", "cpu")
        elif self.backend == "inprocess":
            info = _handle_request({"op": "ping"})
            self.cuda = bool(info.get("cuda"))
            self.device = info.get("device", "cpu")
        return self

    def _rpc(self, payload):
        if self.backend == "inprocess":
            resp = _handle_request(payload)
        elif self.backend == "subprocess":
            if self._proc is None or self._proc.poll() is not None:
                err = self._proc.stderr.read() if self._proc and self._proc.stderr else ""
                raise RuntimeError(f"ML worker exited unexpectedly: {err[:400]}")
            self._proc.stdin.write(json.dumps(payload) + "\n")
            self._proc.stdin.flush()
            line = self._proc.stdout.readline()
            if not line:
                err = self._proc.stderr.read() if self._proc.stderr else ""
                raise RuntimeError(f"ML worker closed stdout: {err[:400]}")
            resp = json.loads(line)
        else:
            raise RuntimeError(f"ML backend unavailable ({self.reason})")
        if not resp.get("ok"):
            raise RuntimeError(resp.get("error") or "ML request failed")
        return resp

    def embed_passages(self, texts, model=EMB_MODEL, batch_size=64, embedding_dim=None):
        """Return `(dim, raw_float16_bytes)` for `texts`."""
        resp = self._rpc({"op": "embed_passages", "model": model, "texts": list(texts),
                          "batch_size": batch_size, "embedding_dim": embedding_dim})
        raw = base64.b64decode(resp["data_b64"]) if resp.get("data_b64") else b""
        return int(resp["dim"]), raw

    def score_dense(self, emb_path, emb_rows, dim, query, extra_texts=(), model=EMB_MODEL, task=EMB_TASK):
        resp = self._rpc({
            "op": "score_dense", "emb_path": str(emb_path) if emb_path else None,
            "emb_rows": list(emb_rows), "dim": int(dim), "query": query,
            "extra_texts": list(extra_texts), "model": model, "task": task,
        })
        return resp["scores"], resp.get("extra_scores", [])

    def rerank(self, query, texts, model=RR_MODEL, task=RR_TASK, batch_size=32, max_len=640):
        resp = self._rpc({
            "op": "rerank", "model": model, "task": task, "query": query,
            "texts": list(texts), "batch_size": batch_size, "max_len": max_len,
        })
        return resp["scores"]

    def close(self):
        if self._proc is not None:
            try:
                if self._proc.poll() is None:
                    self._proc.stdin.write(json.dumps({"op": "quit"}) + "\n")
                    self._proc.stdin.flush()
                    self._proc.wait(timeout=2)
            except Exception:
                try:
                    self._proc.kill()
                except OSError:
                    pass
            finally:
                for stream in (self._proc.stdin, self._proc.stdout, self._proc.stderr):
                    try:
                        if stream:
                            stream.close()
                    except OSError:
                        pass
                self._proc = None

    def __enter__(self):
        return self.start()

    def __exit__(self, *exc):
        self.close()


def open_ml(explicit_python=None, disabled=False):
    """Create and start an `MLClient`; falls back cleanly when no ML runtime is present."""
    if disabled:
        return MLClient("unavailable", reason="disabled")
    py = configured_ml_python(explicit_python)
    if py:
        if not Path(py).is_file():
            return MLClient("unavailable", python_path=py, reason=f"missing_ml_python:{py}")
        client = MLClient("subprocess", python_path=py)
        try:
            return client.start()
        except Exception as exc:
            client.close()
            return MLClient("unavailable", python_path=py, reason=f"worker_error:{exc}")
    if inprocess_available():
        try:
            return MLClient("inprocess").start()
        except Exception as exc:
            return MLClient("unavailable", reason=f"inprocess_error:{exc}")
    return MLClient("unavailable", reason="ml_unavailable")
