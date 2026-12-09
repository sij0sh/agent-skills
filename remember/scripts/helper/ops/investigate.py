"""Investigate packet: four evidence views (pitfalls, invariants, task state, decisions) over loaded facts.

Providers own discovery, reads and budgets; this module only matches, classifies and orders.
Leads are bounded excerpts with refs, not accepted rules, lessons or task verdicts. Nothing is persisted.
"""
from ..facts import commit_links, episode_links, message_segments, operation_facts, reconciliation, slice_index
from . import commit_rank, evidence_candidates
from ..core.util import digest
from ..ingest.projection import human
from .investigate_packet import PacketCore
from .investigate_text import (  # noqa: F401
    ACK,
    ACTIVE_SHARE,
    CATEGORIES,
    CHOICE,
    COPIED,
    COPIES,
    EXCERPT,
    FINDING,
    MATCHED,
    REQUIRE,
    SEEDED,
    TIERS,
    _MISSING_FILE,
    _PROBE_CMD,
    _REAL_ERROR,
    _TRANSIENT_EDIT,
    _dimension_view,
    _failure_excerpt,
    _key,
    _last_complete,
    _lead_text,
    _newline_before,
    _noisy_failure,
    _record_length,
    clip_span,
    excerpt,
    frontier_arg,
    identify,
    lead_id,
    locator,
    noise,
    prose,
    read_active,
    tier,
)
from .target_history import relative


