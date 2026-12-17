"""Emit a ContextPacket v1 (tests/schemas/context-packet.v1.json): goal-ranked files, symbol ranges,
repo map and verified pitfalls from graph, Git and history.

Deterministic and unpaged: written straight to stdout. Retrieval evidence only; callers decide how to use it.
"""
import collections
import json
import math
import os
import re
import sys
from pathlib import Path, PurePosixPath

from ..graph import queries as graph_queries
from ..graph.queries import impact
from . import context_evidence as evidence

SCHEMA_VERSION = 1
HEX_SHA = re.compile(r"^[0-9a-f]{7,40}$")
MAX_PITFALLS, MAX_FILES = 2, 16
# Files above SLICE_BYTES are emitted as symbol-centered line ranges, never whole.
SLICE_BYTES, SLICE_PAD, SLICE_GAP, SLICE_LINES, FILE_SLICE_LINES, MAX_SLICES, HEADER_LINES = 14_000, 20, 10, 90, 180, 3, 100
READ_BUDGET = 48_000  # default --max-read-bytes
MAX_RANKED, MAX_MAP_LINES, MAX_MAP_SYMBOLS, MAX_TREE_PATHS = 10, 12, 6, 6
STOPWORDS = frozenset(
    "the and for with from into that this when then than make sure fix fixed fixes add use not are its need needs "
    "want wants issue issues two one three should would could just only also any all some every our your their there "
    "here what which while about after before does doesn appear appears working work works currently current like "
    "same remain remains please can will have has had get got being been was were change changes file files code "
    "test tests simplify everything else instead still never always".split())
CAMEL_A, CAMEL_B, WORD = re.compile(r"([a-z0-9])([A-Z])"), re.compile(r"([A-Z]+)([A-Z][a-z])"), re.compile(r"[a-z0-9]{3,}")


def line(text, limit=280):
    return " ".join(str(text or "").split())[:limit]


def repo_info(resolver, root):
    """Optional `repo` provenance; an unborn HEAD omits `head`."""
    git_root = resolver.repo(root)
    if not git_root:
        return None
    info = {"root": git_root}
    head = (resolver.run(git_root, "rev-parse", "--verify", "HEAD") or "").strip().lower()
    if HEX_SHA.fullmatch(head):
        info["head"] = head
    branch = (resolver.run(git_root, "rev-parse", "--abbrev-ref", "HEAD") or "").strip()
    if branch:
        info["branch"] = branch
    status = resolver.run(git_root, "status", "--porcelain")
    if status is not None:
        info["dirty"] = bool(status.strip())
    return info


def detect_baseline(root):
    """Best-effort test command from root manifests, else None."""
    base = Path(root)
    try:
        test = json.loads((base / "package.json").read_text(encoding="utf-8")).get("scripts", {}).get("test")
        if isinstance(test, str) and test.strip() and "no test specified" not in test:
            return "npm test"
    except (OSError, ValueError, AttributeError):
        pass
    for marker, command in (("Cargo.toml", "cargo test"), ("go.mod", "go test ./..."),
                            ("pyproject.toml", "pytest -q"), ("pytest.ini", "pytest -q")):
        if (base / marker).is_file():
            return command
    return None


def impact_rows(graph, targets):
    """1-hop impact rows for resolvable targets ([] when none resolve)."""
    resolvable = [t for t in targets if len(graph.resolve(t)) == 1]
    if not resolvable:
        return []
    try:
        return impact(graph, resolvable, depth=1)["results"]
    except (ValueError, KeyError):
        return []


def impact_paths(rows, max_tests=None):
    """Tests (first `max_tests`), direct consumers/cross-domain siblings, then 1-hop deps."""
    tests = [r["test"].get("path") for r in rows if r.get("kind") == "verification" and isinstance(r.get("test"), dict)]
    consumers = [r.get("path") for r in rows if (r.get("role") == "possible_consumer" and r.get("reach") == "direct")
                 or r.get("kind") == "cross_cutting_sibling"]
    deps = [r.get("path") for r in rows if r.get("role") == "dependency_context"]
    return list(dict.fromkeys(tests))[:max_tests] + consumers + deps


