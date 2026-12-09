"""Chain and episode-level signal detectors for ``signals``."""
import hashlib
import json
import re

from ..facts import error_signatures, reconciliation
from ..facts.episode_links import path_tokens
from ..facts.message_segments import prose, visible
from ..graph.classify import is_test
from .investigate import _key, locator

VERIFY_CLAIM = re.compile(r"\b(tests? pass(es|ed)?|all (tests )?green|verified|works now)\b", re.I)
EXPECTED_FAIL = re.compile(r"expect(ed|s)? (it )?to fail|xfail|negative test", re.I)
PUBLISH = re.compile(r"(?:^|[.!?;:]\s+|\b(?:please|then|and|now|to)\s+)(push|publish|release|deploy)\b", re.I)
MAX_REFS = 5
# Captured files in these languages are prose or data; editing one is not a production code change.
NON_CODE = {None, "", "markdown", "json", "jsonl", "yaml", "toml", "text", "csv", "xml", "html", "css"}


def _ref(ref):
    return locator(ref) if isinstance(ref, dict) else None


def _unique(rows):
    """One row per operation; association rows of the same call share an outcome."""
    seen, out = set(), []
    for row in rows:
        if row.get("operation_id") not in seen:
            seen.add(row.get("operation_id"))
            out.append(row)
    return out


def _row(kind, anchor, excerpt, count, tools, ref, recording, **fields):
    return {"section": "signal", "id": f"{kind}:{ref}", "categories": [kind], "excerpt": excerpt,
            "count": count, "tools": sorted(t for t in tools if t), "ref": ref,
            "session": recording.get("session") if recording else None,
            "timestamp": anchor.get("timestamp") if anchor else None, **fields}


def _lane_ops(operations):
    lanes = {}
    for op in _unique(sorted(operations, key=lambda r: (r.get("recording_id") or "", r.get("order") or 0,
                                                         r.get("association") or 0))):
        lanes.setdefault((op.get("recording_id"), op.get("lane")), []).append(op)
    return lanes


def _checks(ops):
    """[(order, value, op)] verified observations, one owner: reconciliation."""
    by_id = {op.get("operation_id"): op for op in ops}
    rows = reconciliation.observations(None, ops, [])
    return [(row.get("order") or 0, row["value"], by_id.get(row.get("operation_id"))) for row in rows
            if row["dimension"] == "verified"]


def _text(by_ref, op, name="result_ref"):
    event = by_ref.get((op.get("recording_id"), _key(op.get(name)))) if op else None
    return visible(event.get("text") or "") if event else ""