class Packet(PacketCore):

    def expand(self, operations, witnesses):
        """One hop (D132): leads in a seed-matched exchange gain `exchange`; with a seed commit, `commit`."""
        seeded = {}
        for key, lead in self.leads.items():
            if SEEDED & set(lead["match_bases"]):
                seeded.setdefault(self.exchange[key], lead["ref"])
        paths = {s["value"] for s in self.seeds if s["kind"] == "path"}
        for op in operations:
            if paths & {op.get("repo_path"), op.get("path")} and op.get("request_ref"):
                ref = op.get("call_ref") or op.get("result_ref")
                seeded.setdefault((op.get("recording_id"), _key(op["request_ref"])), locator(ref) if ref else None)
        shas = [s["value"] for s in self.seeds if s["kind"] == "sha"]
        committed = {}
        for link in witnesses:
            sha = link.get("sha") or ""
            if sha and link.get("request_ref") and any(sha.startswith(s) or s.startswith(sha) for s in shas):
                committed.setdefault((link.get("recording_id"), _key(link["request_ref"])), sha)
        for key, lead in self.leads.items():
            if tier(lead["match_bases"]) <= 1:
                continue
            exchange = self.exchange[key]
            base, via = (("commit", committed[exchange]) if exchange in committed else
                         ("exchange", seeded[exchange]) if exchange in seeded else (None, None))
            if base is None:
                continue
            lead["match_bases"] = [b for b in lead["match_bases"] if b != "repo_context"] + [base]
            if via and via != lead["ref"]:
                lead["via"] = via
            self.pending.discard(key)

    def link(self, providers):
        """Each lead's episode and up to three related episodes (D141)."""
        lookup, rows = providers.episodes, providers.tables.get("episode_links", [])
        for key, lead in self.leads.items():
            req = self.requests.get(key)
            if not req:
                continue
            episode = episode_links.episode_for(lookup, *req)
            if episode is None:
                continue
            lead["episode_id"] = episode
            related = episode_links.related(episode, rows, lookup["by_id"])
            if related:
                # Cite tokens like the lead's own ref: compact and accepted by show/trace.
                lead["related"] = [{**item, "target": locator(item["target"])} for item in related]

    def finish(self):
        """Drop unexpanded out-of-repo leads; collapse copied prose to the earliest recording (D134)."""
        for key in self.pending:
            self.leads.pop(key, None)
            self.suppress("scope_unknown_unmatched")
        self.pending.clear()
        groups = {}
        for key, lead in self.leads.items():
            if key in self.digests:
                groups.setdefault(self.digests[key], []).append(key)
        for keys in groups.values():
            if len({self.exchange[k][0] for k in keys}) < 2:
                continue
            keys.sort(key=lambda k: (self.leads[k].get("timestamp") or "", self.leads[k]["ref"]))
            keeper = self.leads[keys[0]]
            for key in keys[1:]:
                copy = self.leads.pop(key)
                if self.exchange[key][0] == self.exchange[keys[0]][0]:
                    self.leads[key] = copy  # same recording: not a copy
                    continue
                for category, kind in zip(copy["categories"], copy["kinds"]):
                    if category not in keeper["categories"]:
                        keeper["categories"].append(category)
                        keeper["kinds"].append(kind)
                keeper.setdefault("copies", [])
                if len(keeper["copies"]) < COPIES:
                    keeper["copies"].append(copy["ref"])
                self.suppress("copied_evidence")

    def unfinished(self, recording, operations, witnesses):
        """Last substantive request per lane whose own recorded work was edited but not verified or committed."""
        last = {}
        for event in recording["events"]:
            if human(event) and noise(prose(event)) is None:
                last[event.get("lane")] = event
        for request in last.values():
            dims = self.dimensions(recording, request, operations, witnesses)
            edited = dims["edited"]["outcome"] in ("succeeded", "mixed")
            open_ = not reconciliation.settled(dims["verified"]) and not reconciliation.settled(dims["committed"])
            key = _key(request["ref"])
            own = [o for o in operations if o.get("recording_id") == recording["file"]
                   and _key(o.get("request_ref")) == key]
            ended_failed = bool(own) and max(own, key=lambda o: o.get("order") or 0).get("outcome") == "failed"
            if edited and open_ or ended_failed:
                spans = message_segments.prose_spans(request)
                self.add(request, "task", "unverified_request", "human", prose(request),
                         span=spans[0] if spans else None, recording=recording, extra={"dimensions": _dimension_view(dims)})

    @staticmethod
    def dimensions(recording, request, operations, witnesses, checkpoints=()):
        key = _key(request["ref"])
        ops = [o for o in operations if o.get("recording_id") == recording["file"] and _key(o.get("request_ref")) == key]
        links = [w for w in witnesses if w.get("recording_id") == recording["file"] and _key(w.get("request_ref")) == key]
        observations = reconciliation.observations(request, ops, links, checkpoints)
        claims = [c for cp in checkpoints for c in reconciliation.claims_for(cp)]
        return reconciliation.summarize(observations, claims)

    def active_task(self, recording, state, cache):
        """The active branch's latest request with per-dimension observed/claimed/unknown states."""
        ops, _ = operation_facts.operations([recording], cache)
        checkpoints, _ = operation_facts.checkpoints([recording], cache)
        resolver = self.providers.resolver
        witnesses = commit_links.witnesses([recording], resolver, cache, resolver.repo(self.providers.store.root))
        if state["state"] == "active":
            requests = [e for e in recording["events"] if human(e) and noise(prose(e)) is None]
            if requests:
                request = requests[-1]
                lane = request.get("lane")
                cps = [c for c in checkpoints if c.get("lane") == lane]
                dims = self.dimensions(recording, request, ops, witnesses, cps)
                spans = message_segments.prose_spans(request)
                self.add(request, "task", "active_request", "human", prose(request), recording=recording,
                         span=spans[0] if spans else None,
                         active=True, extra={"dimensions": _dimension_view(dims)})
        self.scan([recording], [o for o in ops if o.get("outcome") == "failed"], witnesses, checkpoints, active=True)



def rank_key(lead):
    # The active request leads the task view; other active-session evidence is already in the agent's
    # context, so archive leads rank ahead of it.
    current = "active_request" in lead["kinds"]
    if current:
        return (-1,)
    applic = {"repository": 0, "historical_root": 1}.get(lead["applicability"], 2) + (3 if lead.get("active_context") else 0)
    direct = 0 if (lead["evidence"] in ("human", "tool_observation") or "assistant_finding" in lead["kinds"]) else 1
    raw_tool_only = lead["kinds"] == ["failed_operation"]
    flagged = bool(lead["relations"].get("corrects") or lead["relations"].get("later_rejection")
                   or "unverified_request" in lead["kinds"] or "assistant_finding" in lead["kinds"])
    return (applic, direct, tier(lead["match_bases"]), -lead["goal_hits"], raw_tool_only, not flagged)


