"""Invisible savepoints under refs/vibe-git/savepoints/* and safe, index-preserving rewind."""
from __future__ import annotations

import datetime as dt
import re

from git_ops import GitClient, GitError, normalize_repo_path

REF_PREFIX = "refs/vibe-git/savepoints/"
SUBJECT_PREFIX = "vibe-git savepoint: "
SLUG_RE = re.compile(r"[^a-z0-9_-]+")


def _slug(label: str) -> str:
    return SLUG_RE.sub("-", label.lower().strip()).strip("-")[:40] or "snapshot"


def create_savepoint(client: GitClient, label: str, tree: str | None = None) -> dict:
    """Snapshot the full working tree (tracked + untracked, minus ignored); HEAD, index, and stash untouched."""
    head = client.head()
    label = " ".join(label.split()) or "snapshot"
    tree = tree or client.worktree_tree()
    now = dt.datetime.now(dt.timezone.utc)
    ts = now.strftime("%Y%m%dT%H%M%S") + f"{now.microsecond // 1000:03d}Z"
    body = f"{SUBJECT_PREFIX}{label}\n\nVibe-Savepoint-Branch: {client.branch() or 'detached'}\n"
    args = ["commit-tree", tree, *(["-p", head] if head else []), "-F", "-"]
    sha = client.run(args, stdin=body, check=True,
                     extra_env={"GIT_AUTHOR_NAME": "vibe-git", "GIT_AUTHOR_EMAIL": "vibe-git@localhost",
                                "GIT_COMMITTER_NAME": "vibe-git", "GIT_COMMITTER_EMAIL": "vibe-git@localhost"}
                     ).stdout.strip()
    base = f"{REF_PREFIX}{ts}-{_slug(label)}"
    for n in range(1, 100):
        ref = base if n == 1 else f"{base}-{n}"
        if client.run(["update-ref", ref, sha, ""]).returncode == 0:
            return {"ref": ref, "name": ref[len(REF_PREFIX):], "sha": sha, "tree": tree, "head": head,
                    "label": label, "createdAt": now.isoformat(timespec="seconds")}
    raise GitError(f"could not create a unique savepoint ref under {base}")


def list_savepoints(client: GitClient, limit: int = 20) -> list[dict]:
    fmt = "%(refname)%00%(objectname)%00%(creatordate:iso-strict)%00%(subject)%00%(parent)"
    res = client.run(["for-each-ref", "--sort=-refname", f"--count={max(1, limit)}", f"--format={fmt}", REF_PREFIX],
                     check=True)
    items: list[dict] = []
    for line in res.stdout.splitlines():
        parts = line.split("\0")
        if len(parts) != 5:
            continue
        ref, sha, date, subject, parent = parts
        label = subject[len(SUBJECT_PREFIX):] if subject.startswith(SUBJECT_PREFIX) else subject
        items.append({"ref": ref, "name": ref[len(REF_PREFIX):], "sha": sha, "createdAt": date,
                      "label": label, "head": parent.split()[0] if parent else None})
    return items


def drop_savepoint(client: GitClient, target: str) -> str:
    ref = target if target.startswith(REF_PREFIX) else f"{REF_PREFIX}{target}"
    client.run(["update-ref", "-d", ref], check=True)
    return ref


def resolve_target(client: GitClient, target: str) -> tuple[str, str]:
    """Resolve a savepoint name, full ref, or any revision to (label, commit sha)."""
    candidates = [target] if target.startswith("refs/") else [f"{REF_PREFIX}{target}", target]
    for cand in candidates:
        sha = client.resolve_commit(cand)
        if sha:
            return cand, sha
    raise GitError(f"unknown savepoint or revision: {target} (list with `savepoint --list`)")


def _diff_trees(client: GitClient, old_tree: str, new_tree: str, paths: list[str] | None) -> list[tuple[str, str]]:
    """Return [(status, path)] needed to turn old_tree into new_tree, renames disabled."""
    args = ["-c", "core.quotePath=false", "diff-tree", "-r", "-z", "--no-renames", "--name-status", old_tree, new_tree]
    if paths:
        args += ["--", *[f":(literal){normalize_repo_path(p)}" for p in paths]]
    parts = client.run(args, check=True).stdout.split("\0")
    return [(parts[i], parts[i + 1]) for i in range(0, len(parts) - 1, 2) if parts[i]]


def rewind_to(client: GitClient, target: str, paths: list[str] | None = None, dry_run: bool = False) -> dict:
    """Restore working-tree files from a savepoint or revision. Index and HEAD stay untouched.

    A safety savepoint of the current state is always taken first, so a rewind can itself be rewound.
    """
    label, sha = resolve_target(client, target)
    current_tree = client.worktree_tree()
    target_tree = client.run(["rev-parse", f"{sha}^{{tree}}"], check=True).stdout.strip()
    changes = _diff_trees(client, current_tree, target_tree, paths)
    restore = sorted(p for st, p in changes if st != "D")
    delete = sorted(p for st, p in changes if st == "D")
    result = {"target": label, "restored": sha, "restore": restore, "delete": delete, "dryRun": dry_run,
              "safetySavepoint": None}
    if dry_run or not changes:
        return result
    safety = create_savepoint(client, f"auto-before-rewind {label.removeprefix(REF_PREFIX)[:40]}", tree=current_tree)
    result["safetySavepoint"] = safety["ref"]
    for path in delete:
        _remove_file(client, path)
    if restore:
        client.run(["restore", f"--source={sha}", "--worktree", "--pathspec-from-file=-", "--pathspec-file-nul"],
                   stdin="".join(f":(literal){p}\0" for p in restore), check=True)
    return result


def _remove_file(client: GitClient, path: str) -> None:
    target = client.root / normalize_repo_path(path)
    if target.is_symlink() or target.is_file():
        target.unlink()
    parent = target.parent
    while parent != client.root and parent.is_dir() and not any(parent.iterdir()):
        parent.rmdir()
        parent = parent.parent
