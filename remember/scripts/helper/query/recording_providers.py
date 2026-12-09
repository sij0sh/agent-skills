"""Recording discovery, scanning, and session coverage mixin for Providers."""
from types import SimpleNamespace

from ..core.options import DiscoveryOptions, ScanOptions
from ..core.util import digest
from ..facts import message_segments, slice_index
from ..ingest import cite
from ..ingest.discovery import candidate_files
from ..ingest.projection import clean, human
from ..ingest.recording_scan import (
    DiscoveryUnavailable,
    lineages,
    scan_group,
    scan_project,
    text_budget,
)


def session_row(recording, rows):
    """One recording summarized from its event rows: span, activity and the request that opened it."""
    stamps = sorted(r["timestamp"] for r in rows if r.get("timestamp"))
    request = next((r for r in rows if r.get("kind") == "user_message" and human(r) and message_segments.prose(r)), None)
    return {"session": recording["session"], "parent_session": recording.get("parent_session"),
            "independent_session": next((r.get("independent_session") for r in rows), None),
            "harness": recording.get("harness"), "harness_version": recording.get("harness_version"),
            "recording_id": next((r.get("recording_id") for r in rows), None) or recording["file"],
            "root": recording.get("root"), "started_at": stamps[0] if stamps else None,
            "ended_at": stamps[-1] if stamps else None, "events": len(rows),
            "user_messages": sum(r.get("kind") == "user_message" for r in rows),
            "tool_calls": sum(r.get("kind") == "tool_call" for r in rows),
            "failed_calls": sum(r.get("kind") == "tool_call" and r.get("outcome") == "failed" for r in rows),
            "repo_paths": len({r["repo_path"] for r in rows if r.get("repo_path")}),
            "first_request": message_segments.prose(request)[:500] if request else None,
            "first_request_cite": request.get("cite") if request else None}


