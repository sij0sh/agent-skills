"""Batched working-tree scanner, pre-commit watch-out flags, and fair-budgeted diffs."""
from __future__ import annotations

import json
import posixpath
import re
import tomllib
from pathlib import Path

from git_ops import GitClient, StatusEntry, literal_pathspec, normalize_repo_path

SCHEMA_ID = "vibe-git.scan-packet/1"
CODE_EXTS = {".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs", ".py", ".rs", ".go", ".java", ".kt", ".rb", ".swift", ".c",
             ".cc", ".cpp", ".h", ".hpp", ".cs", ".php", ".scala", ".sh", ".lua", ".dart", ".vue", ".svelte"}
TEST_RE = re.compile(
    r"(\.(test|spec)\.[cm]?[jt]sx?$)|((^|/)test_[^/]+\.py$)|(_test\.(py|rs|go)$)|((^|/)(tests?|__tests__|spec)/)"
)
SECRET_NAME_RE = re.compile(
    r"((^|/)\.env(\.[^/]*)?$)|((^|/)id_(rsa|dsa|ecdsa|ed25519)$)|(\.(pem|p12|pfx|key|keystore|jks)$)"
    r"|((^|/)(credentials|secrets?)\.(json|ya?ml|toml)$)|((^|/)\.(npmrc|pypirc|netrc)$)", re.I)
SECRET_NAME_OK_RE = re.compile(r"\.(example|sample|template|dist)$", re.I)
SECRET_BODY_RE = re.compile(
    r"(AKIA[0-9A-Z]{16}|gh[pousr]_[A-Za-z0-9]{36,}|github_pat_[A-Za-z0-9_]{40,}|sk-[A-Za-z0-9_-]{20,}"
    r"|xox[abpr]-[A-Za-z0-9-]{10,}|AIza[0-9A-Za-z_-]{35}|-----BEGIN (?:RSA |EC |DSA |OPENSSH |PGP )?PRIVATE KEY-----)"
)
MANIFESTS = ("package.json", "Cargo.toml", "pyproject.toml", "requirements.txt", "go.mod")
HARD_PATH_RE = re.compile(r"(^|/)(schemas?|migrations?)/|\.schema\.json$|\.sql$", re.I)
READ_CAP = 2_000_000
SCAN_CAP = 256_000


def is_test(path: str) -> bool:
    return bool(TEST_RE.search(path))


def is_code(path: str) -> bool:
    return posixpath.splitext(path)[1].lower() in CODE_EXTS


def _read_text(root: Path, path: str) -> tuple[str | None, bool]:
    """Return (text or None, binary) for a worktree file, capped at READ_CAP bytes."""
    target = root / path
    if not target.is_file() or target.is_symlink():
        return None, False
    with target.open("rb") as fh:
        raw = fh.read(READ_CAP)
    if b"\0" in raw[:8192]:
        return None, True
    return raw.decode("utf-8", "replace"), False


def _line_count(text: str | None) -> int:
    if not text:
        return 0
    return text.count("\n") + (0 if text.endswith("\n") else 1)


def secret_hit(path: str, text: str | None) -> bool:
    if SECRET_NAME_RE.search(path) and not SECRET_NAME_OK_RE.search(path):
        return True
    return bool(text) and len(text) <= SCAN_CAP and bool(SECRET_BODY_RE.search(text))


def secret_paths(client: GitClient, entries: list[StatusEntry]) -> set[str]:
    hits: set[str] = set()
    for entry in entries:
        text = None if entry.status == "deleted" else _read_text(client.root, entry.path)[0]
        if secret_hit(entry.path, text):
            hits.add(entry.path)
    return hits


def batched_numstat(client: GitClient, head: str | None) -> dict[str, tuple[int, int, bool]]:
    """HEAD-vs-worktree numstat for tracked paths; `-z` renames are `ins\\tdel\\t\\0old\\0new\\0`."""
    if not head:
        return {}
    res = client.run(["-c", "core.quotePath=false", "diff", "--no-ext-diff", "--no-color", "--numstat", "-z",
                      "--find-renames", head], check=True)
    parts = res.stdout.split("\0")
    stats: dict[str, tuple[int, int, bool]] = {}
    i = 0
    while i < len(parts):
        fields = parts[i].split("\t")
        i += 1
        if len(fields) < 3:
            continue
        ins_s, del_s, path = fields[0], fields[1], fields[2]
        if path == "" and i + 1 < len(parts):
            path = parts[i + 1]
            i += 2
        binary = ins_s == "-" or del_s == "-"
        stats[path] = (0 if binary else int(ins_s or 0), 0 if binary else int(del_s or 0), binary)
    return stats


def _pep508_names(items: object) -> set[str]:
    names: set[str] = set()
    for item in items if isinstance(items, list) else []:
        m = re.match(r"\s*([A-Za-z0-9][A-Za-z0-9_.-]*)", item) if isinstance(item, str) else None
        if m:
            names.add(m.group(1).lower())
    return names


