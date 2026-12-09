"""Post-scan deduplication, ancestry, lane, and call/result linking for ``reader``."""
from . import antigravity


def dedup_events(events, scope):
    """Merge records that prove the same message; distinct representations stay."""
    def same(a, b):
        return a.get("text_hash") and a.get("text_hash") == b.get("text_hash")

    groups = {}
    for e in events:
        if e["kind"] in ("user_message", "assistant_message") and e.get("external_message_id"):
            groups.setdefault((e["kind"], e["external_message_id"]), []).append(e)
    removed = set()
    for group in groups.values():
        if len(group) < 2:
            continue
        if all(same(group[0], other) for other in group[1:]):
            for other in group[1:]:
                removed.add(id(other))
                scope["duplicates_skipped"] += 1
        else:
            scope["representation_variants"] += len(group) - 1
            scope["mixed_representations"] = True
    # Without IDs, only an adjacent echo with the same parent/turn and text is proven.
    previous = None
    for e in events:
        if e["kind"] in ("user_message", "assistant_message") and not e.get("external_message_id"):
            previous_parent = previous and (previous.get("external_parent_id") or previous.get("external_turn_id"))
            current_parent = e.get("external_parent_id") or e.get("external_turn_id")
            if (previous is not None and previous["kind"] == e["kind"] and same(previous, e)
                    and previous_parent and previous_parent == current_parent):
                removed.add(id(e))
                scope["duplicates_skipped"] += 1
                continue
        previous = e
    # Declared representations of one message: consecutive messages of one kind with identical
    # text, different representation labels and at most one message id. Keep the id-bearing row.
    last = None
    for e in events:
        if e["kind"] not in ("user_message", "assistant_message") or id(e) in removed:
            continue
        if (last is not None and last["kind"] == e["kind"] and same(last, e)
                and last.get("representation") and e.get("representation")
                and last["representation"] != e["representation"]
                and not (last.get("external_message_id") and e.get("external_message_id"))):
            removed.add(id(last if e.get("external_message_id") else e))
            scope["duplicates_skipped"] += 1
            last = None
            continue
        last = e
    return [e for e in events if id(e) not in removed] if removed else events


