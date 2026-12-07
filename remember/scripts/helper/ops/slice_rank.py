"""Rank Slice Cards against a query with orthogonal specialists and a Best-of-N union.

Specialists implement `score(query, cards) -> {slice_id: (score, evidence)}`; only scores
above the specialist's `floor` count. Built-in, stdlib only:

- `structural`: exact target paths (+ Git aliases), pickaxe/commit SHAs, commits that
  changed a target, error families
- `lexical`: SQLite FTS5 BM25F over the card fields (code x3, intent x2, rationale x1)

Fusion is Reciprocal Rank Fusion, but admission is a union: a slice is kept when it is in
the RRF top `RRF_ADMIT` or in the top `SPECIALIST_ADMIT` of any single specialist, so one
specialist's smoking gun is never buried by another's blind spot. No specialist above its
floor means nothing is relevant: the result is empty, never a forced rank #1.
A dense or reranker specialist plugs in by adding one object with `name`, `floor`, `score`.
"""
import re
import sqlite3

RRF_K = 60
RRF_ADMIT = 15
SPECIALIST_ADMIT = 5
FIELD_WEIGHTS = (3.0, 2.0, 1.0)  # code, intent, rationale
# Tie-breakers only: adjacent RRF ranks differ by ~2.5e-4, so priors never reorder distinct ranks.
PRIOR = {"corrections": 2e-5, "commits": 2e-5, "recovered_failures": 1e-5}
MAX_TERM_EVIDENCE = 6
EDIT, READ, COMMIT, ERROR, MENTION = 3.0, 1.0, 3.0, 2.0, 0.5


class Query:
    def __init__(self, goal, words, targets, shas, symbols, errors):
        self.goal, self.words, self.symbols = goal, list(words), list(symbols)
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


class Lexical:
    name, floor = "lexical", 0.0

    def score(self, query, cards):
        match = fts_query(query)
        if not match or not cards:
            return {}
        db = sqlite3.connect(":memory:")
        try:
            db.execute("CREATE VIRTUAL TABLE cards USING fts5(slice_id UNINDEXED, code, intent, rationale, "
                       "tokenize='porter unicode61')")
            db.executemany("INSERT INTO cards VALUES (?, ?, ?, ?)",
                           [(c["slice_id"], *(c["fields"][f] for f in ("code", "intent", "rationale")))
                            for c in cards])
            rows = db.execute(f"SELECT slice_id, -bm25(cards, 0.0, {', '.join(map(str, FIELD_WEIGHTS))}) "
                              "FROM cards WHERE cards MATCH ?", (match,)).fetchall()
        except sqlite3.OperationalError:
            return {}
        finally:
            db.close()
        terms = [t.lower() for t in _terms(query)]
        fields = {c["slice_id"]: c["fields"] for c in cards}
        out = {}
        for sid, score in rows:
            if score > self.floor:
                hits = [f"fts:{name}:{t}" for t in terms for name in ("code", "intent", "rationale")
                        if t in fields[sid][name].lower()]
                out[sid] = (round(score, 4), hits[:MAX_TERM_EVIDENCE] or ["fts"])
        return out


SPECIALISTS = (Structural(), Lexical())


def rank(query, cards, limit, specialists=SPECIALISTS):
    """[(card, relevance)] best first, at most `limit`; empty when no specialist matched."""
    by_id = {c["slice_id"]: c for c in cards}
    results = {s.name: s.score(query, cards) for s in specialists}
    ranks, admitted = {}, set()
    for name, scores in results.items():
        ordered = sorted(scores, key=lambda sid: (-scores[sid][0], sid))
        ranks[name] = {sid: i + 1 for i, sid in enumerate(ordered)}
        admitted.update(ordered[:SPECIALIST_ADMIT])
    fused = {}
    for name, positions in ranks.items():
        for sid, position in positions.items():
            fused[sid] = fused.get(sid, 0.0) + 1.0 / (RRF_K + position)
    admitted.update(sorted(fused, key=lambda sid: (-fused[sid], sid))[:RRF_ADMIT])
    final = {}
    for sid in admitted:
        priors = by_id[sid]["priors"]
        final[sid] = fused[sid] + sum(w * min(1, priors.get(k, 0)) for k, w in PRIOR.items())
    ordered = sorted(final, key=lambda sid: (-final[sid], sid))[:limit]
    out = []
    for position, sid in enumerate(ordered, 1):
        channels = {name: round(results[name][sid][0], 4) for name in results if sid in results[name]}
        evidence = list(dict.fromkeys(e for name in results if sid in results[name] for e in results[name][sid][1]))
        out.append((by_id[sid], {"score": round(final[sid], 6), "rank": position, "channels": channels,
                                 "ranks": {name: ranks[name][sid] for name in ranks if sid in ranks[name]},
                                 "evidence": evidence}))
    return out
