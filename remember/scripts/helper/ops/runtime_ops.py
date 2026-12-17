"""Activity, trace, signals, investigate, and show operations for ``Runtime``."""
import argparse
import re
from dataclasses import dataclass

from ..core import continuations
from ..core.budget import POLICIES
from ..core.util import digest
from ..facts import slice_index
from ..git import file_history as git_file_history
from ..graph import queries as graph_queries
from ..query.providers import Providers
from . import activity, commit_rank, graph_cli, investigate, session_show, signals, target_history, trace


@dataclass(frozen=True)
class Request:
    args: argparse.Namespace
    argv: tuple
    expected_signature: str | None = None


@dataclass
class Result:
    document: dict
    signature: str | None = None
    argv: list | None = None


def _counts(rows, field):
    out = {}
    for row in rows:
        out[row.get(field)] = out.get(row.get(field), 0) + 1
    return dict(sorted(out.items(), key=lambda kv: str(kv[0])))


class RuntimeOpsMixin:
    """``activity``, ``trace``, ``signals``, ``investigate``, and ``show`` methods for ``Runtime``."""

    def signals_ref(self, path):
        """Executable `signals PATH` expansion carrying this request's recording scope (D72)."""
        argv = ['signals', path, '--repo', self.store.root, '--cache', str(self.store.path.parent)]
        for name in ('recordings', 'project_root', 'exclude_session'):
            for value in getattr(self.args, name, None) or ():
                argv += ['--' + name.replace('_', '-'), value]
        return continuations.encode(argv, None, f"Recorded signals for {path}", "expansion")

    def target_operations(self, deadline, operation, scheduled=False):
        """Shared activity/signals target selection: (candidates Result, None) or (None, context)."""
        args = self.args
        target = args.target
        path = qualname = snapshot = None
        candidates = []
        if "::" in target or target.startswith(("snapshot:", "node:")):
            resolved, graph = target_history.resolve(
                args, self.store, lambda store, options, pin=None: graph_queries.get_graph(store, options, pin))
            if resolved.get("resolution") in ("ambiguous", "unresolved"):
                candidates = resolved.get("candidates") or []
                reason = resolved.get("resolution")
                return Result({"operation": operation, "status": "partial", "results": candidates,
                               "coverage": {"target": {"complete": False, "reason": reason,
                                                       "candidates": len(candidates)}},
                               "next": [{"purpose": f"Choose one candidate ref, then run {operation} on it"}] if candidates
                               else [{"purpose": "Use map or find to locate the target"}]},
                              digest(candidates), self.base_argv()), None
            if resolved.get("kind") not in ("file", "symbol"):
                raise ValueError(f"{operation} requires a file or symbol target")
            path, qualname = resolved["path"], resolved.get("qualname")
            snapshot = resolved.get("snapshot") or (graph.snapshot if graph else None)
            if snapshot:
                args.snapshot = snapshot
        else:
            path = target_history.relative(target)
        providers = Providers(args, self.store, deadline)
        if getattr(args, "max_scan_bytes", 64 * 1024 * 1024) >= 10_000:
            try:
                target_aliases = {path}
                git_root = providers.resolver.repo(self.store.root)
                if git_root:
                    _, changes, _ = git_file_history.history(providers.resolver, git_root, args.max_commits, follow=path)
                    for ch in changes:
                        for name in (ch.get("old_path"), ch.get("new_path"), ch.get("path")):
                            if name:
                                target_aliases.add(name)
                matched_recs, _ = slice_index.recordings_for_target(args, providers, deadline, sorted(target_aliases))
                if matched_recs:
                    if scheduled:
                        providers.scheduled_hits = {rec: 10 for rec in matched_recs}
                    else:
                        providers.recording_files = matched_recs[:args.max_recordings]
                        providers._target_omitted = max(0, len(matched_recs) - args.max_recordings)
            except (OSError, ValueError):
                pass
        providers.scheduled = scheduled
        providers.load({"operations", "commit_links"})
        if getattr(providers, "_target_omitted", 0) > 0:
            rec_cov = providers.coverage.get("recordings", {})
            rec_cov["complete"] = False
            rec_cov.setdefault("incomplete_reasons", []).append("scan_limit")
            rec_cov["files_omitted_limit"] = providers._target_omitted
        operations = providers.tables.get("operations", [])
        witnesses = providers.tables.get("commit_links", [])
        symbol_events = None
        if qualname:
            providers.load({"edit_symbols"})
            symbol_events = {(row.get("recording_id"), row.get("event_id"))
                             for row in providers.tables.get("edit_symbols", [])
                             if row.get("path") == path and row.get("qualname") == qualname}
        by_operation, by_event = {}, {}
        for witness in witnesses:
            by_operation.setdefault(witness.get("operation_id"), []).append(witness)
            by_event.setdefault((witness.get("recording_id"), witness.get("event_id")), []).append(witness)
        selected = []
        for row in operations:
            if providers.repo_path(row) != path:
                continue
            if symbol_events is not None:
                touched = {(row.get("recording_id"), row.get("call_event_id")),
                           (row.get("recording_id"), row.get("result_event_id"))}
                if not any(event in symbol_events for event in touched if event[1]):
                    continue
            found = list(by_operation.get(row.get("operation_id"), []))
            for name in ("call_event_id", "result_event_id"):
                found += by_event.get((row.get("recording_id"), row.get(name)), [])
            unique = {}
            for witness in found:
                unique[witness.get("witness_id")] = witness
            selected.append({**row, "commit_witnesses": [
                {name: w.get(name) for name in ("witness_id", "sha", "recorded_sha", "basis", "confidence",
                                                "failed", "relation", "ref", "result_ref")}
                for w in unique.values()]})
        selected.sort(key=lambda r: (r.get("lane") or "", r.get("order") or 0, r.get("association") or 0,
                                     r.get("association_key") or ""))
        return None, {"path": path, "qualname": qualname, "snapshot": snapshot, "providers": providers,
                      "selected": selected, "symbol_events": symbol_events}

    def activity(self, deadline):
        early, found = self.target_operations(deadline, "activity")
        if early:
            return early
        path, qualname, snapshot = found["path"], found["qualname"], found["snapshot"]
        providers, selected, symbol_events = found["providers"], found["selected"], found["symbol_events"]
        providers.load({"file_observations"})
        observed, changed = activity.target_rows(providers, path, selected, qualname)
        coverage = {name: {key: value for key, value in item.items() if key != "gaps"}
                    for name, item in providers.coverage.items()}
        operation_coverage = dict(providers.coverage.get("operations", {}))
        coverage["activity"] = {
            "matched_rows": len(selected),
            "matched_operations": len({row.get("operation_id") for row in selected}),
            "unresolved_paths": operation_coverage.get("locations", {}).get("unresolved", 0),
            "external_paths": operation_coverage.get("locations", {}).get("external", 0),
            "unsupported_tools": operation_coverage.get("unsupported_tools", {}),
            "none_found_in_scanned_scope": not selected,
            "symbol_resolution": ("symbol_event_mapping" if qualname and symbol_events else
                                  "unmapped" if qualname else "path"),
            "symbol_mapped_events": len(symbol_events) if symbol_events is not None else None,
            "file_observations": len(observed), "changes": len(changed),
            "by_completeness": _counts(observed, "completeness"), "by_attribution": _counts(changed, "attribution"),
            "scope": "scanned recordings and exact repository paths only; no baseline matching",
        }
        partial = any(item.get("complete") is not True for name, item in coverage.items() if name != "activity")
        argv = self.base_argv()
        recover = self.recovery(argv, "Widen recording limits for activity") if partial else None
        document = {"operation": "activity", "status": "partial" if partial else "ok",
                    "target": {"path": path, "qualname": qualname, "snapshot": snapshot},
                    "results": selected + observed + changed, "coverage": coverage,
                    "scope": {"repo": self.store.root, "retention": "transient",
                              "ordering": "lane, then recorded physical order",
                              "meaning": "recorded operations; matching a path does not prove a commit contains the edit"},
                    "next": [recover] if recover else []}
        return Result(document, digest([selected, observed, changed, coverage]), argv)

    def trace(self, deadline):
        providers = Providers(self.args, self.store, deadline)
        document, signature = trace.build(self.args, self.store, providers, deadline, self.base_argv())
        return Result(document, signature, self.base_argv())

    def signals(self, deadline):
        args = self.args
        if args.plan:
            return Result({"operation": "signals", "results": signals.plan(),
                           "plan": {"budget": args.budget, "sessions": not args.no_sessions, "kinds": list(signals.KINDS),
                                    "limits": {k: getattr(args, k) for k in POLICIES[args.budget]}}})
        argv = self.base_argv()
        if args.no_sessions:
            providers = Providers(args, self.store, deadline)
            views = signals.views({}, providers, False)
            return Result({"operation": "signals", "status": "ok", "views": views, "results": [],
                           "coverage": {"recordings": {"state": "not_searched"}}, "next": []}, digest(views), argv)
        early, found = self.target_operations(deadline, "signals", scheduled=True)
        if early:
            return early
        providers = found["providers"]
        rows, by_kind, selection = signals.collect(providers, found["selected"])
        views = signals.views(by_kind, providers, True)
        coverage = {name: {k: v for k, v in item.items() if k not in ("gaps", "signature")}
                    for name, item in providers.coverage.items()}
        coverage["signals"] = selection
        partial = any(item.get("complete") is False for item in providers.coverage.values())
        recover = self.recovery(argv, "Widen recording limits for signals") if partial else None
        document = {"operation": "signals", "status": "partial" if partial else "ok", "views": views,
                    "target": {"path": found["path"], "qualname": found["qualname"], "snapshot": found["snapshot"]},
                    "results": rows, "coverage": coverage,
                    "scope": {"repo": self.store.root, "retention": "transient",
                              "ordering": "round-robin across kinds, newest first within a kind",
                              "meaning": "leads with refs; repeated reads do not prove waste, errors do not prove pitfalls"},
                    "next": [recover] if recover else []}
        return Result(document, digest([rows, views, providers.coverage.get("recordings", {}).get("signature")]), argv)

    def investigate(self, deadline):
        args = self.args
        goal = ' '.join(args.goal)
        if goal and not commit_rank.terms(goal):
            raise ValueError("investigate GOAL needs descriptive words (3+ letters, not only generic verbs like 'add');"
                             " omit GOAL for repository orientation")
        paths = investigate.validate_paths(args.path)
        if args.plan:
            return Result({"operation": "investigate", "results": investigate.plan(),
                           "plan": {"budget": args.budget, "sessions": not args.no_sessions,
                                    "limits": {k: getattr(args, k) for k in POLICIES[args.budget]},
                                    "graph": "not used"}})
        providers = Providers(args, self.store, deadline)
        providers.load({"commits", "changes"})
        packet, active_state = investigate.collect(args, providers, deadline, goal, paths, args.error,
                                                   sessions=not args.no_sessions)
        self.plugin_leads = list(providers.plugin_leads)
        self.plugin_signals = providers.plugin_signals
        active = packet.active
        deadline.check()
        leads = list(packet.leads.values())
        self.lead_files = {lead["id"]: key[0] for key, lead in packet.leads.items() if key and key[0]}
        prior = packet.prior
        rows = investigate.order(leads, prior)
        views = investigate.views(leads, providers, not args.no_sessions)
        recordings = providers.coverage.get("recordings", {})
        coverage = {name: {k: v for k, v in item.items() if k not in ("gaps", "signature")}
                    for name, item in providers.coverage.items()}
        coverage["seeds"] = packet.seed_coverage
        coverage["selection"] = {"eligible": len(leads), "prior_work": len(prior), "suppressed": packet.suppressed,
                                 "meaning": "suppression is selection policy, not a scan gap"}
        active_scope = {k: v for k, v in active_state.items() if k not in ("sha256",)}
        scope = {"repo": self.store.root, "git": investigate.git_scope(providers), "paths": paths,
                 "goal_terms": packet.words, "errors": args.error, "active": active_scope,
                 "archive_horizon": commit_rank.horizon(providers.tables.get("commits", []), providers.tables.get("sessions", [])),
                 "retention": "transient",
                 "meaning": "leads with evidence refs, not accepted rules or task verdicts; read source before acting"}
        partial = any(c.get("complete") is False for c in providers.coverage.values())
        argv = self.base_argv()
        pinned = investigate.frontier_token(active_state, active)
        if pinned:
            argv = continuations.replace_option(argv, '--frontier', pinned)
            argv = continuations.replace_option(argv, '--session', None)
        recover = self.recovery(argv, "Rescan with the deep recording and commit allowance") if partial else None
        expansions = [self.signals_ref(path) for path in paths[:3]]
        document = {"operation": "investigate", "status": "partial" if partial else "ok", "views": views,
                    "results": rows, "coverage": coverage, "scope": scope,
                    "next": ([recover] if recover else []) + expansions}
        signature = digest([goal, paths, args.error, rows, views, recordings.get("signature"),
                            active_state.get("end"), active_state.get("sha256"), scope["git"]])
        return Result(document, signature, argv)

    def show(self, deadline):
        ref = self.args.ref
        if isinstance(ref, str) and (ref.startswith('{') or ('@' in ref and '#' in ref)):
            result = session_show.expand(ref)
            return Result(result, digest(result.get('results', [])), self.base_argv())
        if re.fullmatch(r'(?:git:)?[0-9a-fA-F]{40}', ref):
            from ..git.resolve import GitResolver
            sha = ref.removeprefix('git:')
            text = GitResolver().run(self.store.root, 'show', '--no-ext-diff', '--no-textconv', '--format=fuller', sha,
                                     timeout=deadline.remaining())
            if text is None:
                raise ValueError('Commit unavailable in the selected repository')
            rows = [{"line": i+1, "text": line, "ref": sha} for i, line in enumerate(text.splitlines())]
            return Result({"operation": "show", "results": rows, "coverage": {"commit": {"complete": True}}}, digest(text), self.base_argv())
        doc = graph_cli.show(self.store, self.args)
        return Result(doc, digest(doc), self.base_argv())
