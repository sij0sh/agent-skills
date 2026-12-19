"""Unified, hook-safe Git operations for vibe-git (stdlib only)."""
from __future__ import annotations

import hashlib
import os
import re
import shutil
import subprocess
import tempfile
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Iterator

DEFAULT_TIMEOUT = 60
SHA_RE = re.compile(r"^[0-9a-f]{40}(?:[0-9a-f]{24})?$")
UNSAFE_MARKERS = ("MERGE_HEAD", "CHERRY_PICK_HEAD", "REVERT_HEAD", "BISECT_LOG", "rebase-merge", "rebase-apply")


class GitError(RuntimeError):
    """Raised when a required Git command fails."""


@dataclass(frozen=True)
class StatusEntry:
    path: str
    old_path: str | None
    index_status: str
    worktree_status: str
    status: str
    mixed_staged: bool


def normalize_repo_path(raw: object) -> str:
    """Return a clean repo-relative POSIX path; reject absolute, `..`, and `.git/` paths."""
    if not isinstance(raw, str) or not raw.strip():
        raise ValueError("repository path must be a non-empty string")
    if "\0" in raw:
        raise ValueError("repository path must not contain NUL")
    if re.match(r"^(?:[a-zA-Z]:|[\\/])", raw):
        raise ValueError(f"repository path must be relative: {raw}")
    cleaned = raw.replace("\\", "/")
    while cleaned.startswith("./"):
        cleaned = cleaned[2:]
    cleaned = cleaned.rstrip("/")
    parts = cleaned.split("/")
    if not cleaned or any(p in ("", ".", "..") for p in parts):
        raise ValueError(f"invalid repository path: {raw}")
    if parts[0] == ".git":
        raise ValueError(f"paths inside .git are not allowed: {raw}")
    return cleaned


def literal_pathspec(path: str) -> str:
    return f":(literal){normalize_repo_path(path)}"


def _classify_status(idx: str, wt: str) -> str:
    pair = f"{idx}{wt}"
    if pair == "??":
        return "untracked"
    if "U" in pair or pair in ("AA", "DD"):
        return "conflicted"
    for code, name in (("R", "renamed"), ("C", "copied"), ("D", "deleted"), ("A", "added"), ("T", "typechanged")):
        if code in pair:
            return name
    return "modified" if "M" in pair else "unknown"


def parse_porcelain_z(raw: str) -> list[StatusEntry]:
    """Parse `git status --porcelain=v1 -z` (renames are `XY new\\0old\\0`)."""
    records = raw.split("\0")
    entries: list[StatusEntry] = []
    idx = 0
    while idx < len(records):
        rec = records[idx]
        idx += 1
        if len(rec) < 4 or rec[2] != " ":
            continue
        i_stat, w_stat = rec[0], rec[1]
        path = normalize_repo_path(rec[3:])
        old_path = None
        if i_stat in ("R", "C") or w_stat in ("R", "C"):
            if idx < len(records) and records[idx]:
                old_path = normalize_repo_path(records[idx])
            idx += 1
        mixed = i_stat not in (" ", "?", "!") and w_stat not in (" ", "?", "!")
        entries.append(StatusEntry(path, old_path, i_stat, w_stat, _classify_status(i_stat, w_stat), mixed))
    entries.sort(key=lambda e: (e.path, e.old_path or ""))
    return entries


