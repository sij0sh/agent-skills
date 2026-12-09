"""Deterministic passage projection for session slices (stdlib only).

Slices in reading, research, and long coding sessions are dominated by `read` tool results
and verbose outputs. `slice_passages` projects a slice into tagged, paragraph-packed
passages (`<= PASSAGE_CHARS` each) so both lexical (FTS5 BM25) and neural (embedder /
reranker) scorers see full content without context blowup or content-blind cards.
"""
import json
import re

from ..ingest.profiles import pointer
from . import error_signatures, message_segments
from .episode_links import CHOICE
from .features import CORRECTION

PASSAGE_CHARS = 1500
READ_NOTICE = re.compile(r"\n*\[(Showing lines|\d+ more lines)[^\]]*\]\s*$")
FRONTMATTER = re.compile(r"\A---\n.*?\n---\n", re.S)
SNIPPET_CHARS = 240
COMMAND_CHARS = 240
ERROR_CHARS = 600

# Source kinds used for query-specific filtering/weighting across remember operations.
SOURCE_KINDS = ("summary", "intent", "rationale", "code_edit", "error", "read_content")


def _pack_paragraphs(blocks, limit=PASSAGE_CHARS):
    """Pack text blocks into `<= limit`-char chunks, splitting paragraphs only when oversized."""
    out, cur = [], ""
    for block in blocks:
        if not block:
            continue
        for para in re.split(r"\n\s*\n", str(block)):
            para = para.strip()
            if not para:
                continue
            while len(para) > limit:
                if cur:
                    out.append(cur)
                    cur = ""
                out.append(para[:limit])
                para = para[limit:]
            if cur and len(cur) + len(para) + 2 > limit:
                out.append(cur)
                cur = ""
            cur = f"{cur}\n\n{para}" if cur else para
    if cur:
        out.append(cur)
    return out


def _snippet(event, cache):
    """Short edit/write excerpt from the recorded call arguments."""
    try:
        payload = pointer(cache.get(event["ref"]), event.get("payload_pointer", "")) if cache and event else None
    except (KeyError, IndexError, TypeError, ValueError, OSError):
        payload = None
    if isinstance(payload, dict):
        args = payload.get("arguments") or payload.get("input") or payload
        if isinstance(args, dict):
            for key in ("newText", "new_string", "content", "new_str"):
                if isinstance(args.get(key), str):
                    text = " ".join(args[key].split())
                    return text if len(text) <= SNIPPET_CHARS else text[:SNIPPET_CHARS - 1] + "…"
    return ""


def _result_text(result, cache):
    """Recover full tool result text (using RecordCache when stored text was budget-omitted)."""
    if not result:
        return ""
    text = result.get("text") or ""
    if result.get("text_state") == "full" and text:
        return text
    if cache is not None:
        try:
            full = cache.payload(result)
            if full:
                return full
        except (OSError, KeyError, TypeError, ValueError):
            pass
    return text


def _clean_read(text, first_for_path):
    cleaned = READ_NOTICE.sub("", str(text or ""))
    if first_for_path:
        cleaned = FRONTMATTER.sub("", cleaned)
    return cleaned.strip()


