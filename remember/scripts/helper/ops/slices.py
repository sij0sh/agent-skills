"""Historic session slices: `remember slices` emits a HistoricSliceSet for frozen-history interrogation.

A slice is a fixed span (`session_slices`): a leaf chain cut at its compactions, ending
where the recording stops (including aborted sessions). Retrieval runs over the shared
incremental sidecar index (`facts/slice_index.py`):

1. Incremental sync: discover all project recordings and upsert new/modified recordings into
   `slice-index/index.sqlite` (with tagged paragraph-packed passages and structural metadata).
2. Stage-1 ranking (`ops/slice_rank.py`): RRF fusion of Structural + Passage FTS5 BM25
   (pooled `0.7*max + 0.3*top2_mean`) + optional Dense `Qwen3-Embedding-0.6B` passage vectors.
3. Stage-2 floating-depth gating: `Qwen3-Reranker-0.6B` yield gate (when CUDA GPU is free),
   dense z-threshold, or stdlib CPU lexical floor; `--gate none` exports full stage-1 order.
4. Reload only winning recordings to compute exact Git anchors (`as_of`), `dirty_paths`, and
   optional `file_snapshots`.
"""
import json

from ..facts import file_observations, session_slices, slice_cards, slice_index
from ..facts.session_digests import commit_details
from ..git import file_history
from . import commit_rank, ml_models, slice_rank

DEFAULT_MAX_PREFIX_TOKENS = 48_000
MAX_FILES_AT_X = 40
MAX_EXPORTED_PASSAGES = 6
EMBED_BATCH_CHUNKS = 512


def _op_path(providers, op):
    if op.get("path_location") == "repository":
        return providers.repo_path(op)
    return None


def expand_targets(resolver, root, paths, symbols, max_commits):
    """(aliases, symbol shas, symbol paths): historical names of each path, pickaxe commits per symbol."""
    aliases, shas, symbol_paths = set(), [], set()
    if not root:
        return aliases, shas, symbol_paths
    for path in paths:
        _, changes, _ = file_history.history(resolver, root, max_commits, follow=path)
        for row in changes:
            for name in (row.get("old_path"), row.get("new_path"), row.get("path")):
                if name and name not in paths:
                    aliases.add(name)
    for symbol in symbols:
        commits, changes, _ = file_history.history(resolver, root, max_commits, pickaxe=symbol)
        shas.extend(row["sha"] for row in commits if row.get("sha") not in shas)
        symbol_paths.update(row["path"] for row in changes if row.get("path"))
    return aliases, shas, symbol_paths


class Context:
    """Recorded facts for the winning recordings, indexed by slice entry."""

    def __init__(self, providers, root):
        self.providers, self.root = providers, root
        tables = providers.tables
        self.lineage = {}
        for row in tables.get("lineage", []):
            if row.get("ancestry_status") == "complete":
                self.lineage.setdefault(row["recording_id"], {})[row["entry_id"]] = row
        if not self.lineage:
            for row in tables.get("lineage", []):
                if row.get("ancestry_status") != "cycle":
                    self.lineage.setdefault(row["recording_id"], {})[row["entry_id"]] = row
        self.entry_of, self.events = {}, {}
        for recording in providers.recordings:
            for event in recording["events"]:
                rec = event.get("recording_id")
                key = slice_cards.entry_key(event)
                self.entry_of[(rec, event.get("event_id"))] = key
                self.events.setdefault((rec, key), []).append(event)
        self.ops = self._by_entry(tables.get("operations", []), ("call_event_id", "result_event_id"))
        self.witnesses = self._by_entry(tables.get("commit_links", []), ("event_id",))
        self.customs = {}
        for row in tables.get("custom_entries", []):
            self.customs.setdefault((row.get("recording_id"), row.get("entry_id")), []).append(row)
        self.commits = {}

    def _by_entry(self, rows, keys):
        out = {}
        for row in rows:
            rec = row.get("recording_id")
            entry = next((self.entry_of.get((rec, row.get(k))) for k in keys if row.get(k)), None)
            if entry is not None:
                out.setdefault((rec, entry), []).append(row)
        return out

    def commit(self, sha):
        if sha not in self.commits:
            message, paths = commit_details(self.providers.resolver, self.root, sha) if self.root else (None, [])
            self.commits[sha] = (message or "", list(paths))
        return self.commits[sha]