class RecordingProviderMixin:
    """Recording discovery, focused/scheduled scanning, and session coverage."""

    def candidate_recordings(self):
        """Bounded discovery of every project-matched candidate, without scanning them."""
        options = DiscoveryOptions(
            files=tuple(getattr(self.args, "recordings", None) or ()), harness="auto",
            project=self.store.root, max_files=getattr(self.args, "max_candidates", 20000),
            max_candidates=getattr(self.args, "max_candidates", 20000),
            max_record_bytes=getattr(self.args, "max_record_bytes", 2 * 1024 * 1024),
            also_roots=tuple(m.partition("=")[0] for m in getattr(self.args, "root_map", None) or ()))
        return candidate_files(options, {"duplicates_skipped": 0})

    def match_recordings(self, sha, subject):
        """Find candidate recordings naming this commit via slice_index first, else bounded raw-byte scan."""
        if getattr(self.args, "max_scan_bytes", 64 * 1024 * 1024) >= 10_000 and not self.recording_files:
            try:
                matched, stats = slice_index.recordings_for_commit(self.args, self, self.deadline, sha)
                if matched:
                    return matched, {
                        "candidates": stats.get("recordings_total", len(matched)),
                        "files_read": 0,
                        "files_matched": len(matched),
                        "bytes_scanned": 0,
                        "complete": bool(stats.get("scan_complete", True)),
                        "basis": "slice_index_commit",
                    }
            except (OSError, ValueError):
                pass
        needles = [sha.lower().encode()]
        if subject and len(subject.strip()) >= 8:
            needles.append(subject.strip()[:120].lower().encode())
        budget = getattr(self.args, "max_scan_bytes", 64 * 1024 * 1024)
        per_file = getattr(self.args, "max_record_bytes", 2 * 1024 * 1024)
        files, read, matched, scanned = 0, 0, [], 0
        for _, group_files, _ in self.candidate_recordings():
            files += len(group_files)
            for name in group_files:
                if read >= budget:
                    break
                try:
                    with open(name, "rb") as stream:
                        blob = stream.read(min(per_file, budget - read))
                except OSError:
                    continue
                read += len(blob)
                scanned += 1
                if any(needle in blob.lower() for needle in needles):
                    matched.append(name)
            if read >= budget:
                break
        return matched, {"candidates": files, "files_read": scanned,
                         "files_matched": len(matched), "bytes_scanned": read,
                         "complete": read < budget, "basis": "sha_or_subject_text"}

    def reload_recordings(self, files):
        """Replace recording-derived tables with a targeted scan, keeping Git facts loaded."""
        self.recording_files = list(files)
        self.recordings = []
        keep = {"recordings", "operations", "checkpoints", "links", "episodes", "segments",
                "observations", "digests", "custom_entries", "lineage", "session_slices"}
        self.loaded = [name for name in self.loaded if name not in keep and not name.startswith("plugin:")]
        self.episodes = None
        for key in ("events", "rows", "sessions", "operations", "checkpoints", "summaries", "summary_items",
                    "summary_refs", "commit_links", "episodes", "episode_links", "message_segments",
                    "file_observations", "change_observations", "session_digests", "custom_entries",
                    "lineage", "session_slices", *self.plugin_tables):
            self.tables.pop(key, None)
        self.plugin_outputs.clear()
        self.plugin_tables.clear()
        self.plugin_table_owners.clear()
        self.plugin_leads = []
        self.checkpoint_hints = {"files": [], "verified_pitfalls": [], "topics": []}
        self.load({"recordings", "operations", "checkpoints", "commit_links"})

    def load_recordings(self):
        scope = {"duplicates_skipped": 0}
        focused = bool(self.recording_files)
        try:
            if focused:
                # An exact ref is already the anchor: read that file, still within the same budgets.
                files = tuple(str(item) for item in self.recording_files)
                groups, excluded = [], ()
                options = DiscoveryOptions(files=files, harness="auto", project=None, max_files=len(files),
                                           max_candidates=max(len(files), 1),
                                           max_record_bytes=getattr(self.args, "max_record_bytes", 2 * 1024 * 1024))
                for harness, group_files, counters in candidate_files(options, scope):
                    policy = SimpleNamespace(max_text_bytes=None, max_scan_bytes=self.args.max_scan_bytes)
                    scan = ScanOptions(harness=harness, max_scan_bytes=self.args.max_scan_bytes,
                                       max_events=self.args.max_events,
                                       max_text_bytes=text_budget(policy, group_files, counters))
                    self.recordings.extend(scan_group(group_files, scan, counters))
                    groups.append({"harness": harness, **counters})
                keys = lineages(self.recordings)
                for recording in self.recordings:
                    for event in recording["events"]:
                        event["independent_session"] = keys[recording["file"]]
            elif self.scheduled:
                from . import providers as _providers_mod

                self.recordings, groups, _, excluded, self.scan_count, self.allocation = _providers_mod.scan_scheduled(
                    self.args, self.store.root, scope, self.exclude_files, self.needles,
                    precomputed_hits=self.scheduled_hits)
            else:
                self.recordings, groups, _, excluded, self.scan_count = scan_project(self.args, self.store.root, scope)
        except DiscoveryUnavailable as error:
            if getattr(self.args, "recordings", []):
                raise
            self.tables["events"] = self.tables["rows"] = self.tables["sessions"] = []
            self.coverage["recordings"] = {"complete": False, "state": "unavailable", "error": str(error)}
            return
        self.roots = {r["file"]: r.get("root") for r in self.recordings}
        self.scan_groups, self.scan_scope, self.scan_excluded = groups, scope, excluded
        rows, sessions = [], []
        for recording in self.recordings:
            first = len(rows)
            for event in recording["events"]:
                row = clean(event, complete=True)
                row = cite.tagged(row, event["ref"])
                row.update(repo_path=self.repo_path(event))
                rows.append(row)
            sessions.append(session_row(recording, rows[first:]))
        self.tables["events"] = self.tables["rows"] = rows
        self.tables["sessions"] = sessions
        reasons = []
        if not scope.get("discovery_complete", True):
            reasons.append("discovery_limit")
        if any(not g.get("scan_complete", True) for g in groups):
            reasons.append("scan_limit")
        if any(not g.get("text_complete", True) for g in groups):
            reasons.append("text_limit")
        if any(g.get("project_unknown") for g in groups):
            reasons.append("project_unknown")
        if any(g.get("files_compressed_unavailable") for g in groups):
            reasons.append("decoder_unavailable")
        if any(g.get("decompression_failed") for g in groups):
            reasons.append("decompression_failed")
        keys = ("records_scanned", "items_interpreted", "records_unrepresented", "interpretation_unsupported",
                "interpretation_gaps", "unknown_records", "ignored_items", "ancestry_unknown", "ancestry_cycles",
                "unpaired_results", "calls_without_result", "ambiguous_call_ids", "tail_alignment_skipped",
                "tail_alignment_bytes")
        interpretation = {key: sum(g.get(key, 0) for g in groups) for key in keys}
        interpretation["complete"] = not (interpretation["interpretation_unsupported"]
                                          or interpretation["interpretation_gaps"]
                                          or interpretation["ancestry_cycles"]
                                          or interpretation["ambiguous_call_ids"])
        self.coverage["recordings"] = {"complete": not reasons, "incomplete_reasons": reasons,
                                       "files_scanned": sum(g.get("files_scanned", 0) for g in groups),
                                       "project": self.store.root,
                                       "scope": (("selected recording" if len(files) == 1
                                                  else "selected recordings") if focused else "matched archive"),
                                       "current_session_exclusion": ("not_applied_focused" if focused else
                                                                     "configured" if excluded else "unknown"),
                                       "interpretation": interpretation,
                                       **({"allocation": self.allocation} if self.allocation else {}),
                                       "signature": digest([g.get("snapshot", []) for g in groups])}

    def session_coverage(self):
        """Loaded recordings' coverage in target-history form, so inspect reuses this scan."""
        state = self.coverage.get("recordings", {})
        if state.get("state") == "unavailable":
            return {"state": "unavailable", "reason": state.get("error")}
        groups, scope = self.scan_groups, self.scan_scope
        partial = not scope.get("discovery_complete", True) or any(
            not g.get("scan_complete", True) or not g.get("text_complete", True) for g in groups)
        return {**{k: v for k, v in scope.items() if k != "snapshot"}, "groups": groups,
                "state": "partial" if partial else "searched", "excluded_sessions": sorted(self.scan_excluded),
                "current_session_exclusion": "configured" if self.scan_excluded else "unknown; pass --exclude-session",
                "recordings_excluded": max(0, getattr(self, "scan_count", len(self.recordings)) - len(self.recordings)),
                "independent_sessions": len({e.get("independent_session") for r in self.recordings
                                             for e in r["events"][:1]}),
                **({"allocation": self.allocation} if self.allocation else {})}