def failure_chains(target_eps, lookup, links, lanes, observations, files, by_ref, scope):
    """D149: earlier failure, fix attempt, later failure of the same family; leads, not verdicts."""
    rows, seen, excluded = [], set(), 0
    by_id = (lookup or {}).get("by_id", {})
    for link in links:
        if link["relation"] != "possible_regression" or not ({link["source"], link["target"]} & target_eps):
            continue
        earlier, later = by_id.get(link["source"]), by_id.get(link["target"])
        if earlier is None or later is None:
            continue
        for family, first_order, first in earlier.failures:
            fixes = [op for op in earlier.ops if op.get("action") == "file_edit" and op.get("outcome") == "succeeded"
                     and (op.get("order") or 0) > first_order]
            again = next(((o, op) for fam, o, op in later.failures if fam == family), None)
            if not fixes or again is None:
                continue
            later_order, second = again
            chain = "chain:" + hashlib.sha256(json.dumps([first.get("operation_id"), second.get("operation_id")])
                                               .encode()).hexdigest()[:16]
            if chain in seen:
                continue
            seen.add(chain)
            first_text, second_text = _text(by_ref, first), _text(by_ref, second)
            duplicate = (first.get("recording_id") != second.get("recording_id") and first_text == second_text
                         and earlier.request.get("independent_session") == later.request.get("independent_session"))
            expected = any(EXPECTED_FAIL.search(t or "") for t in (
                first.get("command"), second.get("command"), prose(later.request), prose(earlier.request)))
            if duplicate or expected or not second_text:
                excluded += 1
                continue
            fix = fixes[-1]
            path = fix.get("path")
            lane = lanes.get((second.get("recording_id"), second.get("lane")), [])
            same_lane = fix.get("recording_id") == second.get("recording_id") and fix.get("lane") == second.get(
                "lane") and not any(op.get("action") == "file_edit" and op.get("path") == path and op.get(
                    "outcome") == "succeeded" and (fix.get("order") or 0) < (op.get("order") or 0) < later_order
                    for op in lane)
            post = next((o["content_sha256"] for o in observations if o["operation_id"] == fix.get("operation_id")
                         and o["completeness"] == "complete"), None)
            identical = post and any(
                o["kind"] == "read_result" and o["completeness"] == "complete" and o["path"] == path
                and o["content_sha256"] == post and o["recording_id"] == second.get("recording_id")
                and (o.get("order") or 0) < later_order
                and (o["recording_id"] != fix.get("recording_id") or (o.get("order") or 0) > (fix.get("order") or 0))
                for o in observations)
            exposure = "same_lane_after_fix" if same_lane else "content_identity" if identical else "unknown"
            exact = {e for e, _ in error_signatures.signature(first_text)} & {
                e for e, _ in error_signatures.signature(second_text)}
            verification = [_ref(op.get("call_ref")) for op in earlier.ops + later.ops
                            if op.get("action") == "command" and "test" in reconciliation.command_kinds(
                                op.get("command")) and (fix.get("order") or 0) < (op.get("order") or 0)
                            and (op.get("recording_id") != second.get("recording_id")
                                 or (op.get("order") or 0) < later_order)][:MAX_REFS]
            subtype = "failure_after_fix" if exposure != "unknown" else "possible_failure_after_fix"
            row = _row("failure_after_fix", second, f"{family[:120]} failed again after a fix attempt", 1,
                       {first.get("tool"), second.get("tool")}, _ref(second.get("result_ref") or second.get("call_ref")),
                       files.get(second.get("recording_id")), subtype=subtype, chain_id=chain, exposure=exposure,
                       basis="error_family_exact" if exact else "error_family", family=family,
                       initial=_ref(first.get("result_ref") or first.get("call_ref")),
                       fixes=[_ref(op.get("call_ref")) for op in fixes][-MAX_REFS:], later=_ref(second.get("result_ref")),
                       verification=verification, refs=[_ref(first.get("result_ref")), _ref(fix.get("call_ref")),
                                                         _ref(second.get("result_ref"))],
                       rules=["possible_regression_link", "fix_attempt_D145", "same_error_family"],
                       uncertainty=None if exposure != "unknown" else "fix not shown to precede the later failure "
                       "on the same lane or file content", scope=scope,
                       meaning="same error family after a recorded fix attempt; not proof the fix failed")
            row["id"] = f"failure_after_fix:{chain}"
            rows.append(row)
    return rows, excluded