def order(leads, prior):
    """Round robin: one lead per category (pitfall, invariant, task, decision), a repo-context slot,
    the strongest prior-work row, then further rounds preferring unseen recordings at equal rank."""
    pools = {}
    ranked = sorted(leads, key=lambda r: r["ref"])
    ranked.sort(key=lambda r: r.get("timestamp") or "", reverse=True)
    ranked.sort(key=rank_key)
    for lead in ranked:
        pools.setdefault(lead["categories"][0], []).append(lead)
    out, taken, prior = [], set(), list(prior)

    def pick(pool, seen):
        live = [lead for lead in pool if lead["id"] not in taken]
        if not live:
            return None
        best = rank_key(live[0])
        for lead in live:
            if rank_key(lead) != best:
                break
            if lead.get("session") not in seen:
                return lead
        return live[0]
    first = True
    while any(lead["id"] not in taken for pool in pools.values() for lead in pool) or prior:
        seen = set()
        round_rows = []
        for category in CATEGORIES:
            lead = pick(pools.get(category, []), seen)
            if lead:
                taken.add(lead["id"])
                seen.add(lead.get("session"))
                round_rows.append(lead)
        if first and not any(r["match_bases"] == ["repo_context"] for r in round_rows):
            extra = next((lead for lead in ranked if lead["id"] not in taken and lead["match_bases"] == ["repo_context"]), None)
            if extra:
                taken.add(extra["id"])
                round_rows.append(extra)
        out += round_rows
        if prior:
            out.append(prior.pop(0))
        first = False
    return out


def prior_work(goal, providers):
    """Ranked commits with every recorded request associated by witness ancestry (not newest timestamp)."""
    tables = providers.tables
    try:
        _, rows = commit_rank.rank(goal, tables.get("commits", []), tables.get("changes", []), [], [], providers.store.root)
    except ValueError:
        return []
    events = {_key(e.get("ref")): e for e in tables.get("events", []) if isinstance(e.get("ref"), dict)}
    asks = {}
    for link in tables.get("commit_links", []):
        request = events.get(_key(link.get("request_ref")))
        if link.get("sha") and request is not None and human(request):
            item = {"request": prose(request)[:200], "ref": locator(request["ref"]),
                    "basis": link.get("basis"), "confidence": link.get("confidence")}
            bucket = asks.setdefault(link["sha"], [])
            if item["ref"] not in {b["ref"] for b in bucket}:
                bucket.append(item)
    return [{"section": "prior_work", "id": "commit:" + row["sha"], "sha": row["sha"], "subject": row["subject"],
             "date": row["date"], "score": row["score"], "paths": row["paths"], "paths_more": row["paths_more"],
             "requests": asks.get(row["sha"], []), "ref": row["sha"]} for row in rows]


def views(leads, providers, sessions):
    out = {}
    recordings = providers.coverage.get("recordings", {})
    for category in CATEGORIES:
        eligible = sum(category in lead["categories"] for lead in leads)
        if eligible:
            state = "leads_found"
        elif not sessions:
            state = "not_searched"
        elif recordings.get("state") == "unavailable":
            state = "unavailable"
        else:
            state = "none_found_in_scanned_scope"
        out[category] = {"state": state, "eligible": eligible}
    return out


def plan():
    return [{"step": "frontier", "detail": "freeze active recording identity and last complete record"},
            {"step": "discover", "detail": "one project-matched discovery; investigate totals across harnesses"},
            {"step": "seed", "detail": "paths, renames, symbols, errors, prior-work commits, active request"},
            {"step": "schedule", "detail": "probe seed needles when over budget; match lane hits first, context lane age-diverse"},
            {"step": "git", "detail": "commits/changes for prior work; HEAD and worktree status for scope"},
            {"step": "classify", "detail": "pitfall, invariant, task, decision recognizers; noise suppressed"},
            {"step": "expand", "detail": "one hop: same exchange as a seed match, or a seed commit"},
            {"step": "order", "detail": "category rounds, repo-context slot, prior work after round one"}]


def git_scope(providers):
    resolver = providers.resolver
    root = resolver.repo(providers.store.root)
    if not root:
        return {"state": "unavailable"}
    head = (resolver.run(root, "rev-parse", "HEAD") or "").strip() or None
    status = resolver.run(root, "status", "--porcelain", "--untracked-files=no") or ""
    return {"head": head, "dirty_paths": len(status.splitlines()),
            "status_digest": digest(status)[:16], "basis": "observed at invocation; historical leads do not certify it"}