def link_events(events, profile, scope):
    """Resolve ancestry, turns, lanes, branches, and call/result pairs on ``events`` in place."""
    calls = {}
    by_mid = {}
    for e in events:
        mid = e.get("external_message_id")
        if mid:
            by_mid.setdefault(mid, []).append(e)

    def representative(group):
        for kind in ("user_message", "assistant_message", "summary", "tool_result", "tool_call"):
            found = next((x for x in group if x["kind"] == kind), None)
            if found is not None:
                return found
        return group[0]

    # Groups are complete here and kinds never change, so each group's representative
    # and ambiguity are fixed: compute them once instead of on every ancestry step.
    rep_by_mid = {mid: representative(group) for mid, group in by_mid.items()}
    ambiguous_mids = {mid for mid, group in by_mid.items()
                      if len({item.get("ref", {}).get("offset") for item in group}) > 1}
    ancestry_cache = {}

    def walk(start):
        """Full walk from one parent id; used where the walk meets a cycle."""
        chain, seen, parent = [], set(), start
        while parent:
            if parent in seen:
                found = (chain, "cycle")
                ancestry_cache[start] = found
                return found
            seen.add(parent)
            if parent not in rep_by_mid:
                found = (chain, "missing")
                ancestry_cache[start] = found
                return found
            if parent in ambiguous_mids:
                # The same native message ID at different records is not one proven ancestor.
                found = (chain, "ambiguous")
                ancestry_cache[start] = found
                return found
            event = rep_by_mid[parent]
            chain.append(event)
            parent = event.get("external_parent_id")
        found = (chain, "root")
        ancestry_cache[start] = found
        return found

    def ancestry(e):
        """Nearest-first recorded ancestors and whether the chain reached a root."""
        start = e.get("external_parent_id")
        if not start:
            return [], "root"
        if start in ancestry_cache:
            return ancestry_cache[start]
        path, seen, parent = [], set(), start
        while True:
            if parent in ancestry_cache:
                tail = ancestry_cache[parent]
                break
            if parent in seen:
                return walk(start)
            seen.add(parent)
            if parent not in rep_by_mid:
                tail = ([], "missing")
                break
            if parent in ambiguous_mids:
                tail = ([], "ambiguous")
                break
            path.append(parent)
            parent = rep_by_mid[parent].get("external_parent_id")
            if not parent:
                tail = ([], "root")
                break
        chain, status = tail
        if not path:
            ancestry_cache[start] = tail
        for mid in reversed(path):
            chain = [rep_by_mid[mid]] + chain
            ancestry_cache[mid] = (chain, status)
        return ancestry_cache[start]

    def human_user(x):
        return (x.get("kind") == "user_message" and x.get("origin", "human") == "human"
                and not x.get("parent_session"))

    def turn_id(x):
        return x.get("external_turn_id") or x.get("external_message_id") or \
            f"{x['ref']['offset']}:{x['ref'].get('item', 0)}"

    current_turn = None
    for e in events:
        chain, status = ancestry(e)
        if status in ("missing", "cycle", "ambiguous"):
            scope["ancestry_unknown"] += 1
            if status == "cycle":
                scope["ancestry_cycles"] += 1
            if status == "ambiguous":
                scope["ancestry_ambiguous"] = scope.get("ancestry_ambiguous", 0) + 1
        own = e if e.get("kind") == "user_message" else None
        candidates = ([own] if own is not None else []) + chain
        request = next((x for x in candidates if x.get("kind") == "user_message"), None)
        human_request = next((x for x in candidates if human_user(x)), None)
        chosen = human_request or request
        if human_request is not None:
            e["request_origin"] = "human"
        elif request is not None:
            e["request_origin"] = "harness" if request.get("origin") == "harness" else "delegated"
        else:
            e["request_origin"] = "unknown"
        if chosen is not None:
            e["request_ref"] = chosen["ref"]
            e["request_basis"] = ("self" if chosen is e else "unresolved_ancestry"
                                  if status in ("missing", "cycle", "ambiguous") else "recorded_ancestry")
            e["turn"] = turn_id(chosen)
            e["turn_basis"] = "self" if chosen is e else ("unresolved_ancestry"
                                                          if status in ("missing", "cycle", "ambiguous")
                                                          else "recorded_ancestry")
        elif e.get("external_turn_id"):
            e["turn"] = e["external_turn_id"]
            e["turn_basis"] = "recorded_turn"
            e["request_basis"] = "recorded_turn" if status == "root" else status
        elif status == "root" and current_turn is not None:
            e["turn"] = current_turn
            e["turn_basis"] = "record_order"
            e["request_basis"] = "record_order"
        else:
            e["turn"] = None
            e["turn_basis"] = "unresolved_ancestry" if status in ("missing", "cycle", "ambiguous") else "record_order"
            e["request_basis"] = status if status in ("missing", "cycle", "ambiguous") else "unresolved"
        parent_message = rep_by_mid.get(e.get("external_parent_id")) if e.get("external_parent_id") else None
        if own is not None and human_user(own):
            if parent_message is not None and parent_message.get("kind") != "user_message" and parent_message.get("lane"):
                lane, lane_basis = parent_message["lane"], "continued_exchange"
            else:
                lane, lane_basis = turn_id(own), "self"
        elif human_request is not None:
            lane, lane_basis = human_request.get("lane") or turn_id(human_request), "recorded_ancestry"
        elif request is not None:
            lane, lane_basis = request.get("lane") or turn_id(request), "recorded_ancestry"
        else:
            lane, lane_basis = turn_id(e), "unresolved"
        e["lane"], e["lane_basis"] = lane, lane_basis
        exchange_root = human_request or request
        branch_basis = "self"
        if exchange_root is None:
            branch_key = turn_id(e)
            branch_basis = "unresolved"
        elif exchange_root is e:
            branch_key = turn_id(e)
        else:
            at = next((index for index, item in enumerate(chain)
                       if item is exchange_root or (item.get("external_message_id")
                                                    and item.get("external_message_id") == exchange_root.get("external_message_id"))), None)
            if at is None:
                branch_key, branch_basis = turn_id(e), "unresolved_ancestry"
            elif at == 0:
                branch_key = turn_id(e)
            else:
                branch_key, branch_basis = turn_id(chain[at - 1]), "recorded_ancestry"
        e["branch"], e["branch_basis"] = branch_key, branch_basis
        e["message_id"] = e.get("external_message_id") or turn_id(e)
        e["ancestry_status"] = status if e.get("external_parent_id") else "root"
        e["ancestry_depth"] = len(chain)
        if e.get("external_message_id"):
            e["message_ambiguous"] = e["external_message_id"] in ambiguous_mids
            if e["message_ambiguous"]:
                scope["ambiguous_message_ids"] = scope.get("ambiguous_message_ids", 0) + 1
        if own is not None and human_user(own):
            current_turn = turn_id(own)
        if e["kind"] == "tool_call" and e.get("call_id"):
            calls.setdefault(e["call_id"], []).append(e)
    scope["ambiguous_call_ids"] += sum(len(v) > 1 for v in calls.values())
    result_parents = {e["external_message_id"]: e.get("external_parent_id") for e in events
                      if e["kind"] == "tool_result" and e.get("external_message_id")}

    def recorded_under(result, message_id):
        parent, seen = result.get("external_parent_id"), set()
        while parent and parent != message_id and parent in result_parents and parent not in seen:
            seen.add(parent)
            parent = result_parents[parent]
        return parent == message_id

    def link(call, result):
        if profile and profile["harness"] == "antigravity" and call.get("operation") == "command":
            evidence = result.pop("_ag_evidence", None)
            legacy_code = result.pop("_ag_exit_code", None)
            legacy_spawn = result.pop("_ag_spawn_failed", None)
            if evidence is None:
                evidence = (legacy_code, bool(legacy_spawn)) if (legacy_code is not None or legacy_spawn) else (None, False)
            code, outcome = antigravity.command_result(evidence, result.get("outcome"))
            result["outcome"] = outcome
            if code is not None:
                result["exit_code"] = code
            else:
                result.pop("exit_code", None)
        else:
            result.pop("_ag_evidence", None)
            result.pop("_ag_exit_code", None)
            result.pop("_ag_spawn_failed", None)
        call["result_ref"] = result["ref"]
        call["outcome"] = result["outcome"]
        if "exit_code" in result:
            call["exit_code"] = result["exit_code"]
        result["call_ref"] = call["ref"]
        for k in ("operation", "tool", "path", "path_raw", "path_location", "command", "request_ref",
                  "request_basis", "request_origin", "turn", "lane"):
            if k in call:
                result[k] = call[k]

    if profile and profile.get("pairing") == "positional":
        pending, batch_offset, batch_tail = [], None, None
        for e in events:
            in_tail = e["ref"].get("line") is None
            if batch_tail is not None and in_tail != batch_tail:
                pending, batch_offset, batch_tail = [], None, None
            if e["kind"] == "tool_call":
                if e["byte_offset"] != batch_offset:
                    pending, batch_offset, batch_tail = [], e["byte_offset"], in_tail
                pending.append(e)
            elif e["kind"] == "tool_result":
                if pending and pending[0]["order"] <= e["order"]:
                    link(pending.pop(0), e)
                else:
                    e.pop("_ag_evidence", None)
                    e.pop("_ag_exit_code", None)
                    e.pop("_ag_spawn_failed", None)
                    scope["unpaired_results"] += 1
            elif e["kind"] in ("user_message", "assistant_message", "reasoning", "gap") and e["byte_offset"] != batch_offset:
                pending, batch_offset, batch_tail = [], None, None
    else:
        for e in events:
            if e["kind"] != "tool_result":
                continue
            candidates = calls.get(e.get("call_id"), [])
            if len(candidates) == 1 and candidates[0]["order"] <= e["order"]:
                call = candidates[0]
                if "result_ref" in call or (e.get("external_parent_id") and call.get("external_message_id")
                                            and not recorded_under(e, call["external_message_id"])):
                    e.pop("_ag_evidence", None)
                    e.pop("_ag_exit_code", None)
                    e.pop("_ag_spawn_failed", None)
                    scope["unpaired_results"] += 1
                    continue
                link(call, e)
            else:
                e.pop("_ag_evidence", None)
                e.pop("_ag_exit_code", None)
                e.pop("_ag_spawn_failed", None)
                scope["unpaired_results"] += 1
    scope["calls_without_result"] += sum(e["kind"] == "tool_call" and "result_ref" not in e for e in events)
