"""Core Packet scanning and lead-matching logic for ``investigate``."""
import hashlib
import json

from ..core.budget import check
from ..facts import error_signatures, message_segments, reconciliation
from ..ingest.antigravity import strip_timestamp_preamble as _strip_ag_preamble
from ..ingest.projection import human
from . import commit_rank, evidence_candidates
from .investigate_text import (
    CATEGORIES,
    CHOICE,
    FINDING,
    MATCHED,
    REQUIRE,
    _failure_excerpt,
    _key,
    _lead_text,
    _noisy_failure,
    clip_span,
    excerpt,
    lead_id,
    locator,
    noise,
    prose,
)
from .target_history import CORRECTION


class PacketCore:
    def __init__(self, providers, goal, paths, errors, active=None, seeds=None):
        self.providers = providers
        self.goal, self.paths, self.errors = goal, paths, errors
        self.words = commit_rank.terms(goal) if goal else []
        self.seeds = seeds if seeds is not None else evidence_candidates.unique(
            [evidence_candidates.seed("path", p, "path") for p in paths] + evidence_candidates.error_seeds(errors))
        self.active = active
        self.suppressed = {}
        self.leads = {}
        # Internal per-lead facts, never emitted: exchange key, prose digest, unmatched-outside-repo flag.
        self.exchange, self.digests, self.pending, self.requests = {}, {}, set(), {}
        self.prior, self.seed_coverage = [], {}

    def suppress(self, reason):
        self.suppressed[reason] = self.suppressed.get(reason, 0) + 1

    def match(self, text, op_paths=()):
        """(match_bases, matched values, goal hits) of one text against seeds and goal words."""
        flat = " ".join(str(text or "").split())
        low = flat.lower()
        bases, matched = [], []
        families = shas = None
        for item in self.seeds:
            kind, value = item["kind"], item["value"]
            base = None
            if kind == "path":
                if value in flat:
                    base = "path" if item["seed_basis"] in evidence_candidates.EXACT_BASES else "resolved"
                elif value in op_paths:
                    base = "path_activity"
            elif kind == "error_exact":
                base = "error" if value.lower() in low else None
            elif kind == "error_family":
                if families is None:
                    families = {f for _, f in error_signatures.signature(text)}
                base = "error" if value in families else None
            elif kind == "sha":
                if shas is None:
                    shas = {v for k, v in evidence_candidates.features(low) if k == "sha"}
                base = "sha" if any(value.startswith(sha) for sha in shas) else None
            if base is None:
                continue
            if base not in bases:
                bases.append(base)
            if value not in matched and len(matched) < MATCHED:
                matched.append(value)
        hits = sum(w in low for w in self.words)
        if hits:
            bases.append("goal")
        return bases, matched, hits

    def add(self, event, category, kind, evidence, text, match=None, recording=None, op_paths=(),
            relations=None, extra=None, active=False, span=None, context=None):
        """One lead. ``span`` = (segment, raw text) the excerpt clips; ``context`` = text matched for relevance."""
        ref = event["ref"]
        key = _key(ref)
        bases, matched, hits = self.match(context if context is not None else text, op_paths)
        applicability = self.applicability(recording)
        unmatched = not bases
        if unmatched:
            bases = ["repo_context"]
        lead = self.leads.get(key)
        if lead is None:
            if unmatched and applicability != "repository":
                self.pending.add(key)  # kept only if one-hop expansion reaches it (D132)
            self.exchange[key] = ((recording or {}).get("file"), _key(event.get("request_ref") or ref))
            self.requests[key] = ((recording or {}).get("file"), event.get("request_ref") or ref)
            lead = self.leads[key] = {
                "section": "lead", "id": lead_id(ref), "categories": [], "kinds": [], "excerpt": excerpt(text, match),
                "evidence": evidence, "applicability": applicability, "match_bases": bases, "matched": matched,
                "goal_hits": hits,
                "session": event.get("session") or (recording or {}).get("session"),
                "lane": event.get("lane"), "timestamp": event.get("timestamp"), "ref": locator(ref),
                "relations": {}}
            if span is not None:
                segment, raw = span
                self.digests[key] = hashlib.sha256(raw.encode()).hexdigest()
                lead["excerpt"], start, end = clip_span(raw, match)
                base = message_segments.offset(event) + segment.start
                lead.update(segment_id=message_segments.segment_id(event, segment), span=[base + start, base + end])
                if not message_segments.complete(event):
                    lead["partial"] = True
            if active:
                lead["active_context"] = True
        if category not in lead["categories"]:
            lead["categories"].append(category)
            lead["kinds"].append(kind)
        lead["relations"].update(relations or {})
        lead.update(extra or {})

    def add_plugin_leads(self, plugin_leads):
        """Merge active Fact-Plugin leads (evidence='plugin:<name>'); suppress superseded/rejected."""
        for item in plugin_leads or ():
            status = item.get("status", "active")
            if status != "active":
                self.suppress(f"plugin_{status}")
                continue
            category = item.get("category")
            text = (item.get("text") or "").strip()
            plugin_name = item.get("plugin") or "plugin"
            if category not in CATEGORIES or not text:
                continue
            paths = list(item.get("paths") or ())
            bases, matched, hits = self.match(text, paths)
            if not bases:
                bases = ["repo_context"]
            if not matched and paths:
                matched = paths[:MATCHED]
            ref_val = item.get("cite")
            if not ref_val:
                raw_ref = item.get("ref")
                ref_val = locator(raw_ref) if isinstance(raw_ref, dict) else str(raw_ref or f"plugin:{plugin_name}")
            key = (f"plugin:{plugin_name}", category, ref_val, text)
            if key in self.leads:
                continue
            lid = "lead:plugin:" + hashlib.sha256(
                json.dumps([plugin_name, category, ref_val, text], separators=(",", ":")).encode()
            ).hexdigest()[:16]
            self.leads[key] = {
                "section": "lead",
                "id": lid,
                "categories": [category],
                "kinds": [f"plugin_{category}"],
                "excerpt": excerpt(text),
                "evidence": f"plugin:{plugin_name}",
                "applicability": "repository",
                "match_bases": bases,
                "matched": matched,
                "goal_hits": hits,
                "session": item.get("session"),
                "lane": None,
                "timestamp": item.get("timestamp"),
                "ref": ref_val,
                "relations": {},
            }

    def applicability(self, recording):
        root = (recording or {}).get("root")
        if not root:
            return "scope_unknown"
        from ..ingest.discovery import normalized_root
        if normalized_root(root) == normalized_root(self.providers.store.root):
            return "repository"
        return "historical_root"

    def scan(self, recordings, operations, witnesses, checkpoints, summary_items=(), summaries=(),
             active=False, deadline=None):
        by_ref = {}
        for recording in recordings:
            for event in recording["events"]:
                by_ref[_key(event["ref"])] = event
        turn_paths = {}
        for op in operations:
            if op.get("path"):
                turn_paths.setdefault((op.get("recording_id"), op.get("turn")), set()).add(op.get("repo_path") or op["path"])
        files = {r["file"]: r for r in recordings}
        for recording in recordings:
            humans = [e for e in recording["events"] if human(e)]
            assistant_last = {}
            for index, event in enumerate(recording["events"]):
                if index % 500 == 0:
                    check()
                kind = event["kind"]
                if kind not in ("user_message", "assistant_message"):
                    continue
                text = prose(event)
                spans = message_segments.prose_spans(event)
                context = message_segments.visible_lines(event.get("text"))

                def first(pattern, limit=None):
                    for item in spans:
                        found = pattern.search(item[1][:limit] if limit else item[1])
                        if found:
                            return item, found
                    return None, None
                if kind == "user_message":
                    if not human(event):
                        continue
                    reason = noise(text)
                    if reason:
                        self.suppress(reason)
                        continue
                    if active and self.active is not None:
                        continue  # active humans feed the task view only
                    paths = turn_paths.get((recording["file"], event.get("turn")), ())
                    prior = assistant_last.get(event.get("lane"))
                    embedded = [message_segments.segment_id(event, s) for s in message_segments.parse(event.get("text"))
                                if s.kind == "reference"]
                    linked = {"references": embedded[:5]} if embedded else {}
                    if CORRECTION.search(text[:300]) and prior is not None:
                        self.add(event, "pitfall", "correction", "human", text, recording=recording, op_paths=paths,
                                 relations={"corrects": locator(prior["ref"]), **linked},
                                 span=spans[0] if spans else None, context=context)
                    span, found = first(REQUIRE)
                    if found:
                        self.add(event, "invariant", "human_requirement", "human", text, found, recording, paths,
                                 relations=linked, span=span, context=context)
                    span, found = first(CHOICE)
                    if found:
                        self.add(event, "decision", "human_choice", "human", text, found, recording, paths,
                                 relations=linked, span=span, context=context)
                else:
                    if not text:
                        continue
                    assistant_last[event.get("lane")] = event
                    if not active and noise(text) is None:
                        paths = turn_paths.get((recording["file"], event.get("turn")), ())
                        span, found = first(FINDING)
                        if found:
                            self.add(event, "pitfall", "assistant_finding", "assistant_claim", text, found, recording,
                                     paths, span=span, context=context)
                    span, found = first(CHOICE)
                    if found and not active:
                        later = next((h for h in humans if h.get("lane") == event.get("lane")
                                      and h["order"] > event["order"]), None)
                        relations = {}
                        if later is not None and CORRECTION.search(prose(later)[:300]):
                            relations["later_rejection"] = locator(later["ref"])
                        self.add(event, "decision", "assistant_proposal", "assistant_claim", text, found, recording,
                                 turn_paths.get((recording["file"], event.get("turn")), ()), relations,
                                 span=span, context=context)
        seen_ops = set()
        for op in operations:
            if op.get("outcome") != "failed" or op.get("operation_id") in seen_ops:
                continue
            seen_ops.add(op.get("operation_id"))
            event = by_ref.get(_key(op.get("result_ref"))) or by_ref.get(_key(op.get("call_ref")))
            if event is None:
                continue
            result = by_ref.get(_key(op.get("result_ref")))
            raw_text = result.get("text") if result else ""
            if op.get("harness") == "antigravity" or (event is not None and event.get("harness") == "antigravity"):
                raw_text = _strip_ag_preamble(raw_text)
            detail = message_segments.visible(raw_text)
            if not detail and op.get("exit_code") == 1:
                self.suppress("empty_nonzero_exit")  # grep/diff style "no match", not a failure lead
                continue
            noisy = _noisy_failure(op, detail)
            if noisy:
                self.suppress(noisy)
                continue
            what = " ".join(str(op.get("command") or op.get("path") or op.get("action") or "").split())
            text = f"{op.get('tool') or op.get('action')} failed: {_failure_excerpt(detail)} | {what[:120]}"
            self.add(event, "pitfall", "failed_operation", "tool_observation", text,
                     context=message_segments.visible_lines(result.get("text") if result else "") + "\n" + text,
                     recording=files.get(op.get("recording_id")), op_paths={op.get("repo_path"), op.get("path")},
                     active=active,
                     extra={"path": op.get("path")} if op.get("path") else None)
        items_by_summary = {}
        for item in summary_items:
            items_by_summary.setdefault(item.get("summary_id"), []).append(item)
        summary_by_event = {}
        checkpoint_twins = set()
        for summary in summaries:
            summary_by_event[(summary.get("recording_id"), summary.get("event_id"))] = summary
            if summary.get("physical_kind") == "checkpoint" and summary.get("twin_key"):
                checkpoint_twins.add(summary["twin_key"])
        for checkpoint in checkpoints:
            event = by_ref.get(_key(checkpoint.get("publication_ref")))
            if event is None:
                continue
            summary = summary_by_event.get((checkpoint.get("recording_id"), checkpoint.get("publication_event_id")))
            items = items_by_summary.get(summary.get("summary_id"), []) if summary else []
            text = _lead_text(items) if items else ""
            if not text:
                claims = reconciliation.claims_for(checkpoint)
                text = "; ".join(c.get("excerpt") or str(c.get("value")) for c in claims[:3]) or prose(event)
            extra = {"boundary_status": checkpoint.get("boundary_status"),
                     "selection": "structured_checkpoint"}
            if summary:
                extra.update({"summary_id": summary.get("summary_id"),
                              "representation": summary.get("representation"),
                              "installation": summary.get("installation")})
            self.add(event, "task", "checkpoint_claim", "checkpoint_claim", text,
                     recording=files.get(checkpoint.get("recording_id")), active=active, extra=extra)
        if not active:
            for summary in summaries:
                if summary.get("physical_kind") in ("compact_boundary", "checkpoint"):
                    continue
                if summary.get("installation") not in ("canonical_compaction", "canonical_summary"):
                    continue
                if summary.get("twin_key") and summary.get("twin_key") in checkpoint_twins:
                    continue
                event = by_ref.get(_key(summary.get("ref")))
                items = items_by_summary.get(summary.get("summary_id"), [])
                text = _lead_text(items, prefer_turn=True)
                if event is None or not text:
                    continue
                selection = ("rendered_shadow_without_structured_twin"
                             if summary.get("representation") == "rendered_markdown"
                             else "native_summary")
                self.add(event, "task", "summary_claim", "summary_claim", text,
                         recording=files.get(summary.get("recording_id")),
                         context=prose(event),
                         extra={"summary_id": summary.get("summary_id"),
                                "representation": summary.get("representation"),
                                "producer": summary.get("producer"),
                                "installation": summary.get("installation"),
                                "selection": selection})
        if not active:
            for recording in recordings:
                self.unfinished(recording, operations, witnesses)
            self.expand(operations, witnesses)
