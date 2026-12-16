"""Static codebase scanner (facts/2) with optional remember graph bridge.
Emits layer LoC, blob hashes, top-level symbols, import graph, blast radius,
exclusive footprint, 90d git churn, test mapping, reference files, and
provenance. Falls back to lightweight regex resolvers when remember is absent.
"""
from __future__ import annotations
import argparse
import hashlib
import json
import math
import os
import posixpath
import re
import subprocess
import sys
from collections import deque
from datetime import datetime, timezone
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from import_resolvers import detect_project_meta, resolve_imports, stem_of  # noqa: E402
from remember_bridge import RememberBridge  # noqa: E402
from remember_graph import _git_head_sha, query_remember_graph  # noqa: E402
_UNSET = object()
SKIP_DIRS = {".git", "node_modules", "dist", "build", "coverage", ".agents", "__pycache__", ".venv", "venv", "target", "vendor", "results"}
CODE_EXTS = {".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs", ".py", ".rs"}
TOOLING_PREFIXES = ("scripts/", "evals/", "bench/", "benchmarks/", "tools/")
TEST_RE = re.compile(
    r"(\.(test|spec|fixture)\.[cm]?[jt]sx?$)|((^|/)test_[^/]+\.py$)|"
    r"(_test\.(py|rs)$)|((^|/)(tests?|__tests__)/)"
)
TEST_HELPER_RE = re.compile(r"(^|/)(_?helpers?|conftest|fixtures?)\.[a-z]+$", re.I)
REF_CONFIG_NAMES = {"package.json", "cargo.toml", "pyproject.toml", "tsconfig.json", "settings.json", "mise.toml", "ruff.toml", "makefile", "dockerfile", "codeowners"}
REF_DOC_NAMES = {"readme.md", "skill.md", "agents.md"}
LOCK_SKIP = {"package-lock.json", "cargo.lock", "mise.lock", "uv.lock", "pnpm-lock.yaml", "yarn.lock"}
ASSET_EXTS = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".ico", ".svg", ".pdf", ".woff", ".woff2", ".ttf", ".zip", ".gz", ".tar"}
def _ext(rel):
    return posixpath.splitext(rel)[1]
def git_blob_sha(data):
    return hashlib.sha1(f"blob {len(data)}\0".encode("ascii") + data).hexdigest()
def git_out(root, *args):
    try:
        proc = subprocess.run(
            ["git", "--no-optional-locks", "-C", str(root), *args],
            capture_output=True, text=True, timeout=15, check=False,
        )
        return proc.stdout if proc.returncode == 0 else None
    except (OSError, subprocess.TimeoutExpired):
        return None
def walk(root, rel="", out=None):
    if out is None:
        out = []
    base = Path(root) / rel if rel else Path(root)
    try:
        entries = sorted(base.iterdir(), key=lambda p: p.name)
    except OSError:
        return out
    for entry in entries:
        if entry.name in SKIP_DIRS:
            continue
        child = f"{rel}/{entry.name}" if rel else entry.name
        if child == "docs/report.html" or child == "docs/report-data":
            continue
        try:
            if entry.is_dir():
                walk(root, child, out)
            elif entry.is_file():
                out.append(posixpath.normpath(child.replace("\\", "/")))
        except OSError:
            continue
    return out
def classify_layer(rel, promote_tooling=False):
    ext = _ext(rel).lower()
    if ext in CODE_EXTS and TEST_RE.search(rel):
        return "tests"
    if ext in CODE_EXTS and any(rel.startswith(p) for p in TOOLING_PREFIXES):
        return "product" if promote_tooling else "tooling"
    if ext in CODE_EXTS:
        in_src = (
            rel.startswith("src/") or rel.startswith("lib/") or rel.startswith("app/")
            or re.match(r"^crates/[^/]+/src/", rel)
            or re.match(r"^packages/[^/]+/src/", rel)
        )
        if in_src:
            return "product"
        if ext == ".py" and not re.match(r"^(setup|conftest)\.py$", posixpath.basename(rel)):
            return "product"
    if rel.startswith("schemas/") or rel.endswith(".schema.json"):
        return "schemas"
    if ext == ".md":
        return "docs"
    return "config"
