"""Upfront CommitPlan validation and topological DAG sorting (stdlib only, zero mutations)."""
from __future__ import annotations

import re
from collections import deque

from git_ops import StatusEntry, normalize_repo_path

ID_RE = re.compile(r"^[a-z][a-z0-9_-]{0,31}$")
KINDS = ("feature", "fix", "refactor", "chore", "revert")
PLAN_KEYS = {"snapshotId", "commits", "deferred"}
COMMIT_KEYS = {"id", "kind", "subject", "rationale", "paths", "dependsOn", "ackMixedStaged", "ackSecretRisk"}
DEFERRED_KEYS = {"path", "reason"}
MAX_SUBJECT = 120
MAX_RATIONALE = 600


def _unknown(obj: dict, allowed: set[str], where: str, errors: list[str]) -> None:
    for key in obj:
        if key not in allowed:
            errors.append(f"{where} has unknown field: {key}")


def _check_text(cid: str, raw: dict, errors: list[str]) -> None:
    if raw.get("kind") not in KINDS:
        errors.append(f"commit {cid}: kind must be one of {', '.join(KINDS)}")
    subject = raw.get("subject")
    if (not isinstance(subject, str) or len(subject.strip()) < 3 or len(subject.strip()) > MAX_SUBJECT
            or "\n" in subject or "\r" in subject):
        errors.append(f"commit {cid}: subject must be one line of 3-{MAX_SUBJECT} chars")
    rationale = raw.get("rationale")
    if not isinstance(rationale, str) or not 5 <= len(rationale.strip()) <= MAX_RATIONALE:
        errors.append(f"commit {cid}: rationale must be 5-{MAX_RATIONALE} chars")
    for flag in ("ackMixedStaged", "ackSecretRisk"):
        if flag in raw and not isinstance(raw[flag], bool):
            errors.append(f"commit {cid}: {flag} must be a boolean")


def validate_commit_plan(
    plan: object,
    *,
    expected_snapshot: str,
    status_entries: list[StatusEntry],
    secret_paths: set[str] | frozenset[str] = frozenset(),
) -> tuple[list[str], list[str]]:
    """Return (errors, topological_order). Callers must not mutate anything unless errors is empty."""
    errors: list[str] = []
    if not isinstance(plan, dict):
        return ["plan must be a JSON object"], []
    _unknown(plan, PLAN_KEYS, "plan", errors)
    snap = plan.get("snapshotId")
    if snap != expected_snapshot:
        errors.append(f"stale or invalid snapshotId: expected {expected_snapshot}, got {snap!r} (re-run scan)")
    raw_commits = plan.get("commits")
    if not isinstance(raw_commits, list) or not raw_commits:
        return [*errors, "plan.commits must be a non-empty array"], []

    by_path = {e.path: e for e in status_entries}
    aliases = {e.old_path: e.path for e in status_entries if e.old_path and e.status == "renamed"}
    owner: dict[str, str] = {}
    ids: list[str] = []
    deps_by_id: dict[str, list[str]] = {}

    def claim(raw_path: object, who: str) -> str | None:
        try:
            path = normalize_repo_path(raw_path)
        except ValueError as exc:
            errors.append(f"{who}: {exc}")
            return None
        path = aliases.get(path, path)
        if path not in by_path:
            errors.append(f"{who}: path has no uncommitted changes: {path}")
            return None
        if path in owner:
            errors.append(f"path {path} assigned twice ({owner[path]} and {who})")
            return None
        owner[path] = who
        return path

    for idx, raw in enumerate(raw_commits):
        if not isinstance(raw, dict):
            errors.append(f"commits[{idx}] must be an object")
            continue
        _unknown(raw, COMMIT_KEYS, f"commits[{idx}]", errors)
        cid = raw.get("id")
        if not isinstance(cid, str) or not ID_RE.match(cid):
            errors.append(f"commits[{idx}].id must match {ID_RE.pattern}")
            cid = f"#{idx}"
        elif cid in deps_by_id:
            errors.append(f"duplicate commit id: {cid}")
            cid = f"#{idx}"
        else:
            ids.append(cid)
        _check_text(cid, raw, errors)

        raw_paths = raw.get("paths")
        if not isinstance(raw_paths, list) or not raw_paths:
            errors.append(f"commit {cid}: paths must be a non-empty array")
            raw_paths = []
        for p_raw in raw_paths:
            path = claim(p_raw, f"commit {cid}")
            if path is None:
                continue
            if by_path[path].mixed_staged and raw.get("ackMixedStaged") is not True:
                errors.append(f"commit {cid}: {path} has staged and unstaged edits; defer it or set ackMixedStaged=true "
                              "(the full working-tree version is committed)")
            if by_path[path].status == "conflicted":
                errors.append(f"commit {cid}: {path} is conflicted; resolve it first")
            if path in secret_paths and raw.get("ackSecretRisk") is not True:
                errors.append(f"commit {cid}: {path} may contain a secret; defer it, or set ackSecretRisk=true "
                              "only after the user confirms it is safe")

        raw_deps = raw.get("dependsOn")
        if not isinstance(raw_deps, list) or any(not isinstance(d, str) or not d for d in raw_deps):
            errors.append(f"commit {cid}: dependsOn must be an array of commit ids")
            raw_deps = []
        if cid in raw_deps:
            errors.append(f"commit {cid} cannot depend on itself")
        deps_by_id[cid] = [d for d in dict.fromkeys(raw_deps) if d != cid]

    raw_deferred = plan.get("deferred", [])
    if not isinstance(raw_deferred, list):
        errors.append("plan.deferred must be an array")
        raw_deferred = []
    for idx, item in enumerate(raw_deferred):
        if not isinstance(item, dict):
            errors.append(f"deferred[{idx}] must be an object")
            continue
        _unknown(item, DEFERRED_KEYS, f"deferred[{idx}]", errors)
        reason = item.get("reason")
        if not isinstance(reason, str) or not 3 <= len(reason.strip()) <= 200:
            errors.append(f"deferred[{idx}].reason must be 3-200 chars")
        claim(item.get("path"), "deferred")

    for path in sorted(by_path):
        if path not in owner:
            errors.append(f"changed path missing from plan (assign to a commit or deferred): {path}")

    order = topo_sort(ids, deps_by_id, errors)
    return errors, order


def topo_sort(ids: list[str], deps_by_id: dict[str, list[str]], errors: list[str]) -> list[str]:
    """Kahn sort, stable in plan order."""
    valid = set(ids)
    indegree = {cid: 0 for cid in ids}
    children: dict[str, list[str]] = {cid: [] for cid in ids}
    for cid in ids:
        for dep in deps_by_id.get(cid, ()):
            if dep not in valid:
                errors.append(f"commit {cid} depends on unknown commit: {dep}")
                continue
            indegree[cid] += 1
            children[dep].append(cid)
    ready = deque(cid for cid in ids if indegree[cid] == 0)
    order: list[str] = []
    while ready:
        cur = ready.popleft()
        order.append(cur)
        for nxt in children[cur]:
            indegree[nxt] -= 1
            if indegree[nxt] == 0:
                ready.append(nxt)
    if len(order) != len(ids):
        errors.append("commit dependency graph contains a cycle: " + ", ".join(c for c in ids if c not in order))
        return []
    return order


def commit_message(spec: dict) -> str:
    return f"{spec['subject'].strip()}\n\n{spec['rationale'].strip()}\n\nVibe-Kind: {spec['kind']}\n"