def prior_paths(rows):
    """Current names of paths touched by ranked prior-work commits; deleted paths are skipped."""
    for row in rows:
        if row.get("section") != "prior_work":
            continue
        for raw in row.get("paths") or ():
            if " -> gone" not in raw:
                yield raw.split(" -> ")[-1]


def tokens(text):
    """CamelCase / snake / kebab / dotted text -> lowercase word tokens (>= 3 chars)."""
    return WORD.findall(CAMEL_A.sub(r"\1 \2", CAMEL_B.sub(r"\1 \2", str(text or ""))).lower())


def goal_terms(goal):
    return list(dict.fromkeys(t for t in tokens(goal) if t not in STOPWORDS))


def term_hit(term, words):
    """Exact, or shared >= 4-char prefix either way ('default' ~ 'defaults', 'config' ~ 'configure')."""
    return term in words or (len(term) >= 4 and any(
        len(w) >= 4 and (w.startswith(term) or term.startswith(w)) for w in words))


def symbol_index(graph):
    """{path: [symbol rows sorted by line]} from graph symbol nodes (needs a parser for the language)."""
    out = collections.defaultdict(list)
    for node in (graph.body.get("nodes") or ()) if graph else ():
        if node.get("kind") == "symbol" and node.get("path"):
            line_no = int(node.get("line") or 1)
            out[node["path"]].append({"qualname": node.get("qualname") or node.get("name") or "",
                                      "name": node.get("name") or "", "kind": node.get("symbol_kind") or "",
                                      "line": line_no, "end_line": max(line_no, int(node.get("end_line") or line_no)),
                                      "top": "." not in (node.get("qualname") or "")})
    for rows in out.values():
        rows.sort(key=lambda r: (r["line"], -r["end_line"]))
    return out


def rank_goal_files(root, graph, goal, symbols, exclude=()):
    """Files ranked by IDF-weighted goal terms hit in path segments and declared symbols.

    Returns (ranked paths, {path: [(weight, symbol)]}). A term found in most files ('agent' in an agent
    extension) counts little; tests are damped; files over SLICE_BYTES are damped logarithmically so a large
    orchestrator matching many words does not outrank focused modules.
    """
    terms = goal_terms(goal)
    if not graph or not terms:
        return [], {}
    files = {p: n for p, n in graph.files.items()
             if not n.get("generated") and n.get("state") == "read" and str(n.get("parse_state") or "").startswith("parsed")}
    views = {}
    for path in files:
        pure = PurePosixPath(path)
        views[path] = (set(tokens(pure.stem)), set(tokens("/".join(pure.parts[:-1]))),
                       [(set(tokens(s["qualname"])), s) for s in symbols.get(path, ())])
    total = max(2, len(files))
    weight = {}
    for term in terms:
        df = sum(1 for stem, dirs, syms in views.values()
                 if term_hit(term, stem) or term_hit(term, dirs) or any(term_hit(term, w) for w, _ in syms))
        weight[term] = max(0.15, math.log(total / df) / math.log(total)) if df else 0.0
    base, scored, matched = Path(root), [], {}
    for path, node in files.items():
        stem, dirs, syms = views[path]
        path_hits, score = set(), 0.0
        for term in terms:
            if term_hit(term, stem):
                score += 4.0 * weight[term]
                path_hits.add(term)
            elif term_hit(term, dirs):
                score += 1.5 * weight[term]
                path_hits.add(term)
        sym_hits, rows = set(), []
        for words, sym in syms:
            hits = [t for t in terms if term_hit(t, words)]
            if hits:
                sym_hits.update(hits)
                rows.append((sum(weight[t] for t in hits), sym))
        if rows:
            matched[path] = rows
        score += 2.2 * sum(weight[t] for t in sym_hits - path_hits)
        score += 0.6 * sum(weight[t] for t in sym_hits & path_hits) + min(1.0, 0.1 * len(rows))
        if score <= 0 or path in exclude:  # explicit targets keep their symbol matches (for slicing), not a rank
            continue
        if node.get("is_test"):
            score *= 0.35
        try:
            size = (base / path).stat().st_size
        except OSError:
            continue
        if size > SLICE_BYTES:
            score /= 1.0 + 0.35 * math.log2(size / SLICE_BYTES)
        scored.append((-score, size, path))
    scored.sort()
    if os.environ.get("REMEMBER_DEBUG_RANK"):
        print(json.dumps({"weights": {t: round(w, 2) for t, w in weight.items()},
                          "ranked": [[p, round(-s, 2)] for s, _, p in scored[:20]]}), file=sys.stderr)
    return [row[2] for row in scored[:MAX_RANKED]], matched