# ---------------------------------------------------------------- historical state

def as_of(ctx, row, chain):
    """Git anchor for the slice end: latest resolved witnessed commit on root..end, else the commit before its time."""
    rec, end = row["recording_id"], row["end_order"] or 0
    best = None
    for entry in chain:
        for w in ctx.witnesses.get((rec, entry), ()):
            if w.get("failed") or w.get("object_resolved") != "true" or (w.get("order") or 0) > end:
                continue
            if best is None or (w.get("order") or 0) > (best.get("order") or 0):
                best = w
    if best is not None:
        return {"sha": best["sha"], "basis": "witnessed_commit", "object_resolved": True,
                "reachable_from_head": best.get("reachable_from_head") == "true", "_order": best.get("order")}
    stamp = row.get("end_timestamp")
    if ctx.root and stamp:
        found = (ctx.providers.resolver.run(ctx.root, "rev-list", "-n", "1", f"--before={stamp}", "HEAD") or "").strip()
        if found:
            return {"sha": found, "basis": "timestamp_inferred", "object_resolved": True, "_order": None}
    return {"sha": None, "basis": "unavailable", "object_resolved": False, "_order": None}


def state_at(ctx, row, chain, anchor, entries):
    """(dirty paths on root..end after the anchor commit, paths the slice itself read or edited)."""
    dirty, files = set(), set()
    since, members = anchor.get("_order"), set(entries)
    rec = row["recording_id"]
    for entry in chain:
        for op in ctx.ops.get((rec, entry), ()):
            path = _op_path(ctx.providers, op)
            if not path:
                continue
            if entry in members and op.get("action") in ("file_read", "file_edit"):
                files.add(path)
            if op.get("action") == "file_edit" and op.get("outcome") == "succeeded" and \
                    (since is None or (op.get("order") or 0) > since):
                dirty.add(path)
    return sorted(dirty), files


# ---------------------------------------------------------------- driver

def _resolve_gate(requested, ml_client):
    if requested in ("rerank", "rerank-all", "dense-z") and not ml_client.available:
        raise ValueError(f"--gate {requested} requires an ML runtime ({ml_client.reason}); "
                         "pass --ml-python PATH, set $REMEMBER_ML_PYTHON, or use --gate lexical")
    if requested == "auto":
        if ml_client.available and ml_client.cuda:
            return "rerank"
        if ml_client.available:
            return "dense-z"
        return "lexical"
    return requested


def _ensure_embeddings(conn, emb_dir, ml_client, deadline, target_dim=None):
    pending = slice_index.unembedded_passages(conn, emb_dir, ml_models.EMB_MODEL)
    if not pending:
        return
    meta = slice_index.embedding_meta(emb_dir)
    dim_opt = (meta["dim"] if meta else None) or target_dim
    for start in range(0, len(pending), EMBED_BATCH_CHUNKS):
        deadline.check()
        chunk = pending[start:start + EMBED_BATCH_CHUNKS]
        dim, raw_f16 = ml_client.embed_passages([t for _, t in chunk], embedding_dim=dim_opt)
        slice_index.append_embeddings(conn, emb_dir, ml_models.EMB_MODEL, dim,
                                      [pid for pid, _ in chunk], raw_f16)


def _load_entries_map(conn, sids):
    if not sids:
        return {}
    out = {}
    sids_list = list(sids)
    for start in range(0, len(sids_list), 500):
        chunk = sids_list[start:start + 500]
        placeholders = ",".join("?" for _ in chunk)
        for r in conn.execute(f"SELECT slice_id, entry_ids_json FROM slices WHERE slice_id IN ({placeholders})", chunk):
            out[r["slice_id"]] = json.loads(r["entry_ids_json"])
    return out