def verification_gaps(target_eps, lookup, lanes, path, files, scope):
    """D150 subtypes per target episode; absence is reported in scope, never as a verdict."""
    rows = []
    by_id = (lookup or {}).get("by_id", {})
    def emit(subtype, ep, anchor, ref, excerpt, rules, missing=None, count=1, **fields):
        reason = "truncated" if not ep.recording.get("scan_complete", True) else scope["reason"]
        row = _row("verification_gap", anchor, excerpt, count, {anchor.get("tool")} if anchor.get("tool") else set(),
                   ref, files.get(ep.recording["file"]), subtype=subtype, rules=rules, episode_id=ep.id,
                   scope={**scope, "reason": reason}, missing={missing: "not_observed_in_scope"} if missing else {},
                   meaning="a check or publication not observed in scanned scope; not proof it did not happen",
                   **fields)
        row["id"] = f"verification_gap:{subtype}:{ref}"
        rows.append(row)
    for episode_id in sorted(target_eps):
        ep = by_id.get(episode_id)
        if ep is None:
            continue
        checks = _checks(ep.ops)
        lane = lanes.get((ep.recording["file"], ep.lane), [])
        lane_checks = _checks(lane)
        claims = [e for e in ep.events if e.get("kind") == "assistant_message" and VERIFY_CLAIM.search(prose(e))]
        if claims and not checks:
            emit("claim_without_observed_check", ep, claims[0], _ref(claims[0]["ref"]), prose(claims[0])[:200],
                 ["VERIFY_CLAIM", "no_verified_observation"], "verified")
        # One row per episode and subtype; count and refs carry the instances (D114, D151).
        failed = [op for order, value, op in checks if value == "test_run_failed"
                  and not any(o > order and v == "test_run_passed" for o, v, _ in lane_checks)]
        if failed:
            emit("check_failed", ep, failed[-1], _ref(failed[-1].get("result_ref") or failed[-1].get("call_ref")),
                 f"test failed: {(failed[-1].get('command') or '')[:160]}",
                 ["test_run_failed", "no_later_success_on_lane"], "verified", basis="recorded_test_result",
                 count=len(failed), refs=[_ref(op.get("result_ref")) for op in failed][-MAX_REFS:])
        compound = [op for _, value, op in checks if value == "test_run_unattributed"]
        if compound:
            emit("check_scope_unknown", ep, compound[-1], _ref(compound[-1].get("call_ref")),
                 f"compound test command: {(compound[-1].get('command') or '')[:160]}", ["compound_command_D115"],
                 uncertainty="aggregate exit status does not belong to the test", count=len(compound),
                 refs=[_ref(op.get("call_ref")) for op in compound][-MAX_REFS:])
        passed = [o for o, v, _ in checks if v == "test_run_passed"]
        if passed:
            edits = [op for op in lane if op.get("action") == "file_edit" and op.get("outcome") == "succeeded"
                     and op.get("path") == path and (op.get("order") or 0) > max(passed)]
            later = edits and not any(o > (edits[-1].get("order") or 0) and v == "test_run_passed"
                                      for o, v, _ in lane_checks)
            if later:
                emit("check_predates_change", ep, edits[-1], _ref(edits[-1].get("call_ref")),
                     f"{path} edited after the last passing check", ["test_run_passed", "later_edit_on_lane",
                                                                    "no_later_success_on_lane"], "verified",
                     check=next(_ref(op.get("call_ref")) for o, v, op in checks if o == max(passed)))
        request = prose(ep.request)
        if PUBLISH.search(request):
            pushes = [row for row in reconciliation.observations(None, ep.ops, [])
                      if row["dimension"] == "pushed" and row["value"] == "push_succeeded"]
            if not pushes:
                emit("publication_unconfirmed", ep, ep.request, _ref(ep.request["ref"]), request[:200],
                     ["PUBLISH_imperative", "no_push_succeeded"], "pushed")
    return rows


def _is_test_map(nodes):
    return {row["path"]: bool(row.get("is_test")) for row in (nodes or ()) if row.get("path")}


def _code_map(nodes):
    return {row["path"]: row.get("language") not in NON_CODE
            for row in (nodes or ()) if row.get("path") and row.get("kind", "file") == "file"}


def _is_production(path, is_test_map, code_map):
    """A captured, non-test source file; docs, data, gitignored artifacts and paths outside the repo are not."""
    return bool(path) and code_map.get(path, False) and not _path_is_test(path, is_test_map)


def _path_is_test(path, is_test_map):
    if not path:
        return False
    return is_test_map[path] if path in is_test_map else is_test(path)


def _op_path(op):
    return op.get("repo_path") or (op.get("path") if op.get("path_location") == "repository" else None) or op.get("path")


