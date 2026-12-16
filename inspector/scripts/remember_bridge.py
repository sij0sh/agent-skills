"""Read-only subprocess client for the sibling `remember` skill.

All calls use the native JSON envelope and never import remember internals.
Continuation pages are followed up to a hard cap. Failures degrade cleanly so
callers can stamp coverage as partial or fallback.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

PAGE_CAP = 8
DEFAULT_TIMEOUT = 40


def find_remember_bin(root, explicit=None):
    skill_dir = Path(__file__).resolve().parent.parent
    here = Path(__file__).resolve()
    candidates = [
        explicit,
        os.environ.get("REMEMBER_BIN"),
        here.parent.parent.parent / "remember" / "scripts" / "remember.py",
        skill_dir.parent / "remember" / "scripts" / "remember.py",
        Path.home() / ".agents" / "skills" / "remember" / "scripts" / "remember.py",
        Path.home() / ".claude" / "skills" / "remember" / "scripts" / "remember.py",
    ]
    for cand in candidates:
        if not cand:
            continue
        path = Path(cand).expanduser()
        if path.is_file():
            return str(path)
    return None


def discover_remember(explicit=None):
    found = find_remember_bin(Path.cwd(), explicit)
    return Path(found) if found else None


class RememberBridge:
    def __init__(self, root, remember_bin=None, timeout=DEFAULT_TIMEOUT):
        self.root = str(Path(root).resolve())
        self.bin_path = find_remember_bin(self.root, remember_bin)
        self.script = Path(self.bin_path) if self.bin_path else None
        self.timeout = timeout
        self.notes = []
        self.partial = False
        self.available = bool(self.bin_path)
        if not self.available:
            self.notes.append("remember not found; using regex fallback")

    def _note(self, text):
        text = " ".join(str(text).split())[:240]
        if text and text not in self.notes:
            self.notes.append(text)

    def _invoke(self, args, max_bytes, timeout):
        cmd = [
            sys.executable, self.bin_path, *args,
            "--repo", self.root, "--format", "json", "--max-bytes", str(max_bytes),
        ]
        try:
            proc = subprocess.run(
                cmd, cwd=self.root, capture_output=True, text=True,
                timeout=timeout or self.timeout, check=False,
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            self.partial = True
            self._note(f"remember {args[0] if args else 'call'} failed: {exc}")
            return None
        if proc.returncode != 0:
            self.partial = True
            detail = (proc.stderr or proc.stdout or "").strip().splitlines()
            msg = detail[-1] if detail else f"exit {proc.returncode}"
            self._note(f"remember {args[0] if args else 'call'} failed: {msg}")
            return None
        try:
            data = json.loads(proc.stdout)
        except (ValueError, TypeError):
            self.partial = True
            self._note("remember returned non-JSON output")
            return None
        if data.get("schema_version") != 2:
            self.partial = True
            self._note("remember envelope schema_version is not 2")
            return None
        return data

    def call(self, args, include_current=False, max_bytes=524288, timeout=None):
        """Run one command, following delivery continuations up to PAGE_CAP."""
        if not self.available:
            return None
        base_args = list(args)
        if include_current:
            base_args.append("--include-current")
        first = self._invoke(base_args, max_bytes, timeout)
        if first is None:
            return None
        statuses = [first.get("status")]
        results = list(first.get("results") or [])
        coverage = first.get("coverage") or {}
        page = first
        pages = 0
        while page and not (page.get("delivery") or {}).get("complete", True):
            nxt = None
            for item in page.get("next") or []:
                if item.get("effect") == "delivery" and item.get("ref"):
                    nxt = item["ref"]
                    break
            if not nxt or pages >= PAGE_CAP:
                if nxt and pages >= PAGE_CAP:
                    self._note("remember continuation page cap reached")
                break
            pages += 1
            page = self._invoke(["show", nxt], max_bytes, timeout)
            if page is None:
                break
            statuses.append(page.get("status"))
            results.extend(page.get("results") or [])
        status = "ok"
        if any(s == "error" for s in statuses):
            status = "error"
        elif any(s == "partial" for s in statuses):
            status = "partial"
            self.partial = True
            self._note("remember returned partial coverage")
        return {
            "status": status,
            "results": results,
            "coverage": coverage,
            "raw": first,
        }

    def describe(self, max_bytes=1048576):
        return self.call(["describe"], max_bytes=max_bytes)

    def query(self, sql, params=None, include_current=False, max_bytes=1048576,
              timeout=None, limit=None):
        args = ["query", sql]
        if limit:
            args.extend(["--limit", str(limit)])
        for key, value in (params or {}).items():
            args.extend(["--param", f"{key}={value}"])
        return self.call(args, include_current=include_current, max_bytes=max_bytes,
                         timeout=timeout)

    def query_preset(self, name, include_current=False, max_bytes=524288):
        return self.call(["query", "--preset", name], include_current=include_current,
                         max_bytes=max_bytes)

    def trace(self, rev, include_current=True, max_bytes=262144):
        return self.call(["trace", rev], include_current=include_current,
                         max_bytes=max_bytes)

    def inspect(self, paths, intent="change", include_current=True,
                changed=False, max_bytes=262144):
        paths = [p for p in paths if p]
        args = ["inspect"]
        if paths:
            args.append(paths[0])
            for p in paths[1:]:
                args.extend(["--path", p])
        if changed:
            args.append("--changed")
        args.extend(["--intent", intent])
        return self.call(args, include_current=include_current, max_bytes=max_bytes)

    def signals(self, path, include_current=True, max_bytes=262144):
        return self.call(["signals", path], include_current=include_current,
                         max_bytes=max_bytes)

    # Compatibility helpers mirroring the appendix bridge surface.
    def _exec(self, argv):
        return self._invoke(list(argv), 524288, None)
    def paged(self, argv, max_bytes=524288):
        payload = self.call(list(argv), max_bytes=max_bytes)
        if payload is None:
            return None
        return payload.get("results", []), payload.get("raw") or {}
    def graph_snapshot(self):
        if not self.available:
            return None
        desc = self.describe()
        rows = results_of(desc)
        tables = {r.get("name") or r.get("table") for r in rows if isinstance(r, dict)}
        if not desc or desc.get("status") == "error" or not {"nodes", "edges"} <= tables:
            self._note("remember graph tables unavailable")
            return None
        edge_sql = ("SELECT s.path AS src, t.path AS dst, e.predicate AS pred FROM edges e "
                    "JOIN nodes s ON s.id = e.src JOIN nodes t ON t.id = e.dst "
                    "WHERE e.predicate IN ('IMPORTS','CALLS_STATIC','TESTS','REFERENCES') "
                    "AND s.path IS NOT NULL AND t.path IS NOT NULL")
        edges_payload = self.query(edge_sql)
        if edges_payload is None:
            return None
        sym_payload = self.query(
            "SELECT path, name, kind, line, end_line FROM nodes "
            "WHERE kind IN ('function','class','struct','trait','interface','method') "
            "AND path IS NOT NULL ORDER BY path, line")
        syms = results_of(sym_payload)
        gaps_count, parsers_unavail = 0, []
        if "gaps" in tables:
            gaps_payload = self.query("SELECT kind, count(*) AS n FROM gaps GROUP BY kind")
            for row in results_of(gaps_payload):
                gaps_count += int(row.get("n") or 0)
                if row.get("kind") == "parser_unavailable":
                    parsers_unavail.append("parser_unavailable")
        snap = (edges_payload.get("raw") or {}).get("scope") or {}
        return {"edges": results_of(edges_payload), "symbols": syms,
                "gaps_count": gaps_count, "parsers_unavailable": parsers_unavail,
                "snapshot_id": snap.get("snapshot") if isinstance(snap, dict) else None,
                "status": "partial" if self.partial else "ok"}

    def trace_commit(self, rev):
        return results_of(self.trace(rev, include_current=True))

    def inspect_paths(self, paths):
        return results_of(self.inspect(list(paths or []), include_current=True))

    def signals_for(self, path):
        return results_of(self.signals(path, include_current=True))

    def preset(self, name):
        return results_of(self.query_preset(name, include_current=True))

    def session_digest_for_rev(self, rev):
        sql = ("SELECT session, user_prompts, commit_shas, files_modified "
               "FROM session_digests WHERE commit_shas LIKE :sha")
        return results_of(self.query(sql, {"sha": f"%{rev[:12]}%"}, limit=10,
                                      include_current=True))

    def revisions_for_session(self):
        sql = ("SELECT relation, strength, matched, evidence_refs, response "
               "FROM episode_links WHERE relation IN "
               "('possible_revision','proposal_response')")
        return results_of(self.query(sql, limit=50, include_current=True))


def results_of(payload):
    if not payload:
        return []
    return list(payload.get("results") or [])


def coverage_graph(payload):
    if not payload:
        return {}
    cov = payload.get("coverage") or {}
    graph = cov.get("graph") if isinstance(cov, dict) else None
    return graph if isinstance(graph, dict) else {}
