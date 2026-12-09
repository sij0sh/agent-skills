"""Hybrid Slice Ranker: Structural + Passage FTS5 BM25 + Optional Dense Embeddings (RRF)
and Adaptive Floating-Depth Gates (`rerank`, `rerank-all`, `dense-z`, `lexical`, `none`).

Built-in, stdlib-only core (`Structural` + `PassageLexical`); neural `PassageDense`
and `RerankerYieldGate` plug in seamlessly when an `MLClient` is available.
"""
import math
import re
import sqlite3

from ..facts import slice_index

RRF_K = 60
SOURCE_WEIGHTS = {
    "code_edit": 1.35,
    "error": 1.35,
    "summary": 1.25,
    "intent": 1.2,
    "rationale": 1.15,
    "read_content": 1.0,
}
# Tie-breakers only: adjacent RRF ranks differ by ~2.5e-4, so priors never reorder distinct ranks.
PRIOR = {"corrections": 2e-5, "commits": 2e-5, "recovered_failures": 1e-5}
EDIT, READ, COMMIT, ERROR, MENTION = 3.0, 1.0, 3.0, 2.0, 0.5
LEXICAL_SAFETY_CAP = 50
LEXICAL_REL_FLOOR = 0.20

QUESTION_STOPWORDS = frozenset("""
    about above across actually after again against all almost alone along already also although
    always am among an and another any anyone anything anywhere apparently are around as at be
    because been before being below beneath beside between beyond both but by can catalogue
    chapter chapters could did do does doing done down during each either enough especially even
    eventually ever every everyone everything everywhere few for from further had has have having
    he her here hers herself him himself his how however i if in into involves is it its itself
    just less many may me mean might more most much must my myself neither no nobody none nor not
    nothing now of off often on once only onto or other others our ours ourselves out over own
    perhaps quite rather really reveal revealed reveals role same series several shall she should
    significant since so some somebody someone something somewhat still such summarize tell text
    than that the their theirs them themselves then there therefore these they thing things this
    those though through throughout thus to together too toward towards true under until up upon
    us very was we were what whatever when whenever where whereas wherever whether which while who
    whom whose why whole will with within without would yet you your yours yourself yourselves
""".split())


def pool(values, top=2):
    """Pool passage scores to a slice score: `0.7 * max + 0.3 * mean(top-2)`."""
    v = sorted(values, reverse=True)
    if not v:
        return 0.0
    k = min(top, len(v))
    return 0.7 * v[0] + 0.3 * (sum(v[:k]) / k)


def filter_goal_words(words):
    """Drop natural-language function words from goal tokens; keep all if filtering leaves none."""
    raw = list(words)
    kept = [w for w in raw if w.lower() not in QUESTION_STOPWORDS]
    return kept if kept else raw


class Query:
    def __init__(self, goal, words, targets, shas, symbols, errors):
        self.goal = goal
        self.words = filter_goal_words(words)
        self.symbols = list(symbols)
        self.targets = {t.lower() for t in targets}
        self.shas = [s.lower() for s in shas]
        self.errors = [" ".join(e.split()).lower() for e in errors if e.strip()]


class Structural:
    name, floor = "structural", 0.0

    def score(self, query, cards):
        out = {}
        for card in cards:
            total, evidence = 0.0, []
            for path in card["edited"]:
                if path.lower() in query.targets:
                    total += EDIT
                    evidence.append("edit:" + path)
            for path in card["read"]:
                if path.lower() in query.targets and path not in card["edited"]:
                    total += READ
                    evidence.append("read:" + path)
            for commit in card["commits"]:
                sha = commit["sha"].lower()
                if any(sha.startswith(s[:12]) or s.startswith(sha) for s in query.shas) or \
                        {p.lower() for p in commit["paths"]} & query.targets:
                    total += COMMIT
                    evidence.append("commit:" + sha[:7])
            for family in card["errors"]:
                if any(e[:120] in family.lower() or family.lower()[:120] in e for e in query.errors):
                    total += ERROR
                    evidence.append("error:" + family[:40])
            code = card["fields"]["code"].lower()
            for symbol in query.symbols:
                if symbol.lower() in code:
                    total += MENTION
                    evidence.append("symbol:" + symbol)
            if total > self.floor:
                out[card["slice_id"]] = (total, list(dict.fromkeys(evidence)))
        return out


