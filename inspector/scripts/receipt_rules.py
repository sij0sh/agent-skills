"""Deterministic Watch-Out flag triggers and reversibility scoring."""
from __future__ import annotations

import json

from remember_extract import _has_signal, _matching_rows, _refs_from_rows

FLAG_ORDER = [
    "COUPLING_JUMP", "UNVERIFIED_CHANGE", "TEST_WEAKENED", "BLOAT_CEILING",
    "NEW_DEPENDENCY", "SESSION_THRASH", "DESIGN_REVERSAL",
]
FLAG_SEVERITY = {
    "COUPLING_JUMP": "high", "UNVERIFIED_CHANGE": "med", "TEST_WEAKENED": "high",
    "BLOAT_CEILING": "med", "NEW_DEPENDENCY": "med", "SESSION_THRASH": "low",
    "DESIGN_REVERSAL": "med",
}


def _flag(flag, witness, refs):
    text = " ".join(str(witness or "").split())
    if len(text) > 240:
        text = text[:237] + "..."
    return {
        "flag": flag,
        "severity": FLAG_SEVERITY[flag],
        "witness": text,
        "refs": [str(r)[:240] for r in list(dict.fromkeys(refs))[:8]],
    }


def evaluate_rules(ctx):
    coverage = ctx["coverage"]
    signal_rows = ctx["signal_rows"]
    preset_weak = ctx["preset_weak"]
    preset_drift = ctx["preset_drift"]
    session_id = ctx["session_id"]
    facts = ctx["facts"]
    parent_facts = ctx["parent_facts"]
    touched_product = ctx["touched_product"]
    touched_tests = ctx["touched_tests"]
    changed = ctx["changed"]
    cur_tests = ctx["cur_tests"]
    par_tests = ctx["par_tests"]
    new_cross = ctx["new_cross"]
    inspect_witnesses = ctx["inspect_witnesses"]
    cap_deltas = ctx["cap_deltas"]
    product_entries = ctx["product_entries"]
    test_added = ctx["test_added"]
    test_deleted = ctx["test_deleted"]
    loc_added = ctx["loc_added"]
    loc_deleted = ctx["loc_deleted"]
    session_ctx = ctx["session_ctx"]
    cur_files = ctx["cur_files"]
    par_files = ctx["par_files"]
    new_deps = ctx["new_deps"]
    trace_rows = ctx["trace_rows"]
    episode_rows = ctx["episode_rows"]
    map_data = ctx["map_data"]
    file_to_cap = ctx["file_to_cap"]
    changed_paths = ctx["changed_paths"]
    blast_delta = ctx["blast_delta"]
    files_changed = ctx["files_changed"]
    # Signal token lookups
    def has_signal(tokens):
        return _has_signal(signal_rows, tokens)

    def preset_hits(rows, paths=None):
        hits = []
        for row in rows:
            blob = json.dumps(row, default=str).lower()
            session_match = bool(session_id and session_id.lower() in blob)
            path_match = bool(paths and any(p.lower() in blob for p in paths))
            if session_match or path_match:
                hits.append(row)
        return hits

    touched_paths = sorted(set(touched_product) | set(touched_tests))
    current_tests_map = {t["path"]: set(t.get("targets") or []) for t in facts["tests"]}
    parent_tests_map = {t["path"]: set(t.get("targets") or []) for t in parent_facts["tests"]}
    mapped_tests = set()
    for mapping in (current_tests_map, parent_tests_map):
        for test_path, targets in mapping.items():
            if targets & set(touched_product):
                mapped_tests.add(test_path)
    touched_test_paths = set(e["path"] for e in changed if e["path"] in cur_tests or e["path"] in par_tests)
    touched_test_paths |= {e["old_path"] for e in changed if e.get("old_path") in cur_tests or e.get("old_path") in par_tests}

    triggered = []
    # COUPLING_JUMP
    coupling_refs = []
    coupling_bits = []
    if new_cross:
        coupling_bits.append(
            f"{len(new_cross)} new cross-capability edge(s), first "
            f"{new_cross[0]['fromCap']} -> {new_cross[0]['toCap']}"
        )
        coupling_refs.extend([new_cross[0]["fromFile"], new_cross[0]["toFile"]])
    if inspect_witnesses:
        coupling_bits.append(inspect_witnesses[0])
    big_blasts = [d for d in cap_deltas if d["blastAfter"] - d["blastBefore"] >= 10]
    if big_blasts:
        d = max(big_blasts, key=lambda x: x["blastAfter"] - x["blastBefore"])
        coupling_bits.append(
            f"capability {d['id']} blast radius rose {d['blastBefore']}% -> {d['blastAfter']}%"
        )
        coupling_refs.append(d["id"])
    if coupling_bits:
        triggered.append(_flag("COUPLING_JUMP", "; ".join(coupling_bits), coupling_refs))

    # TEST_WEAKENED
    weak_hits = _matching_rows(signal_rows, ("test_weakened_after_failure", "test_edited_after_failure"))
    weak_preset = preset_hits(preset_weak, touched_paths)
    if coverage == "fallback_regex":
        if product_entries and test_deleted > test_added and (test_deleted + test_added) > 0:
            triggered.append(_flag(
                "TEST_WEAKENED",
                f"Touched tests deleted {test_deleted} lines while adding {test_added} (fallback scan).",
                touched_test_paths,
            ))
    elif weak_hits or weak_preset:
        refs = _refs_from_rows(weak_hits + weak_preset) or list(touched_test_paths)
        triggered.append(_flag(
            "TEST_WEAKENED",
            "remember signals report tests weakened or edited after a failure.",
            refs,
        ))

    # UNVERIFIED_CHANGE
    if loc_added + loc_deleted > 30:
        if coverage == "fallback_regex":
            unverified = not bool(touched_test_paths & mapped_tests)
            reason = (
                f"{loc_added + loc_deleted} product lines changed with no touched mapped test "
                f"({len(mapped_tests)} mapped tests exist)."
            )
        else:
            bugfix_sig = has_signal(("bugfix_without_test", "verification_gap"))
            unverified = (session_ctx["verifiedOutcome"] != "succeeded") or bugfix_sig
            reason = (
                f"{loc_added + loc_deleted} product lines changed; verified outcome is "
                f"{session_ctx['verifiedOutcome']}"
                + (" and remember reports a verification gap." if bugfix_sig else ".")
            )
        if unverified:
            triggered.append(_flag("UNVERIFIED_CHANGE", reason, [e["path"] for e in product_entries[:4]]))

    # BLOAT_CEILING
    bloat_hits = []
    for path in touched_product:
        cur = cur_files.get(path)
        par = par_files.get(path)
        cur_lines = int(cur["lines"]) if cur else 0
        par_lines = int(par["lines"]) if par else 0
        if cur and (cur_lines > 500 or cur_lines - par_lines > 200):
            bloat_hits.append(f"{path} has {cur_lines} lines (grew {cur_lines - par_lines:+d})")
    if bloat_hits:
        triggered.append(_flag(
            "BLOAT_CEILING",
            "; ".join(bloat_hits[:3]),
            [h.split(" ")[0] for h in bloat_hits[:4]],
        ))

    # NEW_DEPENDENCY
    if new_deps:
        triggered.append(_flag(
            "NEW_DEPENDENCY",
            f"New external dependencies: {', '.join(new_deps[:6])}.",
            [],
        ))

    # SESSION_THRASH
    thrash_rows = []
    for row in signal_rows:
        blob = json.dumps(row, default=str).lower()
        if "failure_after_fix" in blob or "correction_candidate" in blob:
            if session_id and row.get("session") and row["session"] != session_id:
                continue
            thrash_rows.append(row)
    if coverage != "fallback_regex" and len(thrash_rows) >= 2:
        refs = _refs_from_rows(thrash_rows) or list(touched_product[:3])
        triggered.append(_flag(
            "SESSION_THRASH",
            f"remember recorded {len(thrash_rows)} failed-fix or correction signals on touched files.",
            refs,
        ))

    # DESIGN_REVERSAL
    if coverage != "fallback_regex":
        reversal_rows = []
        candidates = list(trace_rows) + list(episode_rows)
        for row in candidates:
            blob = json.dumps(row, default=str).lower()
            if "possible_revision" not in blob:
                continue
            if any(path.lower() in blob for path in touched_paths):
                reversal_rows.append(row)
        drift_hits = preset_hits(preset_drift, touched_paths + sorted(mapped_tests))
        if reversal_rows or drift_hits:
            refs = _refs_from_rows(reversal_rows + drift_hits) or list(touched_product[:3])
            triggered.append(_flag(
                "DESIGN_REVERSAL",
                "remember reports a possible reversal or vision drift tied to touched paths.",
                refs,
            ))

    triggered.sort(key=lambda x: FLAG_ORDER.index(x["flag"]))
    flags = [x["flag"] for x in triggered]

    # Reversibility
    reasons = []
    hard = False
    moderate = False
    if "NEW_DEPENDENCY" in flags:
        hard = True
        reasons.append("adds an external dependency")
    foundation_touched = any(
        file_to_cap.get(p) in {c["id"] for c in map_data.get("capabilities", []) if c.get("layer") == "foundation"}
        for p in touched_product
    ) or any(p.startswith("schemas/") for p in changed_paths)
    if foundation_touched:
        hard = True
        reasons.append("changes shared foundation or schema rules")
    if blast_delta >= 15:
        hard = True
        reasons.append("blast radius grew sharply")
    if not hard:
        if "COUPLING_JUMP" in flags:
            moderate = True
            reasons.append("adds cross-capability coupling")
        if files_changed > 5:
            moderate = True
            reasons.append("touches several files")
    reversibility = "hard" if hard else "moderate" if moderate else "easy"
    if not reasons:
        reasons.append("isolated change with no new dependencies or coupling")
    if session_ctx["scars"]:
        pass
    return triggered, flags, reversibility, reasons
