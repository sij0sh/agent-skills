"""Markdown summary parsers for Pi Shadow, Pi native, and Claude layouts."""
import re

from .summary_parsers import _normalize

SHADOW_TITLES = {
    "objective": ("objective", "objective"), "constraints": ("constraints", "constraint"),
    "completed work": ("completedWork", "completed"), "current state": ("currentState", "current_state"),
    "decisions": ("decisions", "decision"), "open issues": ("openIssues", "open_issue"),
    "next actions": ("nextActions", "next_action"), "critical context": ("criticalContext", "context"),
    "modified files": ("modifiedFiles", "modified_path"),
    "referenced files": ("referencedFiles", "referenced_path"),
    "verification state": ("verificationState", "verification"), "continuation": ("continuation", "unknown"),
}
PI_TITLES = {
    "goal": ("Goal", "objective"), "constraints & preferences": ("Constraints & Preferences", "constraint"),
    "progress": ("Progress", "progress"), "key decisions": ("Key Decisions", "decision"),
    "next steps": ("Next Steps", "next_action"), "critical context": ("Critical Context", "context"),
    "turn context (split turn)": ("Turn Context", "split"),
    "original request": ("Original Request", "objective"),
    "progress so far": ("Progress So Far", "completed"),
    "context needed to continue": ("Context Needed to Continue", "context"),
    "verification state": ("verificationState", "verification"),
    "modified files": ("modifiedFiles", "modified_path"),
    "referenced files": ("referencedFiles", "referenced_path"),
}
CLAUDE_TITLES = {
    "what this work is for": ("what this work is for", "context"),
    "primary request and intent": ("Primary Request and Intent", "objective"),
    "key technical concepts": ("Key Technical Concepts", "context"),
    "files and code sections": ("Files and Code Sections", "context"),
    "errors and fixes": ("Errors and fixes", "pitfall"),
    "problem solving": ("Problem Solving", "decision"),
    "all user messages": ("All user messages", "reported_user_message"),
    "pending tasks": ("Pending Tasks", "open_issue"),
    "current work": ("Current Work", "current_state"),
    "optional next step": ("Optional Next Step", "next_action"),
}
REF_LABEL = re.compile(r"^E(\d{4,})$")
PI_TITLE = re.compile(r"^##\s+(.+?)\s*#*\s*$")
PI_SUBTITLE = re.compile(r"^###\s+(.+?)\s*#*\s*$")
CLAUDE_TITLE = re.compile(r"^(\d+)[.)]\s*(.+?):?\s*$")
CLAUDE_HEADING = re.compile(r"^##\s+(.+?)\s*#*\s*$")
LIST_ITEM = re.compile(r"^(\s*)[-*+]\s+(.*)$")
NUMBERED_ITEM = re.compile(r"^(\s*)\d+[.)]\s+(.*)$")
CHECKBOX = re.compile(r"^\[[ xX]\]\s*(.*)$")
VERIFY_TAG = re.compile(r"^\[(verified|unverified|blocked|done|in_progress|unknown)\]\s*(.*)$", re.IGNORECASE)
FENCE = re.compile(r"^\s*(```|~~~)")
SPLIT_MARK = re.compile(r"^\*\*Turn Context \(split turn\):\*\*\s*$")
CLAUDE_FOOTER = re.compile(r"^If you need specific details from before compaction", re.IGNORECASE)
SENTINEL_EMPTY = re.compile(r"^\(none\)$", re.IGNORECASE)


class _Markdown:
    """Block-level Markdown state shared by the recognized summary layouts."""

    def __init__(self, text, first_line):
        self.text = str(text or "").replace("\r\n", "\n").replace("\r", "\n")
        self.first_line = first_line or 0
        self.items = []
        self.unknown = False
        self.fence = False
        self.block = None
        self.scope = "wrapper"
        self.section = "preamble"
        self.subfield = None
        self.kind = "context"
        self.status = "unknown"
        self.section_status = "unknown"
        self.attribution = "rendered"
        self.file_tag = False

    def line(self, index):
        """Absolute recorded line for a zero-based text line."""
        return (self.first_line or 0) + index

    def flush(self):
        if not self.block:
            return
        text = "\n".join(self.block["lines"]).strip()
        start, end = self.block["start"], self.block["end"]
        if text and not SENTINEL_EMPTY.match(text):
            self.items.append({"section": self.section, "subfield": self.subfield,
                               "scope": self.block.get("scope", self.scope), "kind": self.block.get("kind", self.kind),
                               "text": text, "status": self.block.get("status", self.status),
                               "pointer": f"line:{start}-{end}" if end > start else f"line:{start}",
                               "parse_status": self.block.get("parse_status", "complete"),
                               "attribution": self.attribution})
        self.block = None

    def start(self, text, line, kind=None, status=None, scope=None):
        self.flush()
        self.block = {"lines": [text], "start": line, "end": line, "kind": kind or self.kind,
                      "status": status or self.status, "scope": scope or self.scope,
                      "parse_status": "complete"}

    def append(self, text, line):
        if self.block is None:
            self.start(text, line)
        else:
            self.block["lines"].append(text)
            self.block["end"] = line

    def finish(self):
        self.flush()
        return self.items