def validate_paths(paths):
    return [relative(p) for p in paths]


def seeds(providers, goal, paths, errors, prior, active=None, graph=None):
    """Retrieval seeds (D129) and their coverage: flags, renames, symbols, prior work, active request."""
    root = providers.resolver.repo(providers.store.root)
    found = evidence_candidates.path_seeds(paths, providers.resolver, root)
    found += evidence_candidates.error_seeds(errors)
    symbols, ambiguous = evidence_candidates.symbol_seeds(goal, graph)
    found += symbols + evidence_candidates.prior_seeds(prior)
    if active is not None:
        requests = [e for e in active["events"] if human(e) and noise(prose(e)) is None]
        if requests:
            found += evidence_candidates.text_seeds(prose(requests[-1]), providers.store.root)
    found = evidence_candidates.unique(found)
    by_basis = {}
    for item in found:
        by_basis[item["seed_basis"]] = by_basis.get(item["seed_basis"], 0) + 1
    return found, {"by_basis": by_basis, "symbols_ambiguous": ambiguous,
                   "symbols": "searched" if graph is not None else "not_searched"}


def _graph(providers, goal):
    """The repository graph for symbol seeds; None when no goal identifiers or no snapshot."""
    if providers.graph is None and goal and evidence_candidates._IDENT.search(goal):
        try:
            providers.load_graph()
        except (ValueError, OSError):
            return None
    return providers.graph


def collect(args, providers, deadline, goal, paths, errors, sessions=True, graph=None):
    """Shared lifecycle: freeze the active frontier, seed, one scheduled scan, classify. Returns (packet, active state)."""
    packet = Packet(providers, goal, paths, errors)
    packet.prior = prior_work(goal, providers) if goal else []
    if not sessions:
        return packet, {"state": "not_searched"}
    identity = identify(args, providers)
    state, active = identity, None
    if identity.get("file"):
        active, state = read_active(identity, args)
        providers.exclude_files = (identity["file"],)
        if active is not None:
            # The active read is charged to the same total allowance.
            args.max_scan_bytes = max(1, args.max_scan_bytes - state["bytes_read"])
    packet.active = active
    deadline.check()
    packet.seeds, packet.seed_coverage = seeds(providers, goal, paths, errors, packet.prior, active,
                                               graph if graph is not None else _graph(providers, goal))
    providers.needles = evidence_candidates.needles(packet.seeds)
    if getattr(args, "max_scan_bytes", 64 * 1024 * 1024) >= 10_000:
        try:
            goal_words = commit_rank.terms(goal) if goal else []
            seed_paths = [s["value"] for s in packet.seeds if s["kind"] == "path"]
            seed_shas = [s["value"] for s in packet.seeds if s["kind"] == "sha"]
            seed_errs = [s["value"] for s in packet.seeds if s["kind"] == "error_exact"]
            hits, _ = slice_index.recordings_for_investigate(
                args, providers, deadline, goal_words, seed_paths, seed_shas, seed_errs,
                exclude_files=providers.exclude_files,
            )
            if hits:
                providers.scheduled_hits = hits
        except (OSError, ValueError):
            pass
    providers.scheduled = True
    providers.load({"recordings", "operations", "checkpoints", "commit_links", "summaries"})
    deadline.check()
    tables = providers.tables
    packet.scan(providers.recordings, tables.get("operations", []), tables.get("commit_links", []),
                tables.get("checkpoints", []), tables.get("summary_items", []), tables.get("summaries", []))
    if providers.plugin_specs:
        deadline.check()
        providers.load_plugins(only_matching=True)
        if providers.plugin_leads:
            packet.add_plugin_leads(providers.plugin_leads)
    if active is not None:
        deadline.check()
        packet.active_task(active, state, providers.cache)
    packet.finish()
    providers.load({"episodes"})
    packet.link(providers)
    if goal:  # recordings now loaded: re-rank prior work with its witnessed requests
        packet.prior = prior_work(goal, providers)
    return packet, state


def frontier_token(state, active):
    if active is None or not state.get("end"):
        return None
    return f"{state['file']}@{state['end']}:{state['sha256']}"
