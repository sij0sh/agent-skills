"""Inspect operation and pre-flight brief helpers for ``Runtime``."""
import copy
import json
import posixpath
import re
from pathlib import Path

from ..core import continuations
from ..core.budget import POLICIES
from ..core.util import digest
from ..facts import episode_links, repo_files
from ..facts.message_segments import prose
from ..git.resolve import GitResolver
from ..graph import manifest_refs, queries as graph_queries
from ..graph.protocol import DEPENDENCIES
from ..graph.queries import impact, reference
from ..graph.store import require_current
from ..query.providers import Providers
from . import investigate, session_show, target_history
from .runtime_ops import Result

# inspect bounds: source preview, executable candidate choices.
PREVIEW_LINES, CANDIDATE_CHOICES = 80, 5
# Extra --path/--changed targets get a short preview; more than this many are listed without source.
EXTRA_PREVIEW_LINES, EXTRA_SOURCES = 20, 3
# Harness/sandbox failures that say nothing about the code being changed.
HARNESS_ENV = re.compile(r"Working directory does not exist|Cannot execute (?:bash )?commands?|sandbox (?:denied|violation)", re.I)


class RuntimeInspectMixin:
    """``inspect`` and pre-flight brief methods for ``Runtime``."""

    @staticmethod
    def _preflight_brief(graph, target_paths, leads, history_rows, providers, sessions):
        """Compact pre-flight brief for inspect --intent change: manifests, scars, regression history, commit requests."""
        brief = []
        for match in manifest_refs.contract_matches(graph.body["source"]["files"], target_paths):
            brief.append({
                "section": "preflight", "kind": "manifest_contract", "source_manifest": match["manifest"],
                "id": match["id"], "line": match["line"], "status": match.get("status"),
                "severity": match.get("severity"),
                "excerpt": (match.get("statement") or (match.get("historical_scars") or [None])[0]
                            or match.get("owner") or match["id"]),
                "matched_fields": match["matched_fields"],
                **({"historical_scars": match["historical_scars"]} if match.get("historical_scars") else {}),
                **({"cross_cutting_layers": match["cross_cutting_layers"]} if match.get("cross_cutting_layers") else {}),
                **({"canonical_extension_points": match["canonical_extension_points"]}
                   if match.get("canonical_extension_points") else {}),
                **({"proven_by": match["proven_by"]} if match.get("proven_by") else {}),
            })
        for lead in RuntimeInspectMixin._scar_leads(leads, target_paths)[:5]:
            brief.append({"section": "preflight", "kind": "historical_scar", "categories": lead.get("categories"),
                          "excerpt": lead.get("excerpt"), "ref": lead.get("ref"), "timestamp": lead.get("timestamp")})
        if sessions:
            providers.load({"commit_links", "episodes"})
            target_set = set(target_paths)
            ep_lookup = (providers.episodes or {}).get("by_id", {})
            by_req = (providers.episodes or {}).get("by_request", {})
            target_eps = {ep_id for ep_id, ep in ep_lookup.items() if ep.paths & target_set}
            seen_links = set()
            for link in providers.tables.get("episode_links", []):
                if link.get("relation") != "possible_regression":
                    continue
                if not ({link.get("source"), link.get("target")} & target_eps):
                    continue
                if link["link_id"] in seen_links:
                    continue
                # Error families and version strings are not where the regression happened.
                paths = episode_links.path_tokens(link.get("matched"))
                if not paths:
                    continue
                seen_links.add(link["link_id"])
                first = (link.get("evidence_refs") or [None])[0]
                brief.append({"section": "preflight", "kind": "regression_history", "link_id": link["link_id"],
                              "relation": "possible_regression", "matched": link.get("matched"),
                              "excerpt": f"possible_regression touching {', '.join(paths)}",
                              "ref": investigate.locator(first) if isinstance(first, dict) else first})
                if len(seen_links) >= 3:
                    break
            history_shas = {r.get("sha") for r in history_rows if r.get("sha")}
            seen_shas = set()
            for w in providers.tables.get("commit_links", []):
                sha = w.get("sha")
                if not sha or w.get("failed") or sha in seen_shas:
                    continue
                req_ref = w.get("request_ref")
                ep = by_req.get((w.get("recording_id"), investigate._key(req_ref)))
                if sha not in history_shas and not (ep and (ep.paths & target_set)):
                    continue
                seen_shas.add(sha)
                req_text = prose(ep.request) if ep else ""
                brief.append({"section": "preflight", "kind": "commit_scar", "sha": sha,
                              "excerpt": req_text[:200] or f"commit {sha[:8]} linked to session",
                              "ref": investigate.locator(req_ref) if isinstance(req_ref, dict) else None,
                              "basis": w.get("basis")})
                if len(seen_shas) >= 5:
                    break
        return brief

    @staticmethod
    def _scar_leads(leads, target_paths):
        """Scars that bear on the targets: human limits first, then findings and corrections, then other pitfalls."""
        names = {p for p in target_paths if p} | {posixpath.basename(p) for p in target_paths if p}
        ranked = []
        for lead in leads:
            cats = lead.get("categories") or ()
            if not any(c in ("invariant", "pitfall") for c in cats):
                continue
            text = lead.get("excerpt") or ""
            if HARNESS_ENV.search(text):
                continue
            if "invariant" in cats:
                tier = 0
            else:
                if "path" not in (lead.get("match_bases") or ()) and not any(n in text for n in names):
                    continue
                kinds = lead.get("kinds") or ()
                tier = 1 if ("assistant_finding" in kinds or "correction" in kinds) else 2
            ranked.append((tier, len(ranked), lead))
        return [lead for _, _, lead in sorted(ranked, key=lambda t: t[:2])]

    def _changed_paths(self):
        """[(path, state)] from git status: tracked edits first, then deletions, then untracked files."""
        resolver = GitResolver()
        root = resolver.repo(self.store.root)
        if not root:
            return []
        rows = []
        for path, (index, worktree) in repo_files._status(resolver, root).items():
            state = "untracked" if index == "?" else "deleted" if "D" in (index, worktree) else "modified"
            rows.append((("modified", "deleted", "untracked").index(state), path, state))
        return [(path, state) for _, path, state in sorted(rows)]

    def _paths_only_brief(self, graph, paths, states):
        """--changed/--path with nothing resolvable (e.g. only deletions): manifest contracts per path, no source."""
        rows = [{"section": "target", "path": p, "state": states.get(p, "unresolved")} for p in paths]
        rows += self._preflight_brief(graph, paths, [], [], None, False)
        return Result({"operation": "inspect", "status": "partial", "results": rows,
                       "coverage": {"target": {"complete": False, "reason": "no_resolvable_paths",
                                               "candidates": len(paths),
                                               "meaning": "no target has current source; history and relationships "
                                                          "need a live path (use trace/activity on deleted paths)"}},
                       "next": []})

    def inspect(self, deadline):
        args = self.args
        stages = ['resolve', 'source', 'packet', 'relationships', 'history', 'expand']
        if args.plan:
            return Result({"operation": "inspect", "results": [{"stage": s} for s in stages],
                           "plan": {"intent": args.intent, "budget": args.budget, "limits": POLICIES[args.budget],
                                    "history": "disabled sessions" if args.no_sessions else "target-scoped"}})
        extra_paths = [target_history.relative(p) for p in (getattr(args, "path", None) or ())]
        path_states = {p: "requested" for p in extra_paths}
        if getattr(args, "changed", False):
            for p, state in self._changed_paths():
                if p not in path_states:
                    extra_paths.append(p)
                    path_states[p] = state
        if not args.target and not extra_paths:
            if getattr(args, "changed", False):
                return Result({"operation": "inspect", "status": "ok", "results": [],
                               "coverage": {"target": {"complete": True, "reason": "no_changed_paths", "candidates": 0}},
                               "next": []})
            raise ValueError("inspect requires TARGET, --path, or --changed")
        graph = graph_queries.get_graph(self.store, args)
        primary_target = args.target
        if primary_target is None:
            root_path = Path(self.store.root)
            primary_target = next((p for p in extra_paths if path_states.get(p) != "deleted"
                                   and (len(graph.resolve(p)) == 1 or (root_path / p).is_file())), None)
            if primary_target is None:
                return self._paths_only_brief(graph, extra_paths, path_states)
        matches = graph.resolve(primary_target)
        unindexed_path = None
        if not matches and "::" not in primary_target and not primary_target.startswith(("snapshot:", "node:")):
            try:
                rel = target_history.relative(primary_target)
            except ValueError:
                rel = None
            if rel:
                root_path = Path(self.store.root)
                candidate = root_path / rel
                if (candidate.is_file() and not candidate.is_symlink()
                        and not any(p.is_symlink() for p in candidate.parents if p != root_path and root_path in p.parents)):
                    unindexed_path = rel
        if len(matches) != 1 and unindexed_path is None:
            candidates = [graph.public(graph.nodes[n]) for n in matches]
            argv = continuations.replace_option(self.base_argv(), '--snapshot', graph.snapshot)
            at = argv.index(primary_target, 1) if primary_target in argv[1:] else None
            choices = [continuations.encode(argv[:at] + [c['ref']] + argv[at+1:], None,
                                            f"Inspect candidate {c['ref']}", "expansion")
                       for c in candidates[:CANDIDATE_CHOICES]] if at else []
            if len(candidates) > len(choices) or not matches:
                choices.append({"purpose": "Choose one candidate ref, then inspect it" if matches
                                else "Use map or find to locate the target"})
            return Result({"operation": "inspect", "status": "partial", "results": candidates,
                           "coverage": {"target": {"complete": False, "reason": "ambiguous" if matches else "unresolved",
                                                   "candidates": len(candidates)}},
                           "next": choices})
        target_refs = []
        target_paths = []
        if unindexed_path is not None:
            node = {"kind": "file", "path": unindexed_path, "ref": f"file:{unindexed_path}", "unindexed": True}
            target_paths.append(unindexed_path)
            target_paths += [p for p in extra_paths if p not in target_paths]
            pinned = copy.copy(args)
            pinned.snapshot, pinned.target = graph.snapshot, unindexed_path
            rows, steps, coverage = [], [], {}
            raw_bytes = (Path(self.store.root) / unindexed_path).read_bytes()[:args.max_file_bytes]
            src_text = raw_bytes.decode("utf-8", "replace") if b"\0" not in raw_bytes[:8192] else None
            src = {"path": unindexed_path, "text": src_text}
            text = (src_text or "").splitlines()
            start, end = 1, len(text)
            source_ref = None
            rows.append({"section": "source", "path": unindexed_path, "line": start,
                         "text": '\n'.join(text[start-1:min(end, start+PREVIEW_LINES-1)]), "ref": node["ref"],
                         "text_complete": src_text is not None and end < start+PREVIEW_LINES})
            steps += [{"stage": "resolve", "state": "completed"}, {"stage": "source", "state": "completed"}]
            coverage['relationships'] = {"complete": True, "gaps": [], "scope": "unindexed_repo_file",
                                         "meaning": "file is outside the static graph index (e.g. gitignored .agents/ path)"}
            steps.append({"stage": "relationships", "state": "skipped"})
        else:
            node = graph.public(graph.nodes[matches[0]])
            if node['kind'] not in ('file', 'symbol'):
                raise ValueError("inspect requires a file or symbol; use map for a directory")
            target_refs.append(node['ref'])
            target_paths.append(node['path'])
            extra_nodes = []
            for ep in extra_paths:
                if ep not in target_paths:
                    target_paths.append(ep)
                em = graph.resolve(ep) if path_states.get(ep) != "deleted" else []
                if len(em) == 1:
                    enode = graph.public(graph.nodes[em[0]])
                    if enode['kind'] in ('file', 'symbol') and enode['ref'] not in target_refs:
                        target_refs.append(enode['ref'])
                        extra_nodes.append(enode)
            pinned = copy.copy(args)
            pinned.snapshot, pinned.target = graph.snapshot, node['ref']
            rows, steps, coverage = [], [], {}
            src = next(r for r in graph.body['source']['files'] if r['path'] == node['path'])
            require_current(graph.snapshot, src)
            text = (src.get('text') or '').splitlines()
            start, end = node.get('line') or 1, node.get('end_line') or len(text)
            source_ref = reference(graph.snapshot, 'source', node['path'])
            rows.append({"section": "source", "path": node['path'], "line": start,
                         "text": '\n'.join(text[start-1:min(end, start+PREVIEW_LINES-1)]), "ref": source_ref,
                         "text_complete": src.get('text') is not None and end < start+PREVIEW_LINES})
            files_by_path = {f['path']: f for f in graph.body['source']['files']}
            for enode in extra_nodes[:EXTRA_SOURCES]:
                esrc = files_by_path.get(enode['path'])
                if not esrc or esrc.get('text') is None:
                    continue
                etext = esrc['text'].splitlines()
                estart = enode.get('line') or 1
                rows.append({"section": "source", "path": enode['path'], "line": estart,
                             "text": '\n'.join(etext[estart-1:estart-1+EXTRA_PREVIEW_LINES]),
                             "ref": reference(graph.snapshot, 'source', enode['path']),
                             "text_complete": len(etext) - estart + 1 <= EXTRA_PREVIEW_LINES})
            steps += [{"stage": "resolve", "state": "completed"}, {"stage": "source", "state": "completed"}]
            deadline.check()
            if args.intent == 'change':
                rel = impact(graph, target_refs, depth=args.depth, max_nodes=args.max_nodes, seconds=deadline.remaining())
                rows += [{"section": "relationships", **r} for r in rel['results']]
                rel_incomplete = graph_queries.incomplete(rel, graph)
            else:
                grain = 'symbol' if node['kind'] == 'symbol' else 'file'
                found, limits = graph.walk(graph.seeds(node['ref'], grain), 'both', DEPENDENCIES, grain,
                                           args.depth, args.max_nodes, seconds=deadline.remaining())
                rows += [{"section": "relationships", **r} for r in found]
                rel = graph.document('relationships', found, traversal=limits)
                if limits['bounds']:
                    rel['gaps'] = [*rel['gaps'], {"area": "traversal", "reason": "bounded"}]
                rel_incomplete = graph_queries.incomplete(rel, graph)
            coverage['relationships'] = {"complete": not rel_incomplete, "gaps": rel_incomplete,
                                         "meaning": "static potential relationships; absence is not proof of safety"}
            steps.append({"stage": "relationships", "state": "bounded" if rel_incomplete else "completed"})
        deadline.check()
        providers = Providers(pinned, self.store, deadline)
        name = node.get('qualname') or ''
        packet, active_state = investigate.collect(pinned, providers, deadline, name.replace('.', ' '),
                                                   target_paths, [], sessions=not args.no_sessions, graph=graph)
        scanned = None if args.no_sessions else (providers.recordings, providers.session_coverage())
        history = target_history.run(pinned, self.store, lambda store, options, pin=None: graph, scanned=scanned)
        compact = target_history.compact(history['results'])
        leads = investigate.order(list(packet.leads.values()), [])
        views = investigate.views(leads, providers, not args.no_sessions)
        preflight = (self._preflight_brief(graph, target_paths, leads, history['results'], providers,
                                           not args.no_sessions)
                     if args.intent == 'change' else [])
        targets = ([{"section": "target", "path": p,
                     "state": "primary" if p == node.get('path') else path_states.get(p, "requested")}
                    for p in target_paths] if len(target_paths) > 1 else [])
        lifted = [r for r in rows if r["section"] == "relationships"
                  and r.get("kind") in ("risk_profile", "cross_cutting_sibling")]
        lifted.sort(key=lambda r: r.get("kind") != "risk_profile")
        rest = [r for r in rows if r["section"] != "source" and not any(r is x for x in lifted)]
        rows = targets + [r for r in rows if r["section"] == "source"] + preflight + lifted + leads + rest
        rows += [{"section": "history", **r} for r in compact]
        coverage['selection'] = {"eligible": len(leads), "suppressed": packet.suppressed}
        steps.append({"stage": "packet", "state": "not_searched" if args.no_sessions else "completed"})
        history_partial = any(c.get('state') in ('partial', 'unavailable') for c in history['coverage'].get('git', []))
        history_partial |= history['coverage'].get('sessions', {}).get('state') in ('partial', 'unavailable')
        coverage['history'] = {"complete": not history_partial, "details": target_history.summary(history['coverage']),
                               **({"allocation": providers.allocation} if providers.allocation else {})}
        steps.append({"stage": "history", "state": "bounded" if history_partial else "completed"})
        expanded = False
        for row in history['results']:
            ref = row.get('ref')
            if isinstance(ref, dict) or (isinstance(ref, str) and '@' in ref and '#' in ref):
                deadline.check()
                try:
                    selected = session_show.expand(json.dumps(ref) if isinstance(ref, dict) else ref)
                    for event in selected.get('results', []):
                        if event.get('selected'):
                            rows.append({"section": "evidence", **event})
                            expanded = True
                    coverage['expansion'] = {"complete": expanded}
                except (ValueError, OSError) as error:
                    coverage['expansion'] = {"complete": False, "reason": str(error)}
                break
        steps.append({"stage": "expand", "state": "completed" if expanded else "not_available"})
        argv = continuations.replace_option(self.base_argv(), '--snapshot', graph.snapshot)
        frontier = investigate.frontier_token(active_state, packet.active)
        if frontier:
            argv = continuations.replace_option(argv, '--frontier', frontier)
        next_items = []
        if history_partial:
            recover = self.recovery(argv, "Rescan target history with wider recording limits")
            if recover:
                next_items.append(recover)
        if source_ref and src.get('text') is not None and end >= start+PREVIEW_LINES:
            next_items.append(continuations.encode(
                ['show', source_ref, '--start-line', str(start+PREVIEW_LINES), '--lines', str(end-start-PREVIEW_LINES+1),
                 '--repo', self.store.root, '--cache', str(self.store.path.parent)], None,
                "Read the rest of the target source", "expansion"))
        if node.get('path'):
            next_items.append(self.signals_ref(node['path']))
        document = {"operation": "inspect", "target": node, "views": views, "results": rows, "steps": steps,
                    "coverage": coverage,
                    "scope": {"intent": args.intent, "snapshot": graph.snapshot, "retention": "transient",
                              "active": {k: v for k, v in active_state.items() if k != "sha256"}},
                    "status": "partial" if any(c.get('complete') is False for c in coverage.values()) else "ok", "next": next_items}
        return Result(document, digest([graph.snapshot, history['results'], history['coverage'], leads,
                                        providers.coverage.get('recordings', {}).get('signature'),
                                        active_state.get('end'), active_state.get('sha256')]), argv)