def _strip_checkbox(text):
    found = CHECKBOX.match(text.strip())
    return found.group(1) if found else text


def _shadow_items(text, first_line):
    md = _Markdown(text, first_line)
    md.attribution = "rendered"
    for index, raw in enumerate(md.text.split("\n")):
        line = md.line(index)
        if FENCE.match(raw):
            md.fence = not md.fence
            md.append(raw, line)
            continue
        if md.fence:
            md.append(raw, line)
            continue
        heading = re.match(r"^##\s+(.+?)\s*#*\s*$", raw)
        if heading:
            md.flush()
            md.scope = "history"
            title = _normalize(heading.group(1)).casefold()
            found = SHADOW_TITLES.get(title)
            if found is None:
                md.unknown = True
                md.section, md.kind = "unknown", "unknown"
            else:
                md.section, md.kind = found
            md.subfield = None
            md.status = md.section_status = "unknown"
            continue
        if raw.strip() == "# Continuation Checkpoint":
            md.flush()
            continue
        listed = LIST_ITEM.match(raw)
        if listed:
            content = listed.group(2).strip()
            status = "unknown"
            if md.section == "verificationState":
                found = VERIFY_TAG.match(content)
                if found:
                    status = found.group(1).casefold()
                    content = found.group(2)
            if md.section == "continuation":
                for prefix, subfield, kind in (("Goal:", "currentGoal", "objective"),
                                               ("Approach:", "currentApproach", "approach"),
                                               ("Next:", "immediateNextStep", "next_action")):
                    if content.startswith(prefix):
                        md.flush()
                        md.subfield, md.kind = subfield, kind
                        md.start(content[len(prefix):].strip(), line, kind, status, "continuation")
                        break
                else:
                    md.start(content, line, "unknown", status, "continuation")
                continue
            kind = "verification" if md.section == "verificationState" else md.kind
            md.start(content, line, kind, status)
            continue
        if not raw.strip():
            md.flush()
            continue
        md.append(raw, line)
    return md.finish(), md.unknown


