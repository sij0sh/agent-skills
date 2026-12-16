"""Extraction helpers for remember trace, signal, and digest payloads."""
from __future__ import annotations

import json
import re

from remember_bridge import results_of

UUID_RE = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")


def _truncate(text, limit):
    text = " ".join(str(text or "").split())
    return text if len(text) <= limit else text[: limit - 3] + "..."


def _compact_signal(row):
    keep = ("id", "section", "categories", "subtype", "excerpt", "meaning", "ref",
            "session", "timestamp", "outcome", "rules", "count", "kind")
    out = {}
    for key in keep:
        if key in row and row[key] is not None:
            val = row[key]
            if isinstance(val, str):
                val = _truncate(val, 220)
            elif isinstance(val, (list, dict)):
                dumped = json.dumps(val, sort_keys=True)
                if len(dumped) > 220:
                    val = _truncate(dumped, 220)
            out[key] = val
    return out or {"summary": _truncate(json.dumps(row, sort_keys=True), 220)}


def _shrink_obj(row, limit=240):
    if not isinstance(row, dict):
        return {"value": _truncate(row, limit)}
    out = {}
    for key, val in row.items():
        if len(out) >= 12:
            break
        if isinstance(val, (str, int, float, bool)) or val is None:
            out[key] = _truncate(val, limit) if isinstance(val, str) else val
        elif isinstance(val, (list, dict)):
            out[key] = _truncate(json.dumps(val, sort_keys=True), limit)
    return out or {"value": _truncate(json.dumps(row, sort_keys=True), limit)}


def _extract_session_id(rows):
    for wanted in ("request", "observation", "operation"):
        for row in rows:
            if row.get("section") != wanted:
                continue
            ref = row.get("ref")
            values = [row.get("session"), row.get("cite"), row.get("id"),
                      ref.get("file") if isinstance(ref, dict) else ref]
            for value in values:
                m = UUID_RE.search(str(value or ""))
                if m:
                    return m.group(0)
    for row in rows:
        m = UUID_RE.search(json.dumps(row, default=str))
        if m:
            return m.group(0)
    return None


def _refs_from_rows(rows, cap=16):
    refs = []
    for row in rows:
        candidates = [row.get("cite"), row.get("ref"), row.get("id")]
        for value in candidates:
            if isinstance(value, dict):
                value = value.get("file") or value.get("sha")
            if isinstance(value, str) and value and value not in refs:
                refs.append(value[:240])
                if len(refs) >= cap:
                    return refs
    return refs


def _has_signal(rows, tokens):
    for row in rows:
        blob = json.dumps(row, default=str).lower()
        if any(tok in blob for tok in tokens):
            return True
    return False


def _matching_rows(rows, tokens):
    hits = []
    for row in rows:
        blob = json.dumps(row, default=str).lower()
        if any(tok in blob for tok in tokens):
            hits.append(row)
    return hits


def _digest_prompts(rows, rev, session_id):
    prompts = []
    for row in rows:
        shas = row.get("commit_shas")
        try:
            parsed = json.loads(shas) if isinstance(shas, str) else shas
        except ValueError:
            parsed = []
        matched = row.get("session") == session_id or rev in (parsed or [])
        if not matched:
            continue
        value = row.get("user_prompts")
        if isinstance(value, str):
            try:
                parsed_prompts = json.loads(value)
            except ValueError:
                parsed_prompts = [value]
        else:
            parsed_prompts = value or []
        if isinstance(parsed_prompts, list):
            for item in parsed_prompts:
                if isinstance(item, str) and item.strip():
                    prompts.append(_truncate(item, 400))
    deduped = []
    for p in prompts:
        if p not in deduped:
            deduped.append(p)
    return deduped[:5]


def _analyze_trace(payload):
    rows = results_of(payload)
    session_id = _extract_session_id(rows)
    prompts, revisions, refs = [], [], _refs_from_rows(rows)
    test_states = []
    observations = []
    for row in rows:
        section = row.get("section")
        text = row.get("text")
        if section == "request" and isinstance(text, str) and text.strip():
            prompts.append(_truncate(text, 400))
        if section == "observation":
            observations.append(row)
        relation = row.get("relation") or row.get("link_relation")
        blob = json.dumps(row, default=str).lower()
        if relation in ("possible_revision", "proposal_response") or (
            section in ("link", "episode_link") and
            ("possible_revision" in blob or "proposal_response" in blob)
        ):
            revisions.append(_shrink_obj(row))
        if section == "operation" or "action" in row:
            outcome = row.get("outcome")
            command = str(row.get("command") or "")
            if outcome in ("succeeded", "failed") and re.search(
                r"(test|pytest|vitest|jest|check|lint|build)", command, re.I
            ):
                test_states.append(outcome)
    verified = "unknown"
    for row in observations:
        value = row.get("outcome") or row.get("status") or row.get("result")
        if value in ("succeeded", "failed", "mixed"):
            verified = value
        elif row.get("verified") is True or row.get("succeeded") is True:
            verified = "succeeded"
        elif row.get("verified") is False or row.get("succeeded") is False:
            verified = "failed"
    if test_states:
        if "failed" in test_states and "succeeded" in test_states:
            verified = "mixed"
        elif "failed" in test_states:
            verified = "failed"
        else:
            verified = "succeeded"
    deduped_prompts = []
    for item in prompts:
        if item not in deduped_prompts:
            deduped_prompts.append(item)
    return {
        "sessionId": session_id,
        "prompts": deduped_prompts[:5],
        "verifiedOutcome": verified,
        "revisions": revisions[:8],
        "refs": refs,
        "rows": rows,
    }
