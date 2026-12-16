"""Deterministic commit telemetry and Vibe-Commit packet builder."""
from __future__ import annotations
import json
from pathlib import Path
import scan_facts
import validate
from git_facts import _git, changed_entries, resolve_commit, scan_parent_facts
from receipt_rules import evaluate_rules
from remember_bridge import RememberBridge, results_of
from remember_extract import (
    _analyze_trace, _compact_signal, _digest_prompts, _shrink_obj, _truncate,
)
def find_stale_blurbs(facts, files_data):
    entries = (files_data or {}).get("entries") or {}
    stale = []
    for item in [*facts.get("files", ()), *facts.get("referenceFiles", ())]:
        path = item.get("path")
        rec = entries.get(path)
        if not rec or rec.get("blobSha") != item.get("blobSha"):
            stale.append(path)
    return stale
def build_commit_packet(root, rev="HEAD", facts=None, map_data=None, files_data=None,
                        bridge=None, days=90, map_path=None, remember_bin=None):
    root = Path(root).resolve()
    legacy = facts is None
    if legacy:
        if bridge is None:
            bridge = RememberBridge(root, remember_bin=remember_bin)
        facts = scan_facts.strip_internal(
            scan_facts.scan_repo(root, days=days, bridge=bridge)
        )
    else:
        facts = scan_facts.strip_internal(facts)
    bridge_notes = list(bridge.notes) if (bridge is not None and bridge.available) else []
    if map_data is None:
        map_path = Path(map_path) if map_path else root / "docs" / "report-data" / "map.json"
        map_data = json.loads(map_path.read_text(encoding="utf-8")) if map_path.is_file() else {
            "schema": "inspector.map/1", "title": "", "summary": "",
            "capabilities": [], "flows": [], "takeaways": [], "glossary": [],
        }
    if files_data is None:
        files_path = root / "docs" / "report-data" / "files.json"
        files_data = (
            json.loads(files_path.read_text(encoding="utf-8"))
            if files_path.is_file() else None
        )
    stale_blurbs = find_stale_blurbs(facts, files_data)
    full_rev = resolve_commit(root, rev)
    if not full_rev:
        raise ValueError(f"Cannot resolve git revision: {rev}")
    parent = _git(root, "rev-parse", "--verify", f"{full_rev}^1")
    parent = parent.strip() if parent else None
    changed = changed_entries(root, full_rev, parent)
    parent_facts = scan_parent_facts(root, parent, days)
    cur_files = {f["path"]: f for f in facts["files"]}
    par_files = {f["path"]: f for f in parent_facts["files"]}
    cur_tests = {t["path"] for t in facts["tests"]}
    par_tests = {t["path"] for t in parent_facts["tests"]}
    cur_product, par_product = set(cur_files), set(par_files)
    cur_code_owner = cur_product | cur_tests
    par_code_owner = par_product | par_tests
    file_to_cap = {}
    for cap in map_data.get("capabilities", []):
        for path in cap.get("files", []):
            file_to_cap[path] = cap["id"]
    changed_paths = set()
    for entry in changed:
        changed_paths.add(entry["path"])
        if entry.get("old_path"):
            changed_paths.add(entry["old_path"])
    touched_product = sorted((changed_paths & cur_product) | (changed_paths & par_product))
    touched_tests = sorted((changed_paths & cur_tests) | (changed_paths & par_tests))
    product_entries = [
        e for e in changed
        if e["path"] in cur_product or e["path"] in par_product
        or e.get("old_path") in cur_product or e.get("old_path") in par_product
    ]
    code_entries = [
        e for e in changed
        if e["path"] in cur_code_owner or e["path"] in par_code_owner
        or e.get("old_path") in cur_code_owner or e.get("old_path") in par_code_owner
    ]
    loc_added = sum(e["added"] for e in product_entries)
    loc_deleted = sum(e["deleted"] for e in product_entries)
    loc_delta = loc_added - loc_deleted
    files_changed = len(code_entries)
    test_added = sum(e["added"] for e in changed
                     if e["path"] in cur_tests or e["path"] in par_tests
                     or e.get("old_path") in cur_tests or e.get("old_path") in par_tests)
    test_deleted = sum(e["deleted"] for e in changed
                       if e["path"] in cur_tests or e["path"] in par_tests
                       or e.get("old_path") in cur_tests or e.get("old_path") in par_tests)
    map_sync = {
        "addedFiles": sorted(e["path"] for e in changed if e["status"] == "A" and e["path"] in cur_product),
        "deletedFiles": sorted(e["path"] for e in changed if e["status"] == "D" and e["path"] in par_product),
        "renamedFiles": [
            {"from": e["old_path"], "to": e["path"]} for e in changed
            if e["status"] == "R" and (e.get("old_path") in par_product or e["path"] in cur_product)
        ],
        "touchedCapabilities": sorted({
            file_to_cap[p] for p in touched_product if p in file_to_cap
        }),
        "unassignedFiles": sorted(set(cur_product) - set(file_to_cap)),
    }
    cur_caps, _ = validate.aggregate_capabilities(facts, map_data)
    par_caps, _ = validate.aggregate_capabilities(parent_facts, map_data)
    cur_by_id = {c["id"]: c for c in cur_caps}
    par_by_id = {c["id"]: c for c in par_caps}
    cap_deltas = []
    changed_cap_ids = set(map_sync["touchedCapabilities"])
    for cid in set(cur_by_id) | set(par_by_id):
        before, after = par_by_id.get(cid, {}), cur_by_id.get(cid, {})
        if (
            int(before.get("blastPct", 0)) != int(after.get("blastPct", 0))
            or int(before.get("lines", 0)) != int(after.get("lines", 0))
            or before.get("safetyNet", "None") != after.get("safetyNet", "None")
        ):
            changed_cap_ids.add(cid)
    for cid in sorted(changed_cap_ids):
        before, after = par_by_id.get(cid, {}), cur_by_id.get(cid, {})
        cap_deltas.append({
            "id": cid,
            "blastBefore": int(before.get("blastPct", 0)),
            "blastAfter": int(after.get("blastPct", 0)),
            "locDelta": int(after.get("lines", 0)) - int(before.get("lines", 0)),
            "safetyBefore": before.get("safetyNet", "None"),
            "safetyAfter": after.get("safetyNet", "None"),
        })
    blast_delta = max((d["blastAfter"] - d["blastBefore"] for d in cap_deltas), default=0)
    def cap_pairs(facts_data):
        pairs = set()
        for edge in facts_data.get("edges", []):
            a, b = file_to_cap.get(edge.get("from")), file_to_cap.get(edge.get("to"))
            if a and b and a != b:
                pairs.add((a, b))
        return pairs
    parent_pairs = cap_pairs(parent_facts)
    new_cross = []
    seen_cross = set()
    for edge in facts.get("edges", []):
        a, b = file_to_cap.get(edge.get("from")), file_to_cap.get(edge.get("to"))
        if not a or not b or a == b or (a, b) in parent_pairs:
            continue
        key = (a, b, edge.get("from"), edge.get("to"), edge.get("kind"))
        if key not in seen_cross:
            seen_cross.add(key)
            new_cross.append({
                "fromCap": a, "toCap": b, "fromFile": edge.get("from"),
                "toFile": edge.get("to"), "kind": edge.get("kind"),
            })
    new_cross.sort(key=lambda x: (x["fromCap"], x["toCap"], x["fromFile"], x["toFile"], x["kind"]))
    new_deps = sorted(set(facts.get("externalDeps", [])) - set(parent_facts.get("externalDeps", [])))
    # ------------------------------------------------------------ remember
    if bridge is not None and bridge.available and bridge_notes:
        bridge.notes = list(dict.fromkeys(bridge_notes + bridge.notes))
    session_ctx = {
        "userPrompts": [], "verifiedOutcome": "unknown", "signals": [],
        "revisions": [], "scars": [], "evidenceRefs": [],
    }
    session_id = None
    trace_rows, signal_rows, preset_weak, preset_drift = [], [], [], []
    episode_rows = []
    inspect_rows = []
    inspect_witnesses = []
    scars = []
    evidence_refs = []
    remember_failures = False
    if bridge is not None and bridge.available:
        trace_payload = bridge.trace(full_rev, include_current=True)
        if trace_payload is None:
            remember_failures = True
        trace = _analyze_trace(trace_payload)
        session_id = trace["sessionId"]
        trace_rows = trace["rows"]
        if not session_id:
            for row in trace_rows:
                if row.get("session"):
                    session_id = str(row["session"])
                    break
        session_ctx["verifiedOutcome"] = trace["verifiedOutcome"]
        session_ctx["revisions"].extend(trace["revisions"])
        evidence_refs.extend(trace["refs"])
        digest_payload = bridge.query(
            "SELECT session, user_prompts, commit_shas, files_modified FROM session_digests",
            include_current=True,
        )
        if digest_payload is None:
            remember_failures = True
        session_ctx["userPrompts"] = _digest_prompts(results_of(digest_payload), full_rev, session_id)
        if not session_ctx["userPrompts"] and trace["prompts"]:
            session_ctx["userPrompts"] = trace["prompts"]
        inspect_paths = sorted(
            touched_product, key=lambda p: (-int((cur_files.get(p) or par_files.get(p) or {}).get("lines", 0)), p)
        )[:6]
        inspect_payload = bridge.inspect(
            inspect_paths, intent="change", include_current=True, changed=not inspect_paths,
        )
        if inspect_payload is None:
            remember_failures = True
        inspect_rows = results_of(inspect_payload)
        for row in inspect_rows:
            section = str(row.get("section", ""))
            if section == "preflight" and row.get("kind") == "historical_scar":
                excerpt = row.get("excerpt")
                if excerpt:
                    scars.append(_truncate(excerpt, 240))
                if row.get("ref"):
                    evidence_refs.append(str(row["ref"])[:240])
            elif "cross_cutting" in section or row.get("kind") == "cross_cutting_sibling":
                inspect_witnesses.append(_truncate(json.dumps(row, sort_keys=True), 220))
                if row.get("ref"):
                    evidence_refs.append(str(row["ref"])[:240])
            elif row.get("kind") == "risk_profile":
                count = row.get("cross_cutting_siblings")
                if isinstance(count, int) and count > 0:
                    inspect_witnesses.append(f"remember inspect reports {count} cross-cutting sibling(s)")
        for path in inspect_paths[:3]:
            sig_payload = bridge.signals(path, include_current=True)
            if sig_payload is None:
                remember_failures = True
            signal_rows.extend(results_of(sig_payload))
        for preset_name, target in (
            ("test_weakening_sessions", preset_weak),
            ("vision_drift_tests", preset_drift),
        ):
            payload = bridge.query_preset(preset_name, include_current=True)
            if payload is None:
                remember_failures = True
            target.extend(results_of(payload))
        ep_payload = bridge.query(
            "SELECT * FROM episode_links WHERE relation IN ('proposal_response','possible_revision') LIMIT 100",
            include_current=True,
        )
        if ep_payload and ep_payload.get("status") != "error":
            episode_rows = results_of(ep_payload)
    else:
        evidence_refs.extend(f"{full_rev}")
    if bridge is not None and bridge.available and (remember_failures or bridge.partial):
        bridge.partial = True
    coverage = "fallback_regex"
    provenance = facts.get("provenance", {})
    if bridge is not None and bridge.available:
        if provenance.get("provider") == "remember" and provenance.get("status") == "ok" and not bridge.partial:
            coverage = "remember_full"
        else:
            coverage = "remember_partial"
    coverage_notes = list(dict.fromkeys(bridge.notes)) if bridge is not None else ["remember not installed; fallback heuristics"]
    if coverage == "fallback_regex" and not coverage_notes:
        coverage_notes.append("remember unavailable; session-level checks skipped")
    triggered, flags, reversibility, reasons = evaluate_rules({
        "coverage": coverage, "signal_rows": signal_rows,
        "preset_weak": preset_weak, "preset_drift": preset_drift,
        "session_id": session_id, "facts": facts, "parent_facts": parent_facts,
        "touched_product": touched_product, "touched_tests": touched_tests,
        "changed": changed, "cur_tests": cur_tests, "par_tests": par_tests,
        "new_cross": new_cross, "inspect_witnesses": inspect_witnesses,
        "cap_deltas": cap_deltas, "product_entries": product_entries,
        "test_added": test_added, "test_deleted": test_deleted,
        "loc_added": loc_added, "loc_deleted": loc_deleted,
        "session_ctx": session_ctx, "cur_files": cur_files, "par_files": par_files,
        "new_deps": new_deps, "trace_rows": trace_rows, "episode_rows": episode_rows,
        "map_data": map_data, "file_to_cap": file_to_cap,
        "changed_paths": changed_paths, "blast_delta": blast_delta,
        "files_changed": files_changed,
    })
    if session_ctx["scars"]:
        pass
    session_ctx["signals"] = [_compact_signal(r) for r in signal_rows[:15]]
    session_ctx["revisions"] = list(session_ctx["revisions"])[:8]
    for row in episode_rows:
        if len(session_ctx["revisions"]) >= 8:
            break
        blob = json.dumps(row, default=str).lower()
        if "possible_revision" in blob or "proposal_response" in blob:
            session_ctx["revisions"].append(_shrink_obj(row))
    session_ctx["scars"] = list(dict.fromkeys(scars))[:5]
    for row in trace_rows + signal_rows:
        for key in ("ref", "cite"):
            val = row.get(key)
            if isinstance(val, dict):
                val = val.get("file")
            if isinstance(val, str) and val and val not in evidence_refs and len(evidence_refs) < 16:
                evidence_refs.append(val[:240])
    session_ctx["evidenceRefs"] = list(dict.fromkeys(evidence_refs))[:16]
    metric_obj = {
        "locAdded": loc_added,
        "locDeleted": loc_deleted,
        "locDelta": loc_delta,
        "filesChanged": files_changed,
        "blastDeltaPct": int(blast_delta),
        "capabilityDeltas": cap_deltas,
        "newCrossEdges": new_cross[:20],
        "newDeps": new_deps,
        "reversibility": reversibility,
        "reversibilityReasons": reasons,
        "flags": flags,
        "coverage": coverage,
    }
    subject = _git(root, "show", "-s", "--format=%s", full_rev) or ""
    date = _git(root, "show", "-s", "--format=%cI", full_rev) or ""
    head_sha = _git(root, "rev-parse", "HEAD")
    branch = (_git(root, "branch", "--show-current") or "").strip() or None
    if head_sha and head_sha.strip() != full_rev:
        branch = None
    trivial = (
        loc_added + loc_deleted < 20 and not flags and not new_cross and not new_deps
    )
    packet = {
        "schema": "inspector.commit-packet/1",
        "rev": full_rev,
        "parentRev": parent,
        "date": date.strip(),
        "branch": branch,
        "subject": subject.strip(),
        "sessionId": session_id,
        "coverage": coverage,
        "coverageNotes": coverage_notes,
        "trivial": trivial,
        "mapSync": map_sync,
        "staleBlurbs": stale_blurbs,
        "metrics": metric_obj,
        "triggeredFlags": triggered,
        "sessionContext": session_ctx,
    }
    return (packet, facts) if legacy else packet