def _pi_items(text, first_line):
    md = _Markdown(text, first_line)
    md.attribution = "native"
    for index, raw in enumerate(md.text.split("\n")):
        line = md.line(index)
        if FENCE.match(raw):
            md.fence = not md.fence
            md.append(raw, line)
            continue
        if md.fence:
            md.append(raw, line)
            continue
        if SPLIT_MARK.match(raw):
            md.flush()
            md.scope, md.section, md.kind, md.subfield = "turn_prefix", "turn_prefix", "context", None
            continue
        if re.match(r"^-{3,}\s*$", raw):
            md.flush()
            continue
        opened = re.match(r"^<(read|modified)-files>\s*$", raw)
        if opened:
            md.flush()
            md.section = "readFiles" if opened.group(1) == "read" else "modifiedFiles"
            md.kind = "referenced_path" if opened.group(1) == "read" else "modified_path"
            md.scope, md.subfield, md.file_tag = "history", None, True
            continue
        if re.match(r"^</(read|modified)-files>\s*$", raw):
            md.flush()
            md.file_tag = False
            continue
        if md.file_tag:
            if raw.strip():
                md.start(raw.strip(), line, md.kind, "unknown")
            continue
        heading = PI_TITLE.match(raw)
        if heading:
            md.flush()
            md.scope = "history"
            title = _normalize(heading.group(1)).casefold()
            found = PI_TITLES.get(title)
            if found is None:
                md.unknown = True
                md.section, md.kind = "unknown", "unknown"
            elif found[1] == "split":
                md.scope, md.section, md.kind = "turn_prefix", "turn_prefix", "context"
            else:
                md.section, md.kind = found
                if md.section in ("Original Request", "Progress So Far", "Context Needed to Continue"):
                    md.scope = "turn_prefix"
            md.subfield, md.status, md.section_status = None, "unknown", "unknown"
            continue
        subtitle = PI_SUBTITLE.match(raw)
        if subtitle:
            md.flush()
            title = _normalize(subtitle.group(1)).casefold()
            if title in ("done", "in progress", "blocked"):
                md.subfield = title
                md.section_status = {"done": "done", "in progress": "in_progress", "blocked": "blocked"}[title]
                md.kind = {"done": "completed", "in progress": "in_progress", "blocked": "blocked"}[title]
            else:
                md.unknown = True
                md.subfield = title
                md.kind = "unknown"
            md.status = md.section_status
            continue
        listed = LIST_ITEM.match(raw)
        if listed:
            content = _strip_checkbox(listed.group(2).strip())
            status = md.section_status
            kind = md.kind
            if md.section == "verificationState":
                found = VERIFY_TAG.match(content)
                if found:
                    status = found.group(1).casefold()
                    content = found.group(2)
                kind = "verification"
            md.start(content, line, kind, status)
            continue
        numbered = NUMBERED_ITEM.match(raw)
        if numbered and not numbered.group(1):
            md.start(numbered.group(2).strip(), line, md.kind, md.section_status)
            continue
        if not raw.strip():
            md.flush()
            continue
        md.append(raw, line)
    return md.finish(), md.unknown


def _claude_section(raw):
    """Known Claude section title from a heading or top-level numbered label."""
    match = CLAUDE_HEADING.match(raw)
    body = match.group(1) if match else None
    if body is None:
        match = CLAUDE_TITLE.match(raw)
        body = match.group(2) if match else None
    if body is None:
        return None
    body = re.sub(r"^\d+[.)]\s+", "", body.strip())
    body = body.strip().rstrip(":").strip().strip("*").strip()
    return CLAUDE_TITLES.get(_normalize(body).casefold())


def _claude_items(text, first_line):
    md = _Markdown(text, first_line)
    md.attribution = "native"
    in_preamble = True
    for index, raw in enumerate(md.text.split("\n")):
        line = md.line(index)
        if FENCE.match(raw):
            md.fence = not md.fence
            md.append(raw, line)
            continue
        if md.fence:
            md.append(raw, line)
            continue
        if CLAUDE_FOOTER.match(raw.strip()):
            md.flush()
            md.section, md.kind, md.subfield = "footer", "context", None
            md.scope = "wrapper"
            md.start(raw.strip(), line, "context", "unknown", "wrapper")
            continue
        found = _claude_section(raw)
        if found is not None:
            md.flush()
            in_preamble = False
            md.section, md.kind = found
            md.scope, md.subfield, md.status, md.section_status = "history", None, "unknown", "unknown"
            continue
        if re.match(r"^\d+[.)]\s+\*\*.+\*\*\s*:?\s*$", raw):
            md.flush()
            in_preamble = False
            md.unknown = True
            md.section, md.kind = "unknown", "unknown"
            md.scope, md.subfield, md.status, md.section_status = "history", None, "unknown", "unknown"
            continue
        if in_preamble:
            md.section, md.kind = "preamble", "context"
            md.scope = "wrapper"
        listed = LIST_ITEM.match(raw)
        if listed:
            md.start(_strip_checkbox(listed.group(2).strip()), line, md.kind, md.section_status)
            continue
        numbered_item = NUMBERED_ITEM.match(raw)
        if numbered_item and not numbered_item.group(1):
            md.start(numbered_item.group(2).strip(), line, md.kind, md.section_status)
            continue
        if not raw.strip():
            md.flush()
            continue
        md.append(raw, line)
    return md.finish(), md.unknown


def _parse(event, text, representation):
    """(items, unknown_section) for a recognized Markdown representation."""
    first_line = (event.get("ref") or {}).get("line") or 0
    if representation == "rendered_markdown":
        return _shadow_items(text, first_line)
    if event.get("harness") == "claude-code":
        return _claude_items(text, first_line)
    return _pi_items(text, first_line)