def classify_reference_file(rel):
    low = rel.lower()
    name = posixpath.basename(low)
    ext = posixpath.splitext(name)[1]
    if name in LOCK_SKIP or name.startswith(".env") or low.startswith("tests/fixtures/"):
        return None
    if low.startswith("docs/report-data/") or low == "docs/report.html":
        return None
    if name in ("changelog.md",) or name.startswith("license") or ext in ASSET_EXTS:
        return None
    if low.startswith("schemas/") or low.endswith(".schema.json"):
        if low.startswith("tests/fixtures/"):
            return None
        return ("schemas", "schema")
    if (name in REF_CONFIG_NAMES
            or low in (".agents/foundation.json", ".github/codeowners")
            or (low.startswith(".github/workflows/") and low.endswith((".yml", ".yaml")))):
        return ("config", "config")
    if name in REF_DOC_NAMES or (low.startswith("references/") and low.endswith(".md")):
        return ("docs", "doc")
    return None
def count_loc(text, ext):
    lines = text.splitlines()
    comment = "#" if ext == ".py" else "//"
    eff = sum(1 for ln in lines if ln.strip() and not ln.strip().startswith(comment))
    return {"lines": len(lines) or (1 if text else 0), "effectiveLoc": eff}
def read_git_churn(root, days):
    out = git_out(root, "log", f"--since={days} days ago", "--name-only", "--pretty=format:")
    counts = {}
    for raw in (out or "").splitlines():
        path = raw.strip().replace("\\", "/")
        if path:
            counts[path] = counts.get(path, 0) + 1
    return counts
def bfs(starts, adj, blocked=None):
    seen = set()
    queue = deque()
    for s in starts:
        if s == blocked or s in seen:
            continue
        seen.add(s)
        queue.append(s)
    while queue:
        cur = queue.popleft()
        for nxt in adj.get(cur, []) or []:
            if nxt == blocked or nxt in seen:
                continue
            seen.add(nxt)
            queue.append(nxt)
    return seen
def extract_manifest_deps_text(path, text):
    deps = set()
    name = posixpath.basename(path)
    if name == "package.json":
        try:
            pkg = json.loads(text)
            for grp in ("dependencies", "peerDependencies"):
                deps.update((pkg.get(grp) or {}).keys())
        except ValueError:
            pass
    elif name == "Cargo.toml":
        in_deps = False
        for raw in text.splitlines():
            line = raw.split("#", 1)[0].strip()
            if line.startswith("["):
                in_deps = line in ("[dependencies]", "[workspace.dependencies]")
            elif in_deps and "=" in line:
                deps.add(line.split("=", 1)[0].strip())
    elif name == "pyproject.toml":
        for line in text.splitlines():
            if "=" in line and not line.strip().startswith("["):
                m = re.match(r"^\s*['\"]?([A-Za-z0-9_.-]+)", line)
                if m and not line.strip().startswith(("name", "version", "description")):
                    deps.add(m.group(1))
    return deps
def extract_symbols_fallback(rel, text):
    ext = _ext(rel).lower()
    out = []
    if ext == ".py":
        pat = re.compile(r"^(?:async\s+def|def|class)\s+([A-Za-z_]\w*)", re.M)
    elif ext == ".rs":
        pat = re.compile(
            r"^(?:pub(?:\([^)]*\))?\s+)?(?:async\s+)?(fn|struct|enum|trait)\s+([A-Za-z_]\w*)",
            re.M,
        )
    else:
        pat = re.compile(
            r"^(?:export\s+)?(?:default\s+)?(?:async\s+)?(function|class)\s+([A-Za-z_]\w*)",
            re.M,
        )
    for m in pat.finditer(text):
        line = text.count("\n", 0, m.start()) + 1
        if ext == ".py":
            head = m.group(0).lstrip()
            kind = "class" if head.startswith("class") else "function"
            name = m.group(1)
        else:
            kind, name = m.group(1), m.group(2)
        if name.startswith("_"):
            continue
        out.append({"name": name, "kind": kind, "line": line, "endLine": None})
        if len(out) >= 8:
            break
    return out