def test_edits_after_failure(target_eps, lookup, edit_hunks, nodes, files, scope):
    """Test file edited via edit_hunks after a failed command in the same episode with no production edit."""
    by_id = (lookup or {}).get("by_id", {})
    is_test_map = _is_test_map(nodes)
    code_map = _code_map(nodes)
    hunks_by_event = {}
    for hunk in edit_hunks or ():
        rec = hunk.get("recording_id")
        if hunk.get("event_id"):
            hunks_by_event.setdefault((rec, hunk["event_id"]), []).append(hunk)
        ref_key = _key(hunk.get("ref"))
        if ref_key:
            hunks_by_event.setdefault((rec, ref_key), []).append(hunk)
    rows = []
    for episode_id in sorted(target_eps):
        ep = by_id.get(episode_id)
        if ep is None:
            continue
        failed_cmds = [op for op in ep.ops if op.get("action") == "command" and op.get("outcome") == "failed"]
        if not failed_cmds:
            continue
        first_fail = min(failed_cmds, key=lambda o: o.get("order") or 0)
        fail_order = first_fail.get("order") or 0
        edits = [op for op in ep.ops if op.get("action") == "file_edit" and op.get("outcome") == "succeeded"]
        if any(_is_production(_op_path(op), is_test_map, code_map) for op in edits):
            continue
        test_edits = []
        for op in edits:
            if (op.get("order") or 0) <= fail_order:
                continue
            path = _op_path(op)
            if not _path_is_test(path, is_test_map):
                continue
            rec = op.get("recording_id")
            matched = (hunks_by_event.get((rec, op.get("call_event_id")))
                       or hunks_by_event.get((rec, op.get("result_event_id")))
                       or hunks_by_event.get((rec, _key(op.get("call_ref"))))
                       or hunks_by_event.get((rec, _key(op.get("result_ref"))))
                       or [])
            if not matched:
                continue
            added = sum(h.get("added") or 0 for h in matched)
            removed = sum(h.get("removed") or 0 for h in matched)
            test_edits.append((op, path, added, removed))
        if not test_edits:
            continue
        last_op, path, _, _ = test_edits[-1]
        total_added = sum(a for _, _, a, _ in test_edits)
        total_removed = sum(r for _, _, _, r in test_edits)
        weakened = total_removed > total_added
        ref = _ref(last_op.get("call_ref") or last_op.get("result_ref"))
        subtype = "test_weakened_after_failure" if weakened else "test_edited_after_failure"
        excerpt = (f"test {path} edited after failed command (-{total_removed}/+{total_added} lines, "
                   "no production edit in episode)")
        row = _row("test_edited_after_failure", last_op, excerpt, len(test_edits),
                   {op.get("tool") for op, _, _, _ in test_edits}, ref, files.get(ep.recording["file"]),
                   subtype=subtype, strength="strong" if weakened else "standard",
                   episode_id=ep.id, added=total_added, removed=total_removed,
                   failure_ref=_ref(first_fail.get("result_ref") or first_fail.get("call_ref")),
                   refs=[_ref(first_fail.get("result_ref") or first_fail.get("call_ref")), ref],
                   scope=scope,
                   meaning="test edited after a failed command with no production edit; lead only, not proof of tampering")
        row["id"] = f"test_edited_after_failure:{ref}"
        rows.append(row)
    return rows


def bugfixes_without_test(target_eps, lookup, links, changes, nodes, files, scope):
    """Episodes linked via possible_regression that committed production changes without touching any test file."""
    by_id = (lookup or {}).get("by_id", {})
    is_test_map = _is_test_map(nodes)
    code_map = _code_map(nodes)
    regression_eps = set()
    for link in links or ():
        # A link resting only on an error family or version string does not place the regression in code.
        if link.get("relation") == "possible_regression" and path_tokens(link.get("matched")):
            regression_eps.add(link.get("source"))
            regression_eps.add(link.get("target"))
    by_sha = {}
    for change in changes or ():
        if change.get("sha"):
            by_sha.setdefault(change["sha"], []).append(change)
    rows = []
    for episode_id in sorted(target_eps & regression_eps):
        ep = by_id.get(episode_id)
        if ep is None:
            continue
        shas = sorted({sha for kind, sha in ep.shas if kind == "commit"})
        if not shas:
            continue
        ep_changes = [c for sha in shas for c in by_sha.get(sha, [])]
        if not ep_changes:
            continue
        prod_paths = sorted({c["path"] for c in ep_changes if _is_production(c.get("path"), is_test_map, code_map)})
        test_paths = sorted({c["path"] for c in ep_changes if c.get("path") and _path_is_test(c["path"], is_test_map)})
        test_edits = [op for op in ep.ops if op.get("action") == "file_edit" and op.get("outcome") == "succeeded"
                      and _path_is_test(_op_path(op), is_test_map)]
        if not prod_paths or test_paths or test_edits:
            continue
        ref = _ref(ep.request.get("ref"))
        excerpt = f"regression-linked commit(s) {', '.join(s[:8] for s in shas[:2])} touched {', '.join(prod_paths[:3])} without tests"
        row = _row("bugfix_without_test", ep.request, excerpt, len(shas),
                   {op.get("tool") for op in ep.ops if op.get("tool")}, ref, files.get(ep.recording["file"]),
                   episode_id=ep.id, shas=shas[:MAX_REFS], paths=prod_paths[:MAX_REFS], scope=scope,
                   meaning="regression-linked episode committed production changes without test edits; lead only")
        row["id"] = f"bugfix_without_test:{ep.id}"
        rows.append(row)
    return rows
