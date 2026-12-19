"""Shared temp-repo fixtures for vibe-git tests."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = SKILL_DIR / "scripts"
GITFLOW = SCRIPTS_DIR / "gitflow.py"

if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import gitflow  # noqa: E402

GIT_ENV = {
    "GIT_AUTHOR_NAME": "Test Bot", "GIT_AUTHOR_EMAIL": "test@example.com",
    "GIT_COMMITTER_NAME": "Test Bot", "GIT_COMMITTER_EMAIL": "test@example.com",
    "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1",
}


def git(repo: Path, *args: str) -> str:
    proc = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, check=True,
                          env={**os.environ, **GIT_ENV})
    return proc.stdout.strip()


def cli(repo: Path, *args: str, stdin: str | None = None) -> subprocess.CompletedProcess[str]:
    return subprocess.run([sys.executable, str(GITFLOW), "--root", str(repo), *args], input=stdin,
                          capture_output=True, text=True, check=False, env={**os.environ, **GIT_ENV})


def commit_spec(cid: str, paths: list[str], deps: list[str] | None = None, **extra: object) -> dict:
    return {"id": cid, "kind": "feature", "subject": f"Commit {cid}", "rationale": f"Rationale for {cid}",
            "paths": paths, "dependsOn": deps or [], **extra}


class RepoCase(unittest.TestCase):
    """Fresh repo per test with one base commit (set `unborn = True` to skip it)."""

    unborn = False

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.repo = Path(self._tmp.name).resolve()
        git(self.repo, "init", "-q", "-b", "main")
        git(self.repo, "config", "user.email", "test@example.com")
        git(self.repo, "config", "user.name", "Test Bot")
        git(self.repo, "config", "commit.gpgsign", "false")
        if not self.unborn:
            self.write("base.txt", "base\n")
            git(self.repo, "add", "base.txt")
            git(self.repo, "commit", "-q", "-m", "base")

    def tearDown(self) -> None:
        shutil.rmtree(gitflow.run_dir(self.repo), ignore_errors=True)
        self._tmp.cleanup()

    def write(self, rel: str, text: str) -> Path:
        path = self.repo / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    def read(self, rel: str) -> str:
        return (self.repo / rel).read_text(encoding="utf-8")

    def scan(self) -> dict:
        res = cli(self.repo, "scan")
        self.assertEqual(res.returncode, 0, res.stderr)
        return json.loads((gitflow.run_dir(self.repo) / "scan-packet.json").read_text(encoding="utf-8"))

    def commit(self, plan: dict) -> subprocess.CompletedProcess[str]:
        return cli(self.repo, "commit", "--plan", "-", stdin=json.dumps(plan))

    def log(self) -> list[str]:
        return git(self.repo, "log", "--format=%s").splitlines()

    def flags(self, packet: dict) -> set[str]:
        return {f["flag"] for f in packet["flags"]}