def scan_repo(root_dir, days=90, bridge=_UNSET, use_remember=True, remember_bin=None):
    root = Path(root_dir).resolve()
    all_files = sorted(walk(root))
    churn = read_git_churn(root, days)
    head_sha = _git_head_sha(root)
    if bridge is _UNSET:
        bridge = RememberBridge(root, remember_bin=remember_bin) if use_remember else None
    promote = not any(classify_layer(rel) == "product" for rel in all_files)
    layers, product_files, test_files, ref_files, file_stats = {}, [], [], [], {}
    for rel in all_files:
        try:
            raw = (root / rel).read_bytes()
        except OSError:
            continue
        if b"\0" in raw[:4096]:
            continue
        text = raw.decode("utf-8", "replace")
        ext = _ext(rel).lower()
        loc = count_loc(text, ext)
        layer = classify_layer(rel, promote)
        bucket = layers.setdefault(layer, {"files": 0, "lines": 0, "effectiveLoc": 0})
        bucket["files"] += 1
        bucket["lines"] += loc["lines"]
        bucket["effectiveLoc"] += loc["effectiveLoc"]
        sha = git_blob_sha(raw)
        if layer in ("product", "tests"):
            (product_files if layer == "product" else test_files).append(rel)
            file_stats[rel] = {
                "path": rel, "lines": loc["lines"], "effectiveLoc": loc["effectiveLoc"],
                "churn90d": churn.get(rel, 0), "blobSha": sha, "text": text,
            }
        else:
            ref_cls = classify_reference_file(rel)
            if ref_cls:
                ref_files.append({
                    "path": rel, "layer": ref_cls[0], "kind": ref_cls[1],
                    "lines": loc["lines"], "churn90d": churn.get(rel, 0),
                    "blobSha": sha, "referencedBy": [],
                })
    product_set, test_set = set(product_files), set(test_files)
    ref_by_path = {r["path"]: r for r in ref_files}
    meta = detect_project_meta(root, all_files, product_set)
    regex_edges = []
    for f in product_files:
        resolved = resolve_imports(f, file_stats[f]["text"], product_set, meta)
        for target in resolved["local"]:
            regex_edges.append({"from": f, "to": target, "kind": "IMPORTS"})
        meta["externalDeps"].update(resolved["external"])
    regex_edges = list({(e["from"], e["to"], e["kind"]): e for e in regex_edges}.values())
    regex_edges.sort(key=lambda e: (e["from"], e["to"]))
    graph = None
    if bridge is not None and getattr(bridge, "available", False):
        graph = query_remember_graph(bridge, product_set, test_set, set(ref_by_path))
    provenance = {
        "provider": "fallback_regex", "status": "partial", "headSha": head_sha,
        "snapshotId": None, "gapsCount": 0, "parsersUnavailable": [],
    }
    rem_test_targets = {}
    symbols_by_file = {f: [] for f in product_files}
    if graph is not None and (
        graph["edges"] or graph["symbols"] or graph["references"] or graph["testTargets"]
    ):
        edges = graph["edges"]
        rem_test_targets = graph["testTargets"]
        provenance.update(graph["extra"])
        for ref in graph["references"]:
            dst = ref.get("to")
            src = ref.get("from")
            if dst in ref_by_path and src and src not in ref_by_path[dst]["referencedBy"]:
                ref_by_path[dst]["referencedBy"].append(src)
        for sym in graph["symbols"]:
            p = sym.get("path")
            if p in symbols_by_file and len(symbols_by_file[p]) < 8:
                symbols_by_file[p].append({
                    "name": sym["name"], "kind": sym["kind"],
                    "line": sym["line"], "endLine": sym.get("endLine"),
                })
    else:
        edges = regex_edges
        if graph is None and bridge is not None:
            provenance["status"] = "partial"
    for f in product_files:
        if not symbols_by_file[f]:
            symbols_by_file[f] = extract_symbols_fallback(f, file_stats[f]["text"])
    edges.sort(key=lambda e: (e["from"], e["to"], e["kind"]))
    forward = {f: [] for f in product_files}
    reverse = {f: [] for f in product_files}
    edge_seen = set()
    for e in edges:
        key = (e["from"], e["to"], e["kind"])
        if key in edge_seen or e["from"] not in forward or e["to"] not in forward:
            continue
        edge_seen.add(key)
        if e["to"] not in forward[e["from"]]:
            forward[e["from"]].append(e["to"])
        if e["from"] not in reverse[e["to"]]:
            reverse[e["to"]].append(e["from"])
    product_by_stem = {}
    for p in product_files:
        product_by_stem.setdefault(stem_of(p), []).append(p)
    tests_by_product = {p: [] for p in product_files}
    tests = []
    for tf in test_files:
        s = file_stats[tf]
        is_helper = bool(TEST_HELPER_RE.search(tf))
        if is_helper:
            targets = []
        elif rem_test_targets.get(tf):
            targets = sorted(rem_test_targets[tf] & product_set)
        else:
            targets = resolve_imports(tf, s["text"], product_set, meta)["local"]
            if not targets and stem_of(tf) in product_by_stem:
                targets = list(product_by_stem[stem_of(tf)])
        t_stem = stem_of(tf)
        stem_hit = next((p for p in targets if stem_of(p) == t_stem), None)
        ordered = sorted(targets, key=lambda p: (len(reverse.get(p, [])), p))
        primary = stem_hit or (ordered[0] if ordered else None)
        for p in targets:
            if p in tests_by_product:
                tests_by_product[p].append(tf)
        tests.append({
            "path": tf, "lines": s["lines"], "effectiveLoc": s["effectiveLoc"],
            "isHelper": is_helper, "targets": targets, "primaryTarget": primary,
        })
    declared = set(meta["declaredEntries"])
    entries = sorted(declared | {f for f in product_files if not reverse.get(f)})
    total_product = max(1, len(product_files))
    baseline_reachable = bfs(entries, forward)
    files = []
    for f in product_files:
        s = file_stats[f]
        impacted = bfs([f], reverse)
        impacted.discard(f)
        blast_pct = round((len(impacted) / total_product) * 100)
        without_f = bfs(entries, forward, f)
        exclusive = sorted(x for x in baseline_reachable if x != f and x not in without_f)
        has_inline = _ext(f).lower() == ".rs" and bool(
            re.search(r"#\[\s*cfg\s*\(\s*test\s*\)\s*\]", s["text"])
        )
        files.append({
            "path": f, "lines": s["lines"], "effectiveLoc": s["effectiveLoc"],
            "churn90d": s["churn90d"], "blobSha": s["blobSha"],
            "symbols": symbols_by_file[f],
            "inDegree": len(reverse.get(f, [])), "outDegree": len(forward.get(f, [])),
            "blastCount": len(impacted), "blastPct": blast_pct,
            "affectedEntries": [e for e in entries if e == f or e in impacted],
            "exclusiveFiles": exclusive,
            "testFiles": sorted(tests_by_product.get(f, [])),
            "hasInlineTests": has_inline,
            "fragility": float(f"{blast_pct * math.log2(1 + s['churn90d']):.1f}"),
        })
    for rf in ref_files:
        rf["referencedBy"] = sorted(set(rf["referencedBy"]))
    total_lines = sum(layer["lines"] for layer in layers.values())
    return {
        "schema": "inspector.facts/2",
        "generatedAt": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "provenance": provenance,
        "repo": {
            "name": meta["name"], "version": meta["version"],
            "description": meta["description"] or "", "churnWindowDays": days,
        },
        "totals": {"files": len(all_files), "lines": total_lines, "layers": layers},
        "entries": entries,
        "externalDeps": sorted(meta["externalDeps"]),
        "files": files,
        "referenceFiles": ref_files,
        "edges": edges,
        "tests": tests,
    }
def strip_internal(facts):
    return {k: v for k, v in facts.items() if not str(k).startswith("_")}
def main(argv=None):
    parser = argparse.ArgumentParser(description="Scan a repo into facts/2 JSON")
    parser.add_argument("--root", default=".")
    parser.add_argument("--out")
    parser.add_argument("--days", type=int, default=90)
    parser.add_argument("--no-remember", action="store_true")
    parser.add_argument("--remember-bin")
    args = parser.parse_args(argv)
    facts = strip_internal(scan_repo(
        args.root, days=args.days, use_remember=not args.no_remember,
        remember_bin=args.remember_bin,
    ))
    text = json.dumps(facts, indent=2) + "\n"
    if args.out:
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out).write_text(text, encoding="utf-8")
        print(
            f"scanned {len(facts['files'])} product + {len(facts['tests'])} test files "
            f"({facts['totals']['lines']} lines) -> {args.out}",
            file=sys.stderr,
        )
    else:
        sys.stdout.write(text)
if __name__ == "__main__":
    main()