class GitClient:
    def __init__(self, cwd: Path | str, timeout: int = DEFAULT_TIMEOUT):
        self.cwd = Path(cwd).resolve()
        self.timeout = timeout
        self._root: Path | None = None

    def run(
        self,
        args: list[str],
        *,
        extra_env: dict[str, str] | None = None,
        check: bool = False,
        ok_codes: tuple[int, ...] = (0,),
        stdin: str | None = None,
        cwd: Path | None = None,
    ) -> subprocess.CompletedProcess[str]:
        env = {**os.environ, "GIT_OPTIONAL_LOCKS": "0", "GIT_TERMINAL_PROMPT": "0", **(extra_env or {})}
        try:
            proc = subprocess.run(
                ["git", *args], cwd=str(cwd or self._root or self.cwd), env=env, input=stdin,
                capture_output=True, text=True, encoding="utf-8", errors="surrogateescape",
                timeout=self.timeout, check=False,
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise GitError(f"git {' '.join(args[:3])} failed: {exc}") from exc
        if check and proc.returncode not in ok_codes:
            detail = proc.stderr.strip() or proc.stdout.strip() or f"exit {proc.returncode}"
            raise GitError(f"git {' '.join(args[:3])} failed: {detail}")
        return proc

    @property
    def root(self) -> Path:
        if self._root is None:
            res = self.run(["rev-parse", "--show-toplevel"], cwd=self.cwd)
            top = res.stdout.strip()
            if res.returncode != 0 or not top:
                raise GitError(f"not inside a Git work tree: {self.cwd}")
            self._root = Path(top).resolve()
        return self._root

    def head(self) -> str | None:
        res = self.run(["rev-parse", "--verify", "--quiet", "HEAD^{commit}"])
        sha = res.stdout.strip()
        return sha if res.returncode == 0 and SHA_RE.match(sha) else None

    def branch(self) -> str | None:
        res = self.run(["symbolic-ref", "--quiet", "--short", "HEAD"])
        name = res.stdout.strip()
        return name if res.returncode == 0 and name else None

    def resolve_commit(self, rev: str) -> str | None:
        res = self.run(["rev-parse", "--verify", "--quiet", f"{rev}^{{commit}}"])
        sha = res.stdout.strip()
        return sha if res.returncode == 0 and SHA_RE.match(sha) else None

    def status(self) -> list[StatusEntry]:
        res = self.run(
            ["-c", "core.quotePath=false", "status", "--porcelain=v1", "-z", "--untracked-files=all", "--renames"],
            check=True,
        )
        return parse_porcelain_z(res.stdout)

    def git_path(self, name: str) -> Path:
        target = Path(self.run(["rev-parse", "--git-path", name], check=True).stdout.strip())
        return target if target.is_absolute() else self.root / target

    def index_file(self) -> Path:
        env_index = os.environ.get("GIT_INDEX_FILE")
        if env_index:
            p = Path(env_index)
            return p if p.is_absolute() else self.root / p
        return self.git_path("index")

    def unsafe_operation(self) -> str | None:
        if self.run(["ls-files", "-u"], check=True).stdout.strip():
            return "unresolved index conflicts"
        for marker in UNSAFE_MARKERS:
            if self.git_path(marker).exists():
                return f"in-progress {marker.lower().replace('_', '-')}"
        return None

    @contextmanager
    def temp_index(self, seed: str = "real") -> Iterator[dict[str, str]]:
        """Yield env for an isolated index seeded from the real index ("real"), a tree-ish, or empty ("")."""
        with tempfile.TemporaryDirectory(prefix="vibe-git-idx-") as tmp:
            env = {"GIT_INDEX_FILE": str(Path(tmp) / "index")}
            real = self.index_file()
            if seed == "real" and real.is_file():
                shutil.copyfile(real, env["GIT_INDEX_FILE"])
            elif seed and seed != "real":
                self.run(["read-tree", seed], extra_env=env, check=True)
            yield env

    def worktree_tree(self) -> str:
        """Tree of the full working tree (tracked + untracked, minus ignored); never touches the real index."""
        with self.temp_index("real") as env:
            index_path = Path(env["GIT_INDEX_FILE"])
            if index_path.is_file():
                # Round-trip through the staged tree so `add -A` sees zero stat data and re-hashes every file.
                staged_tree = self.run(["write-tree"], extra_env=env, check=True).stdout.strip()
                index_path.unlink()
                self.run(["read-tree", staged_tree], extra_env=env, check=True)
            self.run(["add", "-A"], extra_env=env, check=True)
            tree = self.run(["write-tree"], extra_env=env, check=True).stdout.strip()
        if not SHA_RE.match(tree):
            raise GitError(f"invalid working-tree tree: {tree}")
        return tree

    def index_digest(self) -> str:
        raw = self.run(["ls-files", "-s", "-z"], check=True).stdout
        return hashlib.sha256(raw.encode("utf-8", "surrogateescape")).hexdigest()

    def snapshot_id(self) -> str:
        """Deterministic token over HEAD, working tree, and staged index state."""
        head = self.head()
        return f"{head[:12] if head else 'unborn'}:{self.worktree_tree()[:12]}:{self.index_digest()[:8]}"

    def expand_paths_with_renames(self, paths: list[str], entries: list[StatusEntry]) -> list[str]:
        selected = {normalize_repo_path(p) for p in paths}
        for entry in entries:
            if entry.path in selected or (entry.old_path and entry.old_path in selected):
                selected.add(entry.path)
                if entry.old_path and entry.status == "renamed":
                    selected.add(entry.old_path)
        return sorted(selected)

    def record_commit(self, *, message: str, paths: list[str], entries: list[StatusEntry]) -> dict:
        """Commit exact paths through an isolated index with real `git commit` (hooks + signing kept)."""
        expanded = self.expand_paths_with_renames(paths, entries)
        head = self.head()
        head_tree = self.run(["rev-parse", f"{head}^{{tree}}"], check=True).stdout.strip() if head else ""
        with self.temp_index(head or "") as env:
            self.run(["update-index", "--add", "--remove", "-z", "--stdin"], extra_env=env, check=True,
                     stdin="".join(f"{p}\0" for p in expanded))
            tree = self.run(["write-tree"], extra_env=env, check=True).stdout.strip()
            if tree == head_tree:
                raise GitError(f"no effective changes for paths: {', '.join(expanded[:5])}")
            res = self.run(["commit", "--quiet", "-F", "-"], extra_env=env, stdin=message)
            if res.returncode != 0:
                detail = (res.stderr.strip() or res.stdout.strip() or f"exit {res.returncode}")[-1500:]
                raise GitError(f"git commit failed (hook or signing): {detail}")
        sha = self.head()
        if not sha or sha == head:
            raise GitError("git commit reported success but HEAD did not move")
        self.sync_index_paths(sha, expanded)
        return {"sha": sha, "paths": expanded}

    def sync_index_paths(self, rev: str, paths: list[str]) -> None:
        """Point real-index entries for `paths` at `rev` (worktree untouched)."""
        if paths:
            self.run(["reset", "--quiet", rev, "--", *[literal_pathspec(p) for p in paths]], check=True)

    def backup_index(self) -> bytes | None:
        real = self.index_file()
        return real.read_bytes() if real.is_file() else None

    def restore_head_and_index(self, orig_head: str | None, index_bytes: bytes | None) -> None:
        """Undo partial commits without touching working-tree files."""
        cur = self.head()
        if cur != orig_head:
            if orig_head:
                self.run(["update-ref", "-m", "vibe-git: rollback", "HEAD", orig_head], check=True)
            else:
                self.run(["update-ref", "-d", "HEAD"], check=True)
        real = self.index_file()
        if index_bytes is None:
            real.unlink(missing_ok=True)
        else:
            tmp = real.with_name(real.name + ".vibe-git-restore")
            tmp.write_bytes(index_bytes)
            os.replace(tmp, real)