def entry_metrics(packet):
    metrics = packet["metrics"]
    return {
        "locDelta": metrics["locDelta"],
        "filesChanged": metrics["filesChanged"],
        "blastDeltaPct": metrics["blastDeltaPct"],
        "newDeps": metrics["newDeps"],
        "reversibility": metrics["reversibility"],
        "flags": metrics["flags"],
        "coverage": metrics["coverage"],
    }
def evidence_for_rev(root, rev):
    parent = _git(root, "rev-parse", "--verify", f"{rev}^1")
    parent = parent.strip() if parent else None
    files = []
    for entry in changed_entries(root, rev, parent):
        if entry["path"] not in files:
            files.append(entry["path"])
        if entry.get("old_path") and entry["old_path"] not in files:
            files.append(entry["old_path"])
    return sorted(files)
def merge_ledger_entry(packet, draft, entry_type="commit", included_revs=None):
    """Combine deterministic metrics/evidence from packet with agent-authored narrative."""
    m = packet["metrics"]
    files = set(packet.get("mapSync", {}).get("addedFiles", []))
    files.update(packet.get("staleBlurbs", []))
    files.update(e.get("fromFile") for e in m.get("newCrossEdges", []) if e.get("fromFile"))
    return {
        "schema": "inspector.ledger-entry/1",
        "entryType": entry_type,
        "rev": packet["rev"],
        "includedRevs": included_revs or [packet["rev"]],
        "date": packet["date"],
        "branch": packet["branch"],
        "sessionId": packet["sessionId"],
        "kind": draft.get("kind", "chore" if packet["trivial"] else "feature"),
        "metrics": {
            "locDelta": m["locDelta"],
            "filesChanged": m["filesChanged"],
            "blastDeltaPct": m["blastDeltaPct"],
            "newDeps": m["newDeps"],
            "reversibility": m["reversibility"],
            "flags": m["flags"],
            "coverage": m["coverage"],
        },
        "narrative": draft.get("narrative") or {},
        "evidence": {
            "files": sorted(files)[:20],
            "sessionRefs": packet["sessionContext"]["evidenceRefs"],
        },
    }