def manifest_deps(name: str, text: str) -> set[str]:
    deps: set[str] = set()
    try:
        if name == "package.json":
            data = json.loads(text)
            for key in ("dependencies", "devDependencies", "peerDependencies", "optionalDependencies"):
                deps.update((data.get(key) or {}).keys())
        elif name == "Cargo.toml":
            data = tomllib.loads(text)
            tables = [data, data.get("workspace") or {}, *(data.get("target") or {}).values()]
            for tbl in tables:
                for key in ("dependencies", "dev-dependencies", "build-dependencies"):
                    deps.update((tbl.get(key) or {}).keys())
        elif name == "pyproject.toml":
            data = tomllib.loads(text)
            project = data.get("project") or {}
            deps |= _pep508_names(project.get("dependencies"))
            for group in (project.get("optional-dependencies") or {}).values():
                deps |= _pep508_names(group)
            for group in (data.get("dependency-groups") or {}).values():
                deps |= _pep508_names(group)
            poetry = (data.get("tool") or {}).get("poetry") or {}
            for key in ("dependencies", "dev-dependencies"):
                deps.update(k.lower() for k in (poetry.get(key) or {}) if k.lower() != "python")
        elif name == "requirements.txt":
            deps |= _pep508_names([ln for ln in text.splitlines() if not ln.lstrip().startswith(("#", "-"))])
        elif name == "go.mod":
            deps.update(m.group(1) for m in re.finditer(r"^\s*(?:require\s+)?([a-z0-9.-]+\.[a-z]+/\S+)\s+v", text, re.M))
    except (ValueError, AttributeError, TypeError, tomllib.TOMLDecodeError):
        return set()
    return deps


def detect_new_deps(client: GitClient, head: str | None, changes: list[dict]) -> list[str]:
    added: set[str] = set()
    for change in changes:
        name = posixpath.basename(change["path"])
        if name not in MANIFESTS or change["status"] == "deleted":
            continue
        text, _ = _read_text(client.root, change["path"])
        old_text = ""
        if head:
            old = client.run(["show", f"{head}:{change.get('oldPath') or change['path']}"])
            old_text = old.stdout if old.returncode == 0 else ""
        added |= manifest_deps(name, text or "") - manifest_deps(name, old_text)
    return sorted(added)


def _flag(flag: str, severity: str, witness: str, paths: list[str]) -> dict:
    return {"flag": flag, "severity": severity, "witness": witness, "paths": paths[:6]}


def build_flags(changes: list[dict], new_deps: list[str]) -> list[dict]:
    secrets = [c["path"] for c in changes if c.get("secretRisk")]
    mixed = [c["path"] for c in changes if c["mixedStaged"]]
    product = [c for c in changes if is_code(c["path"]) and not is_test(c["path"])]
    tests = [c for c in changes if is_test(c["path"])]
    prod_churn = sum(c["insertions"] + c["deletions"] for c in product)
    test_add = sum(c["insertions"] for c in tests)
    test_del = sum(c["deletions"] for c in tests)
    bloat = [c for c in product if c.get("lines", 0) > 500 or c["insertions"] > 200]
    flags: list[dict] = []
    if secrets:
        flags.append(_flag("SECRET_RISK", "high", f"Possible secret or credential file: {', '.join(secrets[:4])}", secrets))
    if mixed:
        flags.append(_flag("MIXED_STAGED", "high", f"Both staged and unstaged edits: {', '.join(mixed[:4])}", mixed))
    if prod_churn and test_del > test_add:
        flags.append(_flag("TEST_WEAKENED", "high", f"Tests shrink (-{test_del} / +{test_add}) while product code changes",
                           [c["path"] for c in tests]))
    if bloat:
        detail = "; ".join(f"{c['path']} ({c.get('lines', 0)} lines, +{c['insertions']})" for c in bloat[:3])
        flags.append(_flag("BLOAT_CEILING", "med", f"Large file or growth: {detail}", [c["path"] for c in bloat]))
    if new_deps:
        manifests = [c["path"] for c in changes if posixpath.basename(c["path"]) in MANIFESTS]
        flags.append(_flag("NEW_DEPENDENCY", "med", f"New package(s): {', '.join(new_deps[:6])}", manifests))
    if prod_churn > 30 and not tests:
        flags.append(_flag("UNVERIFIED_LARGE", "med", f"{prod_churn} product lines changed with no test files touched",
                           [c["path"] for c in product]))
    return flags


def reversibility(changes: list[dict], flags: list[dict], new_deps: list[str]) -> tuple[str, list[str]]:
    reasons: list[str] = []
    if new_deps:
        reasons.append("adds external dependency")
    if any(HARD_PATH_RE.search(c["path"]) for c in changes):
        reasons.append("touches schema or migration files")
    if reasons:
        return "hard", reasons
    if any(f["severity"] == "high" for f in flags):
        reasons.append("high-severity watch-out flag")
    if len(changes) > 5:
        reasons.append("more than five files changed")
    if any(c["status"] in ("deleted", "renamed") for c in changes):
        reasons.append("deletes or renames files")
    if reasons:
        return "moderate", reasons
    return "easy", ["small isolated working-tree change"]