def innermost(rows):
    """Drop a matched container (> 40 lines) when a narrower matched symbol sits inside it."""
    keep = []
    for hits, sym in rows:
        span = sym["end_line"] - sym["line"]
        if span > 40 and any(o is not sym and o["line"] >= sym["line"] and o["end_line"] <= sym["end_line"]
                             and o["end_line"] - o["line"] < span for _, o in rows):
            continue
        keep.append((hits, sym))
    return keep


def slice_file(root, path, rows):
    """<= MAX_SLICES symbol-centered line ranges for a large file; a header read when nothing matched."""
    try:
        total = len((Path(root) / path).read_text(encoding="utf-8", errors="replace").splitlines())
    except OSError:
        return []
    if not total:
        return []
    windows = []
    for hits, sym in sorted(innermost(rows or ()), key=lambda r: (-r[0], r[1]["line"]))[:MAX_SLICES * 2]:
        start = max(1, sym["line"] - SLICE_PAD)
        windows.append([start, min(total, sym["end_line"] + SLICE_PAD, start + SLICE_LINES - 1), [sym["qualname"]]])
    if not windows:
        return [{"path": path, "offset": 1, "limit": min(HEADER_LINES, total)}]
    windows.sort()
    merged = []
    for start, end, names in windows:
        last = merged[-1] if merged else None
        if last and start <= last[1] + SLICE_GAP and max(end, last[1]) - last[0] < SLICE_LINES:
            last[1] = max(last[1], end)
            last[2] += [n for n in names if n not in last[2]]
        else:
            merged.append([start, end, names])
    out, budget = [], FILE_SLICE_LINES
    for start, end, names in merged[:MAX_SLICES]:
        if budget <= 0:
            break
        limit = min(end - start + 1, budget)
        out.append({"path": path, "offset": start, "limit": limit, "symbols": names[:4]})
        budget -= limit
    return out


def slice_bytes_of(lines, spec):
    start = spec["offset"] - 1
    return len("\n".join(lines[start:start + spec["limit"]]).encode("utf-8"))


def file_entries(root, paths, matched, reasons, slice_bytes=SLICE_BYTES, budget=READ_BUDGET):
    """Ordered live paths -> uniform `files[]` entries packed into `budget` bytes.

    Whole files up to `slice_bytes`; larger files carry symbol-centered `ranges`. What does not fit is
    returned as `overflow` (for the repo map) rather than emitted. Returns (entries, sliced, overflow, used).
    """
    entries, sliced, overflow, used, base = [], [], [], 0, Path(root)
    for path in paths:
        try:
            size = (base / path).stat().st_size
        except OSError:
            continue
        entry = {"path": path, "reason": reasons.get(path, "ranked"), "bytes": size}
        if size <= slice_bytes:
            if used + size <= budget:
                entries.append(entry)
                used += size
            else:
                overflow.append(path)
            continue
        try:
            lines = (base / path).read_text(encoding="utf-8", errors="replace").split("\n")
        except OSError:
            continue
        ranges = []
        for part in slice_file(root, path, matched.get(path)):
            cost = slice_bytes_of(lines, part)
            if used + cost <= budget:
                ranges.append({k: v for k, v in part.items() if k != "path"})
                used += cost
        if ranges:
            entries.append({**entry, "ranges": ranges})
            sliced.append(path)
        else:
            overflow.append(path)
    return entries, sliced, overflow, used