def build(args, providers, deadline, paths):
    goal = " ".join(args.goal or ())
    words = commit_rank.terms(goal) if goal else []
    symbols = list(getattr(args, "symbol", None) or ())
    errors = list(args.error or ())
    if not (words or paths or symbols or errors):
        raise ValueError("slices needs descriptive GOAL words, --path, --symbol or --error")
    limit = getattr(args, "slice_limit", None)
    max_tokens = getattr(args, "max_prefix_tokens", None) or DEFAULT_MAX_PREFIX_TOKENS
    root = providers.resolver.repo(providers.store.root)
    aliases, shas, symbol_paths = expand_targets(providers.resolver, root, paths, symbols, args.max_commits)
    targets = set(paths) | aliases | symbol_paths
    deadline.check()

    requested_gate = getattr(args, "gate", "auto")
    no_dense = bool(getattr(args, "no_dense", False))
    want_ml = (not no_dense) and (requested_gate != "lexical")
    if requested_gate in ("rerank", "rerank-all", "dense-z") and no_dense and requested_gate == "dense-z":
        raise ValueError("--gate dense-z cannot be combined with --no-dense")

    query_meta = {"goal": goal or None, "paths": sorted(paths), "historical_aliases": sorted(aliases),
                  "symbols": symbols, "symbol_shas": shas[:20], "errors": errors}

    conn, index_stats, _ = slice_index.sync(
        args, providers, deadline, reindex=bool(getattr(args, "reindex", False))
    )
    ml_client = ml_models.open_ml(
        explicit_python=getattr(args, "ml_python", None),
        disabled=not (want_ml or requested_gate in ("rerank", "rerank-all")),
    )
    try:
        effective_gate = _resolve_gate(requested_gate, ml_client)
        rows_by_sid, cards = slice_index.load_cards_and_rows(conn)
        cards_by_sid = {c["slice_id"]: c for c in cards}

        if not rows_by_sid:
            gate_info = {
                "mode": effective_gate, "threshold": getattr(args, "gate_threshold", None),
                "probed": 0, "pairs_scored": 0, "admitted": 0, "stopped_early": False,
                "ml_backend": ml_client.backend,
                **({"ml_reason": ml_client.reason} if not ml_client.available and ml_client.reason else {}),
            }
            return {"query": query_meta, "gate": gate_info,
                    "slices": [], "coverage": {"index": index_stats, "none_found": True}}

        emb_dir = slice_index.index_dir(providers.store.path)
        use_dense = ml_client.available and not no_dense
        if use_dense:
            _ensure_embeddings(conn, emb_dir, ml_client, deadline,
                               target_dim=getattr(args, "embedding_dim", None))
            deadline.check()

        query_obj = slice_rank.Query(goal, words, targets, shas, symbols, errors)
        structural_scores = slice_rank.Structural().score(query_obj, cards)
        lexical_scores, lexical_passages = slice_rank.score_passages_lexical(conn, query_obj)
        query_text = goal or " ".join([*sorted(targets), *symbols, *errors])
        dense_scores, dense_passages = (
            slice_rank.score_passages_dense(conn, emb_dir, ml_client, query_text)
            if use_dense else ({}, {})
        )

        ordered_sids, rrf_scores, spec_ranks, passage_fused = slice_rank.stage1_fuse(
            cards_by_sid, structural_scores, lexical_scores, dense_scores,
            lexical_passages, dense_passages,
        )

        tau = getattr(args, "gate_threshold", None)
        per_slice = getattr(args, "passages_per_slice", None)
        if effective_gate in ("rerank", "rerank-all"):
            ps = 0 if effective_gate == "rerank-all" else (3 if per_slice is None else per_slice)
            thresh = 0.5 if tau is None else tau
            passages_by_sid = slice_index.fetch_passages_for_slices(conn, ordered_sids)
            admitted_sids, gate_info, gate_scores = slice_rank.gate_rerank(
                ordered_sids, passages_by_sid, passage_fused, ml_client, query_text,
                tau=thresh, per_slice=ps, limit=limit,
            )
        elif effective_gate == "dense-z":
            thresh = 2.0 if tau is None else tau
            admitted_sids, gate_info, gate_scores = slice_rank.gate_dense_z(
                ordered_sids, dense_scores, structural_scores, lexical_scores, z=thresh, limit=limit,
            )
            passages_by_sid = slice_index.fetch_passages_for_slices(conn, admitted_sids) if getattr(args, "include_passages", False) else {}
        elif effective_gate == "lexical":
            admitted_sids, gate_info, gate_scores = slice_rank.gate_lexical(
                ordered_sids, structural_scores, lexical_scores, limit=limit,
            )
            passages_by_sid = slice_index.fetch_passages_for_slices(conn, admitted_sids) if getattr(args, "include_passages", False) else {}
        else:
            admitted_sids, gate_info, gate_scores = slice_rank.gate_none(
                ordered_sids, structural_scores, lexical_scores, dense_scores, limit=limit,
            )
            passages_by_sid = slice_index.fetch_passages_for_slices(conn, admitted_sids) if getattr(args, "include_passages", False) else {}

        gate_info["ml_backend"] = ml_client.backend
        if not ml_client.available and ml_client.reason:
            gate_info["ml_reason"] = ml_client.reason

        stage1_pos = {sid: idx for idx, sid in enumerate(ordered_sids, 1)}
        # Rank admitted slices by gate score (if available) then stage-1 RRF score.
        ranked_order = sorted(
            admitted_sids,
            key=lambda sid: (-gate_scores.get(sid, 0.0), -rrf_scores.get(sid, 0.0), sid),
        )
        final_pos = {sid: idx for idx, sid in enumerate(ranked_order, 1)}
        entries_map = _load_entries_map(conn, admitted_sids)
    finally:
        ml_client.close()
        conn.close()

    if admitted_sids:
        winning_recs = sorted({rows_by_sid[sid]["recording_id"] for sid in admitted_sids})
        providers.reload_recordings(winning_recs)
        providers.load({"operations", "commit_links", "lineage", "custom_entries"})
        deadline.check()
        ctx = Context(providers, root)
    else:
        ctx = None

    spec_map = {"structural": structural_scores, "lexical": lexical_scores, "dense": dense_scores}
    # Emit admitted slices in chronological order while preserving relevance ranks.
    chron_sids = sorted(admitted_sids, key=lambda sid: (rows_by_sid[sid].get("end_timestamp") or "", sid))
    include_passages = bool(getattr(args, "include_passages", False))
    with_card = bool(getattr(args, "cards", False))
    with_snapshots = bool(getattr(args, "export_snapshots", False))

    out = []
    for sid in chron_sids:
        row = rows_by_sid[sid]
        card = cards_by_sid[sid]
        channels = {name: round(sc[sid][0], 4) for name, sc in spec_map.items() if sid in sc}
        ranks = {name: spec_ranks[name][sid] for name in spec_ranks if sid in spec_ranks[name]}
        evidence = list(dict.fromkeys(e for name in spec_map if sid in spec_map[name] for e in spec_map[name][sid][1]))
        relevance = {
            "score": round(rrf_scores.get(sid, 0.0), 6),
            "rank": final_pos[sid],
            "stage1_rank": stage1_pos[sid],
            "channels": channels,
            "ranks": ranks,
            "evidence": evidence,
        }
        if sid in gate_scores:
            relevance["gate_score"] = gate_scores[sid]

        exported_passages = None
        if include_passages:
            plist = passages_by_sid.get(sid) or []
            top_p = sorted(plist, key=lambda p: (-passage_fused.get((sid, p["passage_idx"]), 0.0),
                                                 -lexical_passages.get((sid, p["passage_idx"]), 0.0),
                                                 p["passage_idx"]))[:MAX_EXPORTED_PASSAGES]
            exported_passages = [{
                "passage_idx": p["passage_idx"],
                "source_kind": p["source_kind"],
                "text": p["text"],
                **({"score": round(passage_fused[(sid, p["passage_idx"])], 6)}
                   if (sid, p["passage_idx"]) in passage_fused else {}),
            } for p in top_p]

        out.append(emit(ctx, row, entries_map[sid], card, relevance, targets, max_tokens,
                        with_card, with_snapshots, exported_passages))

    coverage = {
        "index": index_stats,
        "slices": len(rows_by_sid),
        "none_found": not out,
    }
    return {"query": query_meta, "gate": gate_info,
            "slices": out, "coverage": coverage}