def _quote(text):
    return '"' + text.replace('"', '""') + '"'


def _terms(query):
    terms = [*query.words, *sorted(query.targets), *query.symbols, *(e[:120] for e in query.errors)]
    return [t for t in dict.fromkeys(terms) if re.search(r"\w", t)]


def fts_query(query):
    """OR of quoted words, target paths, symbols and error lines; None when there is nothing to match."""
    return " OR ".join(_quote(t) for t in _terms(query)) or None


# ---------------------------------------------------------------- passage-level specialists & RRF

def score_passages_lexical(conn, query, transient_passages=None, exclude_kinds=(), weights=SOURCE_WEIGHTS):
    """Run FTS5 BM25 over indexed (+ optional transient) passages and pool to slices.

    Returns `(slice_scores {sid: (score, evidence)}, passage_scores {(sid, pidx): score})`.
    """
    match = fts_query(query)
    if not match:
        return {}, {}
    hits = slice_index.search_passages_fts(conn, match, exclude_kinds=exclude_kinds, weights=weights)
    if transient_passages:
        hits.extend(_search_transient_fts(transient_passages, match, exclude_kinds, weights))

    by_slice = {}
    passage_scores = {}
    kinds_by_slice = {}
    for sid, pidx, skind, sc in hits:
        by_slice.setdefault(sid, []).append(sc)
        kinds_by_slice.setdefault(sid, set()).add(skind)
        key = (sid, pidx)
        if sc > passage_scores.get(key, 0.0):
            passage_scores[key] = sc

    slice_scores = {}
    for sid, scores in by_slice.items():
        pooled = pool(scores)
        ev = [f"bm25p:{len(scores)}"] + sorted(f"kind:{k}" for k in kinds_by_slice[sid])[:3]
        slice_scores[sid] = (pooled, ev)
    return slice_scores, passage_scores


def _search_transient_fts(transient_passages, match, exclude_kinds, weights):
    rows = [(sid, p["passage_idx"], p["source_kind"], p["text"])
            for sid, plist in transient_passages.items()
            for p in plist if p["source_kind"] not in exclude_kinds]
    if not rows:
        return []
    db = sqlite3.connect(":memory:")
    try:
        db.execute("CREATE VIRTUAL TABLE p USING fts5(sid UNINDEXED, pidx UNINDEXED, skind UNINDEXED, text, "
                   "tokenize='porter unicode61')")
        db.executemany("INSERT INTO p VALUES (?, ?, ?, ?)", rows)
        found = db.execute("SELECT sid, pidx, skind, -bm25(p) FROM p WHERE p MATCH ?", (match,)).fetchall()
    except sqlite3.OperationalError:
        return []
    finally:
        db.close()
    out = []
    for sid, pidx, skind, raw in found:
        if raw > 0:
            out.append((sid, int(pidx), skind, float(raw) * float((weights or {}).get(skind, 1.0))))
    return out


def score_passages_dense(conn, index_dir, ml_client, query_text, transient_passages=None, exclude_kinds=()):
    """Compute cosine similarity over indexed (+ transient) passage vectors and pool to slices.

    Returns `(slice_scores {sid: (score, evidence)}, passage_scores {(sid, pidx): score})`.
    """
    if not ml_client or not ml_client.available:
        return {}, {}
    meta = slice_index.embedding_meta(index_dir)
    indexed = slice_index.indexed_embedding_rows(conn, exclude_kinds=exclude_kinds) if meta else []
    emb_path = index_dir / "embeddings.f16"
    emb_rows = [r[3] for r in indexed]

    extra_meta, extra_texts = [], []
    for sid, plist in (transient_passages or {}).items():
        for p in plist:
            if p["source_kind"] not in exclude_kinds:
                extra_meta.append((sid, p["passage_idx"]))
                extra_texts.append(p["text"])

    if not emb_rows and not extra_texts:
        return {}, {}
    dim = int(meta["dim"]) if meta else 0
    scores, extra_scores = ml_client.score_dense(
        emb_path if emb_rows else None, emb_rows, dim, query_text, extra_texts=extra_texts
    )

    by_slice = {}
    passage_scores = {}
    for (sid, pidx, _, _), sc in zip(indexed, scores):
        sc = float(sc)
        by_slice.setdefault(sid, []).append(sc)
        passage_scores[(sid, pidx)] = sc
    for (sid, pidx), sc in zip(extra_meta, extra_scores):
        sc = float(sc)
        by_slice.setdefault(sid, []).append(sc)
        passage_scores[(sid, pidx)] = sc

    slice_scores = {sid: (pool(vals), ["dense"]) for sid, vals in by_slice.items()}
    return slice_scores, passage_scores


