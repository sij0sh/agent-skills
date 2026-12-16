"""Git helpers and parent-tree scanning for the commit receipt engine."""
from __future__ import annotations

import io
import re
import subprocess
import tarfile
import tempfile
from pathlib import Path

import scan_facts


def _git(root, *args, timeout=30):
    try:
        proc = subprocess.run(
            ["git", *args], cwd=root, capture_output=True, text=True,
            timeout=timeout, check=False, errors="replace",
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    return proc.stdout if proc.returncode == 0 else None


def _git_ok(root, *args):
    try:
        proc = subprocess.run(
            ["git", *args], cwd=root, capture_output=True, text=True,
            timeout=30, check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return False
    return proc.returncode == 0


def resolve_commit(root, rev):
    out = _git(root, "rev-parse", "--verify", f"{rev}^{{commit}}")
    return out.strip() if out else None


def _parse_numstat(raw):
    mapping = {}
    for line in (raw or "").splitlines():
        parts = line.split("\t", 2)
        if len(parts) != 3:
            continue
        added = 0 if parts[0] == "-" else int(parts[0] or 0)
        deleted = 0 if parts[1] == "-" else int(parts[1] or 0)
        mapping[parts[2]] = (added, deleted)
    return mapping


def _numstat_lookup(mapping, path, old_path=None):
    if path in mapping:
        return mapping[path]
    if old_path and old_path in mapping:
        return mapping[old_path]
    for raw, value in mapping.items():
        if " => " not in raw:
            continue
        m = re.match(r"^(.*)\{([^{}]*)\s=>\s([^{}]*)\}(.*)$", raw)
        candidate = f"{m.group(1)}{m.group(3)}{m.group(4)}" if m else raw.split(" => ")[-1]
        if candidate == path or (old_path and raw == f"{old_path} => {path}"):
            return value
    return (0, 0)


def changed_entries(root, rev, parent):
    if parent:
        name_raw = _git(root, "diff", "--name-status", "-M", parent, rev)
        num_raw = _git(root, "diff", "--numstat", "-M", parent, rev)
    else:
        name_raw = _git(root, "diff-tree", "--root", "--no-commit-id", "-r", "--name-status", "-M", rev)
        num_raw = _git(root, "diff-tree", "--root", "--no-commit-id", "-r", "--numstat", "-M", rev)
    num = _parse_numstat(num_raw)
    entries = []
    for line in (name_raw or "").splitlines():
        parts = line.split("\t")
        if not parts or not parts[0]:
            continue
        code = parts[0]
        if code.startswith("R") and len(parts) >= 3:
            old, new = parts[1], parts[2]
            added, deleted = _numstat_lookup(num, new, old)
            entries.append({"path": new, "old_path": old, "status": "R",
                            "added": added, "deleted": deleted})
        elif code.startswith("C") and len(parts) >= 3:
            new = parts[2]
            added, deleted = _numstat_lookup(num, new)
            entries.append({"path": new, "old_path": None, "status": "A",
                            "added": added, "deleted": deleted})
        elif len(parts) >= 2:
            path = parts[1]
            status = code[0]
            added, deleted = _numstat_lookup(num, path)
            entries.append({"path": path, "old_path": None, "status": status,
                            "added": added, "deleted": deleted})
    return entries


def scan_parent_facts(root, parent, days):
    with tempfile.TemporaryDirectory(prefix="inspector-parent-") as td:
        if parent:
            try:
                proc = subprocess.run(
                    ["git", "archive", "--format=tar", parent], cwd=root,
                    capture_output=True, timeout=60, check=False,
                )
                if proc.returncode == 0:
                    with tarfile.open(fileobj=io.BytesIO(proc.stdout)) as tf:
                        tf.extractall(td, filter="data")
            except (OSError, subprocess.TimeoutExpired, tarfile.TarError):
                pass
        return scan_facts.scan_repo(td, days=days, use_remember=False)
