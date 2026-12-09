"""Invocation-local provider registry; shared source, Git and recording datasets."""
import os
from . import catalog
from ..facts import (commit_links, custom_entries, edit_hunks, episode_links, file_observations, lineage, message_segments,
                     operation_facts, plugins, repo_files, session_digests, session_slices, summaries)
from ..git import file_history as git_file_history
from ..graph import queries as graph_queries
from .engine import Input
from ..ingest.root_map import parse_root_map, remap
from ..git.resolve import GitResolver
from ..core.util import canonical_path
from ..ingest.records import RecordCache
from ..ingest.recording_scan import scan_scheduled  # noqa: F401
from .recording_providers import RecordingProviderMixin, session_row  # noqa: F401


class Providers(RecordingProviderMixin):
    def __init__(self, args, store, deadline):
        self.args, self.store, self.deadline = args, store, deadline
        self.loaded, self.tables, self.coverage = [], {}, {}
        self.graph = None
        self.recordings = []
        self.resolver = GitResolver()
        self.cache = RecordCache(2 * 1024 * 1024)
        self.root_map = parse_root_map(getattr(args, "root_map", []))
        self.worktree = store.root
        self.repo_id = None
        self.roots = {}
        self.mapped_events = set()
        # Focused scans read one referenced recording first instead of the bounded archive.
        self.recording_files = None
        # Scheduled scans (investigate, inspect): invocation-wide totals, active file excluded.
        self.scheduled, self.exclude_files, self.allocation = False, (), None
        self.slice_members = {}  # slice_id -> entry ids once session_slices loads
        self.episodes = None  # episode lookup {by_id, by_request} once the episodes provider loads
        # Exact seed needles (paths, errors, SHAs) for the scheduled scan's probe, or precomputed index hits.
        self.needles = ()
        self.scheduled_hits = None
        self.plugin_specs = plugins.configured_plugins(args)
        self.plugin_outputs = {}
        self.plugin_tables = {}
        self.plugin_table_owners = {}
        self.plugin_leads = []
        self.checkpoint_hints = {"files": [], "verified_pitfalls": [], "topics": []}

    def load(self, names):
        for provider in catalog.providers_for(names):
            if provider not in self.loaded:
                self.deadline.check()
                getattr(self, "load_" + provider)()
                self.loaded.append(provider)
                self.deadline.check()

    def input(self, name):
        if name in catalog.CATALOG:
            definition = catalog.CATALOG[name]
            return Input(name, self.tables[name], self.coverage[definition.provider],
                         list(definition.columns), definition.columns, definition.grain)
        if name in self.plugin_tables:
            cols = self.plugin_tables[name]
            owner = self.plugin_table_owners[name]
            return Input(name, self.tables[name], self.coverage[f"plugin:{owner}"],
                         list(cols), cols, f"plugin table provided by {owner}")
        raise KeyError(name)

    def load_graph(self):
        self.graph = graph_queries.get_graph(self.store, self.args)
        self.tables.update(graph_queries.table_rows(self.graph))
        self.tables["files"] = [{**row, "content": row.get("text"),
                                  "lines": len(row["text"].splitlines()) if row.get("text") is not None else None,
                                  "language": (self.graph.files.get(row["path"]) or {}).get("language")}
                                 for row in self.tables["files"]]
        self.by_path = {row["path"]: row for row in self.tables["files"]}
        self.items_by_path = {}
        for node in self.graph.nodes.values():
            if node["kind"] != "symbol":
                continue
            item = {**self.graph.public(node), "kind": node.get("symbol_kind"), "repo_id": self.store.root}
            self.items_by_path.setdefault(item["path"], []).append(item)
        doc = self.graph.document("query", [])
        gaps = graph_queries.incomplete(doc, self.graph)
        self.coverage["graph"] = {"complete": not gaps, "incomplete_reasons": sorted({g["area"] for g in gaps}),
                                  "snapshot": self.graph.snapshot, "gaps": len(self.graph.body["gaps"])}

    def load_git(self):
        root = self.resolver.repo(self.store.root)
        self.repo_id = self.resolver.identity(root)
        if root:
            commits, changes, coverage = git_file_history.history(self.resolver, root, self.args.max_commits, None)
        else:
            commits, changes, coverage = [], [], {"complete": False, "error": "not a Git repository"}
        self.tables["commits"] = [{**row, "ref": row["sha"]} for row in commits]
        self.tables["changes"] = changes
        self.coverage["git"] = coverage

    def load_links(self):
        rows = commit_links.witnesses(self.recordings, self.resolver, self.cache, self.resolver.repo(self.store.root))
        self.tables["commit_links"] = rows
        missing = sum(row.get("confidence") == "unresolved" and not row.get("failed") for row in rows)
        self.coverage["links"] = {"complete": not missing and self.coverage["recordings"]["complete"], "unresolved": missing}

    def load_operations(self):
        rows, coverage = operation_facts.operations(self.recordings, self.cache)
        self.tables["operations"] = rows
        coverage["source"] = "recorded events; no fresh scan"
        coverage["complete"] = coverage.get("complete", True) and self.coverage["recordings"]["complete"] \
            and self.coverage["recordings"].get("interpretation", {}).get("complete", True)
        self.coverage["operations"] = coverage

    def load_segments(self):
        rows, coverage = message_segments.rows(self.recordings)
        self.tables["message_segments"] = rows
        coverage["source"] = "stored message text; truncated messages are partial"
        coverage["complete"] = coverage["complete"] and self.coverage["recordings"]["complete"]
        self.coverage["segments"] = coverage

    def load_episodes(self):
        rows, links, coverage, self.episodes = episode_links.build(
            self.recordings, self.tables.get("operations", []), self.tables.get("commit_links", []), self.store.root)
        self.tables["episodes"], self.tables["episode_links"] = rows, links
        self.coverage["episodes"] = coverage

    def load_observations(self):
        rows, changes, coverage = file_observations.build(
            self.recordings, self.cache, self.tables.get("operations", []), self.repo_path)
        self.tables["file_observations"], self.tables["change_observations"] = rows, changes
        coverage["complete"] = coverage["complete"] and self.coverage["operations"]["complete"]
        self.coverage["observations"] = coverage

    def load_digests(self):
        self.tables["session_digests"] = session_digests.build(
            self.tables["sessions"], self.tables["events"], self.tables.get("operations", []),
            self.tables.get("commit_links", []), self.repo_path, self.resolver, self.resolver.repo(self.store.root))
        self.coverage["digests"] = {"complete": self.coverage["recordings"].get("complete", False),
                                    "limits": {"prompt_chars": session_digests.PROMPT_CHARS,
                                               "prompts_chars": session_digests.PROMPTS_CHARS,
                                               "commit_chars": session_digests.COMMIT_CHARS,
                                               "commits_chars": session_digests.COMMITS_CHARS}}

    def load_checkpoints(self):
        rows, coverage = operation_facts.checkpoints(self.recordings, self.cache)
        self.tables["checkpoints"] = rows
        coverage["source"] = "recorded checkpoints; boundaries resolved on recorded lanes"
        coverage["complete"] = coverage.get("complete", True) and self.coverage["recordings"]["complete"]
        self.coverage["checkpoints"] = coverage

    def load_custom_entries(self):
        rows, coverage = custom_entries.build(self.recordings, self.cache)
        self.tables["custom_entries"] = rows
        coverage["complete"] = coverage.get("complete", True) and self.coverage["recordings"].get("complete", False)
        self.coverage["custom_entries"] = coverage

    def load_lineage(self):
        rows, coverage = lineage.build(self.recordings)
        self.tables["lineage"] = rows
        coverage["complete"] = coverage["complete"] and self.coverage["recordings"].get("complete", False)
        self.coverage["lineage"] = coverage

    def load_session_slices(self):
        rows, self.slice_members, coverage = session_slices.build(self.tables["lineage"], self.tables["sessions"])
        self.tables["session_slices"] = rows
        coverage["complete"] = self.coverage["lineage"].get("complete", False)
        self.coverage["session_slices"] = coverage

    def _repo_meta(self):
        root = self.resolver.repo(self.store.root)
        head = (self.resolver.run(root, "rev-parse", "--verify", "HEAD") or "").strip().lower() if root else None
        return {"root": self.store.root, "head": head or None}

    def _parent_sessions(self):
        parents = {}
        for row in self.tables.get("sessions", []):
            parent = row.get("parent_session")
            if not parent:
                continue
            if row.get("session"):
                parents[row["session"]] = parent
            if row.get("recording_id"):
                parents[row["recording_id"]] = parent
        return parents

    def load_plugins(self, specs=None, only_matching=True):
        """Lazily invoke Fact-Plugins over custom_entries; zero spawns when none match."""
        target_specs = list(specs) if specs is not None else list(self.plugin_specs)
        if not target_specs:
            return []
        self.load({"custom_entries"})
        entries = self.tables.get("custom_entries", [])
        if only_matching:
            target_specs = plugins.matching_plugins(target_specs, entries)
        if not target_specs:
            return []
        repo_meta = self._repo_meta()
        parent_sessions = self._parent_sessions()
        ran = []
        for spec in target_specs:
            if spec.name in self.plugin_outputs:
                ran.append(self.plugin_outputs[spec.name])
                continue
            self.deadline.check()
            out = plugins.invoke_plugin(spec, repo_meta, entries, parent_sessions=parent_sessions,
                                        cwd=self.store.root, seconds=min(plugins.TIMEOUT_SECONDS, self.deadline.remaining()))
            self.plugin_outputs[spec.name] = out
            provider_key = f"plugin:{spec.name}"
            if provider_key not in self.loaded:
                self.loaded.append(provider_key)
            for tname, tdef in out["tables"].items():
                self.tables[tname] = tdef["rows"]
                self.plugin_tables[tname] = tdef["columns"]
                self.plugin_table_owners[tname] = spec.name
            self.coverage[provider_key] = {
                "complete": self.coverage["custom_entries"].get("complete", False),
                "plugin": spec.name,
                "custom_types": list(spec.custom_types),
                "tables": sorted(out["tables"]),
                "leads": len(out["leads"]),
            }
            for lead in out["leads"]:
                self.plugin_leads.append({**lead, "plugin": spec.name})
            hints = out["checkpoint_hints"]
            self.checkpoint_hints["files"].extend(hints.get("files") or ())
            self.checkpoint_hints["verified_pitfalls"].extend(hints.get("verified_pitfalls") or ())
            self.checkpoint_hints["topics"].extend(hints.get("topics") or ())
            ran.append(out)
        return ran

    def load_summaries(self):
        rows, items, refs, coverage = summaries.build(self.recordings, self.cache,
                                                      self.tables.get("checkpoints", []))
        self.tables["summaries"], self.tables["summary_items"], self.tables["summary_refs"] = rows, items, refs
        coverage["complete"] = coverage.get("complete", True) and self.coverage["recordings"]["complete"]
        self.coverage["summaries"] = coverage

    def load_edits(self):
        self.repo_id = self.resolver.identity(self.resolver.repo(self.store.root)) or self.store.root
        hunks, symbols, coverage = edit_hunks.derive(self.recordings, self.cache, self)
        self.tables["edit_hunks"], self.tables["edit_symbols"] = hunks, symbols
        coverage["complete"] = coverage.get("complete", True) and all(self.coverage[p]["complete"] for p in ("recordings", "graph"))
        coverage["source_basis"] = "pinned_source"
        self.coverage["edits"] = coverage

    def load_status(self):
        root = self.resolver.repo(self.store.root)
        if root:
            rows, _, coverage = repo_files.snapshot(self.resolver, root, self.args.max_files, self.args.max_file_bytes)
        else:
            rows, coverage = [], {"complete": False, "error": "not a Git repository"}
        self.tables["file_status"], self.coverage["status"] = rows, coverage

    def repo_path(self, event):
        path, location = event.get("path"), event.get("path_location")
        if not path or location not in ("repository", "external"):
            return None
        if location == "repository":
            root = self.roots.get(event.get("recording_id"))
            if not root:
                return None
            path = os.path.join(root, path)
        path, _ = remap(path, self.root_map)
        path = os.path.abspath(path)
        try:
            real, root = canonical_path(path), canonical_path(self.store.root)
            if os.path.commonpath([real, root]) == root:
                return os.path.relpath(real, root).replace(os.sep, "/")
        except ValueError:
            pass
        return None

    def current_lines(self, path):
        row = self.by_path.get(path, {})
        return (edit_hunks.split_lines(row["content"]), None) if row.get("content") is not None else (None, "source_unavailable")

    def has_items(self, path):
        return (self.graph.files.get(path) or {}).get("parse_state") in ("parsed", "parsed_with_errors")

    def items_for(self, path):
        return self.items_by_path.get(path, [])
