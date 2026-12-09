"""Structured checkpoint item extraction and payload helpers for ``summaries``."""
import json

from ..ingest.profiles import pointer

PARSER_VERSION = "1"
SUMMARY_GRAIN = "one recorded summary occurrence; join events USING(recording_id)"
ITEM_GRAIN = "one original summary item or continuation subfield; join summaries USING(summary_id)"
REF_GRAIN = "one cited label on one summary item"
SUMMARY_COLUMNS = {
    "summary_id": "VARCHAR", "recording_id": "VARCHAR", "session": "VARCHAR",
    "independent_session": "VARCHAR", "harness": "VARCHAR", "lane": "VARCHAR", "branch": "VARCHAR",
    "order": "BIGINT", "timestamp": "VARCHAR", "event_id": "VARCHAR", "ref": "JSON",
    "physical_kind": "VARCHAR", "purpose": "VARCHAR", "representation": "VARCHAR",
    "producer": "VARCHAR", "producer_basis": "VARCHAR", "producer_id": "VARCHAR",
    "twin_key": "VARCHAR", "twin_status": "VARCHAR",
    "schema_version": "VARCHAR", "parser_version": "VARCHAR",
    "coverage_start_id": "VARCHAR", "coverage_end_id": "VARCHAR", "coverage_status": "VARCHAR",
    "coverage_basis": "VARCHAR", "prepared_leaf_id": "VARCHAR", "published_leaf_id": "VARCHAR",
    "first_kept_id": "VARCHAR", "retained_anchor": "VARCHAR", "anchor_id": "VARCHAR",
    "logical_parent_id": "VARCHAR", "retained_ids": "JSON",
    "compact_trigger": "VARCHAR", "pre_tokens": "BIGINT", "duration_ms": "BIGINT",
    "preserved_head_id": "VARCHAR", "preserved_tail_id": "VARCHAR",
    "citation_availability": "VARCHAR", "snapshot_id": "VARCHAR",
    "acceptance": "VARCHAR", "acceptance_ref": "JSON", "verification": "VARCHAR",
    "verification_ref": "JSON", "installation": "VARCHAR",
    "lifecycle_basis": "VARCHAR", "installation_ref": "JSON", "parse_status": "VARCHAR",
    "text_chars": "BIGINT", "source": "VARCHAR",
}
ITEM_COLUMNS = {
    "item_id": "VARCHAR", "summary_id": "VARCHAR", "ordinal": "BIGINT",
    "section": "VARCHAR", "subfield": "VARCHAR", "scope": "VARCHAR", "kind": "VARCHAR",
    "text": "VARCHAR", "status": "VARCHAR", "attribution": "VARCHAR", "pointer": "VARCHAR",
    "parse_status": "VARCHAR",
}
REF_COLUMNS = {
    "ref_id": "VARCHAR", "item_id": "VARCHAR", "summary_id": "VARCHAR", "label": "VARCHAR",
    "snapshot_id": "VARCHAR", "resolved_id": "VARCHAR", "resolved_ref": "JSON",
    "status": "VARCHAR", "basis": "VARCHAR",
}

STRUCTURED_SECTIONS = (
    ("objective", "objective"), ("constraints", "constraint"), ("completedWork", "completed"),
    ("currentState", "current_state"), ("decisions", "decision"), ("openIssues", "open_issue"),
    ("nextActions", "next_action"), ("criticalContext", "context"),
    ("modifiedFiles", "modified_path"), ("referencedFiles", "referenced_path"),
    ("verificationState", "verification"),
)
CONTINUATION_FIELDS = {
    "currentGoal": ("objective", "objective"), "currentApproach": ("approach", "approach"),
    "immediateNextStep": ("next_action", "next_action"),
}
STATUSES = {"verified", "unverified", "blocked", "done", "in_progress", "unknown"}


def _payload(event, cache):
    """The original decoded record for one event; text fallback keeps partial data visible."""
    try:
        return pointer(cache.get(event["ref"]), event.get("payload_pointer", ""))
    except (KeyError, IndexError, TypeError, ValueError, OSError):
        text = event.get("text")
        if isinstance(text, str):
            try:
                return json.loads(text)
            except ValueError:
                return text
        return None


def _json_text(value):
    return json.dumps(value, ensure_ascii=True) if isinstance(value, (dict, list)) else str(value)


def _normalize(text):
    return " ".join(str(text or "").split())


def _label_list(value):
    if not isinstance(value, list):
        return []
    return [item for item in value if isinstance(item, str) and item]


def structured_items(structured, base="#/structured"):
    """Original section items and continuation subfields from one structured checkpoint.

    Each recognized item keeps its exact recorded text. A nested ``{text,
    evidenceRefs, status}`` object is the documented v3 shape; older flat strings
    stay readable and are marked ``legacy``. Unknown keys are preserved as
    unknown-kind items rather than silently dropped.
    """
    if not isinstance(structured, dict):
        return []
    items = []

    def item(section, subfield, kind, text, status=None, labels=(), pointer_path="", shape="documented",
             scope="history"):
        text = text if isinstance(text, str) else _json_text(text)
        items.append({"section": section, "subfield": subfield, "kind": kind, "text": text, "scope": scope,
                      "status": status if status in STATUSES else "unknown",
                      "labels": list(dict.fromkeys(labels)), "pointer": pointer_path,
                      "parse_status": "complete" if shape == "documented" else "partial"})

    for key, kind in STRUCTURED_SECTIONS:
        value = structured.get(key)
        if value in (None, "", [], {}):
            continue
        values = value if isinstance(value, list) else [value]
        for index, entry in enumerate(values):
            location = f"{base}/{key}/{index}"
            if isinstance(entry, dict) and isinstance(entry.get("text"), str):
                status = entry.get("status") if isinstance(entry.get("status"), str) else None
                item(key, None, kind, entry["text"], status, _label_list(entry.get("evidenceRefs")), location)
            elif isinstance(entry, str):
                item(key, None, kind, entry, None, (), location, "legacy")
            else:
                item(key, None, kind, entry, None, (), location, "malformed")
    continuation = structured.get("continuationState")
    if isinstance(continuation, dict):
        for key, value in continuation.items():
            kind = CONTINUATION_FIELDS.get(key, ("unknown", "unknown"))[1]
            if isinstance(value, dict) and isinstance(value.get("text"), str):
                status = value.get("status") if isinstance(value.get("status"), str) else None
                item("continuationState", key, kind, value["text"], status,
                     _label_list(value.get("evidenceRefs")), f"{base}/continuationState/{key}",
                     scope="continuation")
            elif isinstance(value, str):
                if value.strip():
                    item("continuationState", key, kind, value, None, (),
                         f"{base}/continuationState/{key}", scope="continuation")
            elif value not in (None, "", [], {}):
                item("continuationState", key, kind, value, None, (),
                     f"{base}/continuationState/{key}", "malformed", "continuation")
    known = {key for key, _ in STRUCTURED_SECTIONS} | {"continuationState", "version"}
    for key, value in structured.items():
        if key in known or value in (None, "", [], {}):
            continue
        values = value if isinstance(value, list) else [value]
        for index, entry in enumerate(values):
            location = f"{base}/{key}/{index}" if isinstance(value, list) else f"{base}/{key}"
            if isinstance(entry, dict) and isinstance(entry.get("text"), str):
                status = entry.get("status") if isinstance(entry.get("status"), str) else None
                item(key, None, "unknown", entry["text"], status,
                     _label_list(entry.get("evidenceRefs")), location)
            else:
                item(key, None, "unknown", entry, None, (), location,
                     "documented" if isinstance(entry, str) else "malformed")
    return items