def emit(ctx, row, entries, card, relevance, targets, max_tokens, with_card, with_snapshots, exported_passages=None):
    rec = row["recording_id"]
    chain = session_slices.ancestors(ctx.lineage.get(rec, {}), row["end_entry_id"])
    anchor = as_of(ctx, row, chain)
    dirty, touched = state_at(ctx, row, chain, anchor, entries)
    files = sorted(targets) + sorted(touched - targets)[:max(0, MAX_FILES_AT_X - len(targets))]
    anchor_public = {k: v for k, v in anchor.items() if not k.startswith("_")}
    anchor_public["dirty_paths"] = dirty
    item = {
        "slice_id": row["slice_id"], "recording_file": rec, "harness": row.get("harness"),
        "session": row.get("session"), "independent_session": row.get("independent_session"),
        "leaf_entry_id": row["leaf_entry_id"], "index": row["index"],
        "start_entry_id": row["start_entry_id"], "end_entry_id": row["end_entry_id"],
        "start_kind": row["start_kind"], "end_kind": row["end_kind"], "closed": bool(row["closed"]),
        "start_timestamp": row.get("start_timestamp"), "end_timestamp": row.get("end_timestamp"),
        "est_tokens": row["est_tokens"],
        "native_branch_eligible": bool(row.get("harness") == "pi" and row.get("ancestry_basis") == "recorded"
                                       and row["est_tokens"] <= max_tokens),
        "first_request": row.get("first_request") or "",
        "as_of": anchor_public, "files_at_x": files, "relevance": relevance,
    }
    if with_snapshots:
        found = file_observations.snapshots_at(
            ctx.providers.recordings, ctx.providers.cache, ctx.providers.tables.get("operations", []),
            ctx.providers.repo_path, {(rec, row.get("lane")): (set(dirty), row["end_order"])}) if dirty else {}
        texts = found.get((rec, row.get("lane")), {})
        item["file_snapshots"] = {p: texts[p] for p in dirty if p in texts}
        item["as_of"]["snapshot_missing"] = [p for p in dirty if p not in texts]
    if with_card:
        item["card"] = {k: card[k] for k in ("fields", "priors", "skeleton")}
    if exported_passages is not None:
        item["passages"] = exported_passages
    return item


TABLE_COLUMNS = ("slice_id", "end_timestamp", "harness", "span", "tokens", "native", "score", "channels",
                 "as_of", "request")


def table_rows(doc):
    return [{"slice_id": s["slice_id"], "end_timestamp": s["end_timestamp"], "harness": s["harness"],
             "span": f"{s['start_kind']}#{s['index']}->{s['end_kind']}", "tokens": s["est_tokens"],
             "native": s["native_branch_eligible"], "score": s["relevance"]["score"],
             "channels": ",".join(sorted(s["relevance"]["channels"])),
             "as_of": (s["as_of"].get("sha") or "")[:10], "request": s["first_request"][:60]}
            for s in doc["slices"]]