def repo_map(graph, selected, sliced, overflow, ranked, matched, symbols):
    """`repo_map`: top-level dirs for `git ls-files`, plus line-indexed symbols for sliced files and
    for relevant files that did not fit the read budget (never for weak matches elsewhere)."""
    dirs = []
    for path in [*selected, *ranked]:
        parts = PurePosixPath(path).parts
        if len(parts) > 1 and parts[0] not in dirs:
            dirs.append(parts[0])
    if len(dirs) < 2 and graph:
        counts = collections.Counter(PurePosixPath(p).parts[0] for p, n in graph.files.items()
                                     if len(PurePosixPath(p).parts) > 1 and not n.get("generated"))
        dirs += [d for d, _ in counts.most_common(MAX_TREE_PATHS) if d not in dirs]
    whole = set(selected) - set(sliced)
    lines = []
    for path in dict.fromkeys([*sliced, *overflow, *ranked]):
        if path in whole or len(lines) >= MAX_MAP_LINES or not symbols.get(path):
            continue
        # Sliced files get a wider outline that prefers siblings of matched members (Conversation.configure ->
        # Conversation.flush/run), so the worker has line numbers for the code just outside its slices.
        cap = 2 * MAX_MAP_SYMBOLS if path in sliced else MAX_MAP_SYMBOLS
        hits = [s for _, s in sorted(matched.get(path, ()), key=lambda r: -r[0])]
        owners = {s["qualname"].rsplit(".", 1)[0] for s in hits if "." in s["qualname"]}
        siblings = sorted((s for s in symbols[path] if path in sliced and s["qualname"].rsplit(".", 1)[0] in owners
                           and s["end_line"] > s["line"]),
                          key=lambda s: min(abs(s["line"] - h["line"]) for h in hits))
        picked = {}
        for sym in [*hits, *siblings, *(s for s in symbols[path] if s["top"])]:
            if len(picked) >= cap:
                break
            picked.setdefault((sym["qualname"], sym["line"]), sym)
        rows = sorted(picked.values(), key=lambda s: s["line"])
        lines.append(f"{path}: " + ", ".join(f"{s['qualname']}({s['line']}-{s['end_line']})" for s in rows))
    out = {**({"tree_paths": dirs[:MAX_TREE_PATHS]} if dirs else {}), **({"symbols": lines} if lines else {})}
    return out or None


def live_files(root, queue):
    base, out = Path(root), []
    for raw in queue:
        path = str(raw or "").strip().removeprefix("./")
        if path and path not in out and (base / path).is_file():
            out.append(path)
            if len(out) >= MAX_FILES:
                break
    return out


def unchanged_since(resolver, root, paths, stamp):
    """Every path exists and Git records no commit touching them since `stamp`."""
    base = Path(root)
    if not paths or not stamp or not all((base / p).is_file() for p in paths):
        return False
    since = resolver.run(root, "log", "--oneline", f"--since={stamp}", "--", *paths)
    return since is not None and not since.strip()


def pitfalls(resolver, root, rows, plugin_leads=()):
    """Plugin pitfall leads, then assistant findings, whose paths still exist with no commits since."""
    out, seen = [], set()

    def add(text, paths, cite, stamp, source):
        if text in seen or len(out) >= MAX_PITFALLS:
            return
        seen.add(text)
        out.append({"text": text, "paths": paths, **({"cite": cite} if cite else {}), "timestamp": stamp,
                    "source": source, "verified": True})

    for lead in plugin_leads or ():
        if lead.get("category") != "pitfall" or lead.get("status", "active") != "active":
            continue
        text = line(lead.get("text"))
        paths = paths_of(lead.get("paths"))
        stamp = lead.get("timestamp")
        if len(text) >= 10 and unchanged_since(resolver, root, paths, stamp):
            add(text, paths, lead.get("cite"), stamp, f"plugin:{lead.get('plugin') or 'plugin'}")
    for row in rows:
        if (row.get("section") != "lead" or row.get("active_context")
                or "assistant_finding" not in (row.get("kinds") or ())):
            continue
        stamp = row.get("timestamp")
        paths = [p for p in row.get("matched") or () if isinstance(p, str) and ("/" in p or "." in p)]
        text = line(row.get("excerpt"))
        if len(text) >= 20 and unchanged_since(resolver, root, paths, stamp):
            add(text, paths, row.get("ref") if isinstance(row.get("ref"), str) else None, stamp, "session")
    return out