def build(row, events, ops, witnesses, commit_details, customs, repo_path, cache=None):
    """Return ordered passage dicts `[{passage_idx, source_kind, text, char_len}]` for one slice."""
    by_event = {e.get("event_id"): e for e in events}
    items = [(e.get("order") or 0, 0, "event", e) for e in events
             if e.get("kind") in ("user_message", "assistant_message", "reasoning", "summary")]
    items += [(op.get("order") or 0, 1, "op", op) for op in ops]
    items += [(w.get("order") or 0, 2, "commit", w) for w in witnesses if not w.get("failed") and w.get("sha")]
    items += [(c.get("order") or 0, 3, "custom", c) for c in customs]

    passages = []
    seen = set()
    read_blocks_by_path = {}
    read_path_order = []
    code_lines = []
    seen_reads_for_fm = set()
    first_user = True

    def emit(kind, text):
        text = str(text or "").strip()
        if not text:
            return
        for chunk in _pack_paragraphs([text]):
            key = (kind, chunk)
            if key in seen:
                continue
            seen.add(key)
            passages.append({"passage_idx": len(passages), "source_kind": kind,
                             "text": chunk, "char_len": len(chunk)})

    for _, _, kind, item in sorted(items, key=lambda x: (x[0], x[1])):
        if kind == "event":
            ev_kind = item.get("kind")
            text = message_segments.prose(item) if ev_kind in ("user_message", "assistant_message") \
                else str(item.get("text") or "")
            if not text.strip():
                continue
            if ev_kind == "user_message":
                prefix = "CORRECTION: " if (not first_user and CORRECTION.search(text[:300])) else ""
                first_user = False
                emit("intent", prefix + text)
            elif ev_kind == "assistant_message":
                choices = [f"CHOICE: {' '.join(ln.split())}" for ln in text.splitlines() if CHOICE.search(ln)]
                body = ("\n".join(choices[:3]) + "\n" + text) if choices else text
                emit("rationale", body)
            elif ev_kind == "reasoning":
                emit("rationale", text)
            else:
                emit("summary", text)
        elif kind == "op":
            path = repo_path(item)
            action, outcome = item.get("action"), item.get("outcome")
            result = by_event.get(item.get("result_event_id"))
            if outcome == "failed":
                detail = _result_text(result, cache)
                sigs = [fam for _, fam in error_signatures.signature(detail)]
                excerpt = " ".join(detail.split())[:ERROR_CHARS]
                target = path or " ".join(str(item.get("command") or "").split())[:120]
                err_body = "\n".join(p for p in (f"{action} {target}".strip(), *sigs, excerpt) if p)
                emit("error", err_body)
            if action == "file_read":
                raw = _result_text(result, cache)
                key_path = path or item.get("path") or ""
                cleaned = _clean_read(raw, key_path not in seen_reads_for_fm)
                seen_reads_for_fm.add(key_path)
                if cleaned:
                    if key_path not in read_blocks_by_path:
                        read_blocks_by_path[key_path] = []
                        read_path_order.append(key_path)
                    read_blocks_by_path[key_path].append(cleaned)
            elif action == "file_edit" and path:
                snippet = _snippet(by_event.get(item.get("call_event_id")), cache)
                code_lines.append(f"edit {path} {snippet}".strip())
            elif action == "command" and item.get("command"):
                cmd = " ".join(str(item["command"]).split())[:COMMAND_CHARS]
                code_lines.append(f"cmd {cmd}")
        elif kind == "commit":
            message, paths = commit_details(item["sha"])
            msg = " ".join(str(message or "").split())[:300]
            code_lines.append(f"commit {item['sha'][:12]} {msg} {' '.join(sorted(paths)[:40])}".strip())
        else:
            payload = item.get("payload")
            text = payload if isinstance(payload, str) else json.dumps(payload, sort_keys=True)
            emit("rationale", f"{item.get('custom_type')}: {text}")

    # Emit packed read_content passages per file in read order so distinct files stay unmerged.
    for key_path in read_path_order:
        for chunk in _pack_paragraphs(read_blocks_by_path[key_path]):
            key = ("read_content", chunk)
            if key in seen:
                continue
            seen.add(key)
            passages.append({"passage_idx": len(passages), "source_kind": "read_content",
                             "text": chunk, "char_len": len(chunk)})

    # Emit packed code_edit passages (deduplicated lines).
    if code_lines:
        unique_lines = list(dict.fromkeys(code_lines))
        for chunk in _pack_paragraphs(["\n".join(unique_lines)]):
            key = ("code_edit", chunk)
            if key in seen:
                continue
            seen.add(key)
            passages.append({"passage_idx": len(passages), "source_kind": "code_edit",
                             "text": chunk, "char_len": len(chunk)})

    return passages