def scan_working_tree(client: GitClient, baseline: dict[str, str | None] | None = None) -> dict:
    """Build the full scan packet. `baseline` maps preexisting dirty paths to their blob id at baseline time."""
    root = client.root
    head = client.head()
    entries = client.status()
    numstat = batched_numstat(client, head)
    baseline = baseline or {}
    current_blobs = worktree_blobs(client, [e.path for e in entries if e.path in baseline])
    changes: list[dict] = []
    for entry in entries:
        untracked = entry.status == "untracked" or head is None
        text, binary = (None, False) if entry.status == "deleted" else _read_text(root, entry.path)
        if untracked:
            ins, dels = (0 if binary else _line_count(text)), 0
        else:
            ins, dels, nb = numstat.get(entry.path, (0, 0, False))
            binary = binary or nb
        change = {
            "path": entry.path,
            **({"oldPath": entry.old_path} if entry.old_path else {}),
            "status": entry.status,
            "indexStatus": entry.index_status,
            "worktreeStatus": entry.worktree_status,
            "mixedStaged": entry.mixed_staged,
            "preexisting": entry.path in baseline,
            "insertions": ins,
            "deletions": dels,
            "lines": _line_count(text),
            "binary": binary,
            "secretRisk": secret_hit(entry.path, text),
            "test": is_test(entry.path),
        }
        if entry.path in baseline:
            change["editedSinceBaseline"] = current_blobs.get(entry.path) != baseline[entry.path]
        changes.append(change)
    new_deps = detect_new_deps(client, head, changes)
    flags = build_flags(changes, new_deps)
    rev, reasons = reversibility(changes, flags, new_deps)
    return {
        "schema": SCHEMA_ID,
        "root": str(root),
        "branch": client.branch(),
        "head": head,
        "snapshotId": client.snapshot_id(),
        "unsafeOperation": client.unsafe_operation(),
        "baselineRecorded": bool(baseline),
        "changes": changes,
        "newDependencies": new_deps,
        "flags": flags,
        "reversibility": rev,
        "reversibilityReasons": reasons,
        "inspectorDetected": (root / "docs" / "report-data" / "map.json").is_file(),
    }


def worktree_blobs(client: GitClient, paths: list[str]) -> dict[str, str | None]:
    """Blob id of each worktree file (None when absent), via one `hash-object --stdin-paths`."""
    present = [p for p in paths if (client.root / p).is_file() or (client.root / p).is_symlink()]
    blobs: dict[str, str | None] = {p: None for p in paths}
    if present:
        out = client.run(["hash-object", "--stdin-paths"], stdin="".join(f"{p}\n" for p in present), check=True)
        blobs.update(zip(present, out.stdout.split()))
    return blobs


def _truncate_utf8(text: str, max_bytes: int) -> tuple[str, bool]:
    encoded = text.encode("utf-8", "surrogateescape")
    if len(encoded) <= max_bytes:
        return text, False
    sliced = encoded[:max_bytes].decode("utf-8", errors="ignore").rstrip("\r\n")
    return f"{sliced}\n[diff truncated at {max_bytes} bytes]", True


def budgeted_diffs(client: GitClient, paths: list[str], max_total_bytes: int = 24_000) -> list[dict]:
    """Fair-budgeted HEAD-vs-worktree diffs: each file gets an equal share of what remains."""
    entries = {e.path: e for e in client.status()}
    aliases = {e.old_path: e.path for e in entries.values() if e.old_path}
    head = client.head()
    normalized = list(dict.fromkeys(aliases.get(p, p) for p in (normalize_repo_path(p) for p in paths)))
    remaining = max(0, max_total_bytes)
    results: list[dict] = []
    for idx, path in enumerate(normalized):
        budget = max(512, remaining // max(1, len(normalized) - idx))
        entry = entries.get(path)
        if not entry:
            results.append({"path": path, "error": "path has no uncommitted changes"})
            continue
        if entry.status == "untracked" or head is None:
            text, binary = _read_text(client.root, path)
            raw = "[binary file]" if binary else "\n".join(f"+{ln}" for ln in (text or "").splitlines())
            raw = f"new file: {path}\n{raw}"
        else:
            specs = [literal_pathspec(p) for p in (entry.old_path, path) if p]
            raw = client.run(["diff", "--no-ext-diff", "--no-color", "--find-renames", head, "--", *specs],
                             check=True, ok_codes=(0, 1)).stdout
        clipped, truncated = _truncate_utf8(raw, budget)
        remaining = max(0, remaining - len(clipped.encode("utf-8", "surrogateescape")))
        results.append({"path": path, "status": entry.status, "mixedStaged": entry.mixed_staged,
                        "diff": clipped, "truncated": truncated})
    return results