def stage1_fuse(cards_by_sid, structural_scores, lexical_scores, dense_scores,
                lexical_passages, dense_passages):
    """Fuse Structural + PassageLexical + PassageDense via RRF at slice and passage levels.

    Returns `(ordered_sids, rrf_scores, specialist_ranks, passage_fused)`.
    """
    specialists = {}
    if structural_scores:
        specialists["structural"] = structural_scores
    if lexical_scores:
        specialists["lexical"] = lexical_scores
    if dense_scores:
        specialists["dense"] = dense_scores

    ranks = {}
    rrf_scores = {}
    for name, scores in specialists.items():
        ordered = sorted(scores, key=lambda sid: (-scores[sid][0], sid))
        ranks[name] = {sid: i + 1 for i, sid in enumerate(ordered)}
        for pos, sid in enumerate(ordered, 1):
            rrf_scores[sid] = rrf_scores.get(sid, 0.0) + 1.0 / (RRF_K + pos)

    # Prior tie-breakers only
    final = {}
    for sid, base in rrf_scores.items():
        priors = (cards_by_sid.get(sid) or {}).get("priors") or {}
        final[sid] = base + sum(w * min(1, priors.get(k, 0)) for k, w in PRIOR.items())
    ordered_sids = sorted(final, key=lambda sid: (-final[sid], sid))

    # Passage-level RRF for ordering passages inside each slice before reranker gating.
    passage_fused = {}
    for pname, pscores in (("lexical", lexical_passages), ("dense", dense_passages)):
        if not pscores:
            continue
        p_ordered = sorted(pscores, key=lambda k: (-pscores[k], k))
        for pos, key in enumerate(p_ordered, 1):
            if pname == "lexical" and pscores[key] <= 0:
                continue
            passage_fused[key] = passage_fused.get(key, 0.0) + 1.0 / (RRF_K + pos)

    return ordered_sids, final, ranks, passage_fused


# ---------------------------------------------------------------- adaptive floating-depth gates

def gate_rerank(ordered_sids, passages_by_sid, passage_fused, ml_client, query_text,
                tau=0.5, per_slice=3, batch=10, eps=0.1, patience=2, min_probe=20, limit=None):
    """Probe slices in stage-1 order in batches; admit when `max(P(yes)) >= tau`; stop on yield decay."""
    if not ordered_sids:
        return [], {"mode": "rerank" if per_slice else "rerank-all", "threshold": tau,
                    "passages_per_slice": per_slice, "probed": 0, "pairs_scored": 0,
                    "admitted": 0, "stopped_early": False}, {}
    admitted, gate_scores = [], {}
    probed, pairs_scored, low_batches, stopped_early = 0, 0, 0, False

    for start in range(0, len(ordered_sids), batch):
        chunk = ordered_sids[start:start + batch]
        batch_texts, batch_map = [], []
        for sid in chunk:
            plist = passages_by_sid.get(sid) or []
            if per_slice and len(plist) > per_slice:
                plist = sorted(plist, key=lambda p: (-passage_fused.get((sid, p["passage_idx"]), 0.0),
                                                     p["passage_idx"]))[:per_slice]
            for p in plist:
                batch_texts.append(p["text"])
                batch_map.append(sid)

        max_by_sid = {sid: 0.0 for sid in chunk}
        if batch_texts:
            pairs_scored += len(batch_texts)
            probs = ml_client.rerank(query_text, batch_texts)
            for sid, prob in zip(batch_map, probs):
                if prob > max_by_sid[sid]:
                    max_by_sid[sid] = float(prob)

        got = 0
        for sid in chunk:
            score = max_by_sid[sid]
            gate_scores[sid] = round(score, 6)
            if score >= tau:
                admitted.append(sid)
                got += 1
                if limit is not None and len(admitted) >= limit:
                    break
        probed += len(chunk)
        if limit is not None and len(admitted) >= limit:
            stopped_early = True
            break
        low_batches = (low_batches + 1) if (got / len(chunk) < eps) else 0
        if low_batches >= patience and probed >= min_probe:
            stopped_early = True
            break

    mode = "rerank" if per_slice else "rerank-all"
    telemetry = {"mode": mode, "threshold": tau, "passages_per_slice": per_slice,
                 "probed": probed, "pairs_scored": pairs_scored, "admitted": len(admitted),
                 "stopped_early": stopped_early}
    return admitted, telemetry, gate_scores