def paths_of(values):
    return list(dict.fromkeys(p.strip().removeprefix("./") for p in values or () if isinstance(p, str) and p.strip()))


def build(args, store, resolver, history):
    """ContextPacket v1 dict. `history()` returns {rows, plugin_leads, signals, lead_files, document}; it may
    raise ValueError (no usable goal)."""
    goal = " ".join(args.goal or ()).strip()
    if not goal:
        raise ValueError("context requires GOAL words")
    root = store.root
    targets = paths_of(args.path)
    found, ran = {}, False
    if not args.no_sessions:
        try:
            found, ran = history(), True
        except ValueError:  # generic goal words or no recordings: graph and targets still apply
            pass
    rows, plugin_leads, signals = found.get("rows", []), found.get("plugin_leads", []), found.get("signals", {})
    try:
        graph = graph_queries.get_graph(store, args)
    except (ValueError, OSError):
        graph = None
    repo = repo_info(resolver, root)
    signal_paths = paths_of((signals or {}).get("paths"))
    symbols = symbol_index(graph)
    ranked, matched = rank_goal_files(root, graph, goal, symbols, exclude=targets)
    seeds = list(dict.fromkeys([*targets, *ranked[:3]]))
    affected = impact_rows(graph, seeds) if graph and seeds else []
    impacted = impact_paths(affected, None if targets else 3)
    reasons = {}
    for reason, group in (("target", targets), ("ranked", ranked), ("signal", signal_paths),
                          ("impact", impacted), ("prior_work", list(prior_paths(rows)))):
        for path in paths_of(group):
            reasons.setdefault(path, reason)
    paths = live_files(root, list(reasons))
    single = args.max_single_file_bytes or SLICE_BYTES
    budget = args.max_read_bytes or READ_BUDGET
    files, sliced, overflow, used = file_entries(root, paths, matched, reasons, single, budget)
    read = [p for p in paths if p not in overflow]
    rmap = None if args.no_repo_map else repo_map(graph, read, sliced, overflow, ranked, matched, symbols)
    test_cmd = None if args.no_test_cmd else (args.test_cmd or detect_baseline(root))
    doc = {"schema_version": SCHEMA_VERSION, "query": {"goal": goal, "paths": targets},
           **({"repo": repo} if repo else {}), "files": files, **({"repo_map": rmap} if rmap else {})}
    backing = []
    if args.include_pitfalls and repo:
        doc["pitfalls"] = pitfalls(resolver, repo["root"], rows, plugin_leads)
        backing += [r.get("id") for r in rows if r.get("ref") in {p.get("cite") for p in doc["pitfalls"]}]
    if args.include_invariants:
        doc["invariants"], invariant_leads = evidence.invariants(rows, plugin_leads)
        backing += invariant_leads
    targets_tested = evidence.verification_targets(graph, affected)
    if targets_tested:
        doc["verification_targets"] = targets_tested
    recordings = evidence.prior_recordings(backing, found.get("lead_files") or {})
    if recordings:
        doc["prior_recordings"] = recordings
    if test_cmd:
        doc["test_cmd"] = test_cmd
    doc["budget"] = {"max_read_bytes": budget, "max_single_file_bytes": single, "used_bytes": used}
    doc["coverage"] = evidence.coverage(graph, ran, found.get("document"))
    return doc