def gate_dense_z(ordered_sids, dense_scores, structural_scores, lexical_scores, z=2.0, limit=None):
    """Admit slices whose pooled dense cosine z-score >= `z` (safe fallback on tiny corpora)."""
    if not ordered_sids or not dense_scores:
        return [], {"mode": "dense-z", "threshold": z, "probed": len(ordered_sids),
                    "pairs_scored": 0, "admitted": 0, "stopped_early": False}, {}
    vals = [sc for sc, _ in dense_scores.values()]
    n = len(vals)
    if n < 3:
        admitted = [sid for sid in ordered_sids if sid in structural_scores or sid in lexical_scores]
        if limit is not None:
            admitted = admitted[:limit]
        return admitted, {"mode": "dense-z", "threshold": z, "probed": n, "pairs_scored": 0,
                          "admitted": len(admitted), "stopped_early": False}, {}

    mu = sum(vals) / n
    var = sum((x - mu) ** 2 for x in vals) / n
    sd = math.sqrt(var)
    if sd <= 1e-9:
        admitted = [sid for sid in ordered_sids if sid in structural_scores or sid in lexical_scores]
        if limit is not None:
            admitted = admitted[:limit]
        return admitted, {"mode": "dense-z", "threshold": z, "probed": n, "pairs_scored": 0,
                          "admitted": len(admitted), "stopped_early": False}, {}

    admitted, gate_scores = [], {}
    for sid in ordered_sids:
        sc = dense_scores.get(sid, (0.0,))[0]
        z_val = (sc - mu) / sd
        gate_scores[sid] = round(z_val, 4)
        if z_val >= z:
            admitted.append(sid)
            if limit is not None and len(admitted) >= limit:
                break
    return admitted, {"mode": "dense-z", "threshold": z, "probed": n, "pairs_scored": 0,
                      "admitted": len(admitted), "stopped_early": False}, gate_scores


def gate_lexical(ordered_sids, structural_scores, lexical_scores, limit=None,
                 rel_floor=LEXICAL_REL_FLOOR, safety_cap=LEXICAL_SAFETY_CAP):
    """Stdlib CPU floor: admit structural matches + passage BM25 matches above relative floor."""
    matched = [sid for sid in ordered_sids if sid in structural_scores or sid in lexical_scores]
    if not matched:
        return [], {"mode": "lexical", "threshold": rel_floor, "probed": len(ordered_sids),
                    "pairs_scored": 0, "admitted": 0, "stopped_early": False}, {}
    top_lex = max((lexical_scores[sid][0] for sid in matched if sid in lexical_scores), default=0.0)
    admitted = []
    for sid in matched:
        if sid in structural_scores or (top_lex > 0 and lexical_scores.get(sid, (0.0,))[0] >= top_lex * rel_floor):
            admitted.append(sid)
    cap = limit if limit is not None else safety_cap
    admitted = admitted[:cap]
    return admitted, {"mode": "lexical", "threshold": rel_floor, "probed": len(ordered_sids),
                      "pairs_scored": 0, "admitted": len(admitted), "stopped_early": len(matched) > len(admitted)}, {}


def gate_none(ordered_sids, structural_scores, lexical_scores, dense_scores, limit=None):
    """Export full stage-1 ordering without gate cutoff (for Layer-3 LLM-as-gate)."""
    if not dense_scores:
        ordered = [sid for sid in ordered_sids if sid in structural_scores or sid in lexical_scores]
    else:
        ordered = list(ordered_sids)
    admitted = ordered[:limit] if limit is not None else ordered
    return admitted, {"mode": "none", "threshold": None, "probed": len(ordered),
                      "pairs_scored": 0, "admitted": len(admitted),
                      "stopped_early": limit is not None and len(ordered) > len(admitted)}, {}
