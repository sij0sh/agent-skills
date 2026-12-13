"""GitHub Actions CI verification with strict success allowlist and log retrieval."""
from __future__ import annotations

import json
import re
import shutil
import subprocess
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

from core import git_cmd, read_workflows

GITHUB_REMOTE_RE = re.compile(r'github\.com[:/]([^/\s]+)/([^/\s]+?)(?:\.git)?$')
PASS_CONCLUSIONS = {'success'}
HARD_FAIL_CONCLUSIONS = {'failure', 'timed_out', 'cancelled', 'action_required', 'stale'}
ANSI_RE = re.compile(r'\x1b\[[0-9;?]*[ -/]*[@-~]')
LOG_TS_RE = re.compile(r'^\ufeff?\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?Z ')
API_HEADERS = {'Accept': 'application/vnd.github+json', 'User-Agent': 'foundation-guardrails'}


def _gh_api_get(endpoint: str, use_gh: bool) -> tuple[Any | None, str | None]:
    if use_gh:
        try:
            proc = subprocess.run(['gh', 'api', endpoint], capture_output=True, text=True, timeout=20)
        except (OSError, subprocess.SubprocessError) as exc:
            return None, f'Failed to run `gh api {endpoint}`: {exc}'
        if proc.returncode != 0:
            msg = (proc.stderr or proc.stdout).strip().splitlines()
            first = msg[0] if msg else f'exit {proc.returncode}'
            return None, f'`gh api {endpoint}` failed: {first}; check `gh auth status` (needs Actions: read).'
        try:
            return json.loads(proc.stdout), None
        except ValueError as exc:
            return None, f'Invalid JSON from `gh api {endpoint}`: {exc}'

    req = urllib.request.Request(f'https://api.github.com/{endpoint.lstrip("/")}', headers=API_HEADERS)
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            return json.loads(resp.read().decode('utf-8')), None
    except urllib.error.HTTPError as exc:
        if exc.code in (401, 403, 404):
            return None, f'GitHub API HTTP {exc.code} for {endpoint}; run `gh auth login` for private repos.'
        return None, f'GitHub API HTTP {exc.code} for {endpoint}.'
    except (OSError, ValueError) as exc:
        return None, f'GitHub API request failed ({endpoint}): {exc}'


def _fetch_job_log_tail(owner: str, repo: str, job_id: int, job_name: str) -> list[str]:
    try:
        proc = subprocess.run(
            ['gh', 'api', '--allow-escape-sequences', f'repos/{owner}/{repo}/actions/jobs/{job_id}/logs'],
            capture_output=True, text=True, timeout=30,
        )
    except (OSError, subprocess.SubprocessError):
        return []
    if proc.returncode != 0 or not proc.stdout.strip():
        return []
    cleaned = [LOG_TS_RE.sub('', ANSI_RE.sub('', ln)).rstrip() for ln in proc.stdout.splitlines()]
    lines = [ln for ln in cleaned if ln.strip()]
    errors = [ln for ln in lines if '##[error]' in ln][:20]
    tail = lines[-30:]
    out = [f'  log for job "{job_name}":']
    if errors:
        out.append('  ##[error] lines:')
        out.extend(f'    {ln}' for ln in errors)
    out.append(f'  last {len(tail)} lines:')
    out.extend(f'    {ln}' for ln in tail)
    return out


def _collect_failures(owner: str, repo: str, failed_runs: list[dict[str, Any]], use_gh: bool) -> list[str]:
    details: list[str] = []
    for run_info in failed_runs:
        name = run_info.get('name', 'unnamed')
        concl = run_info.get('conclusion') or 'unknown'
        url = run_info.get('html_url', '')
        details.append(f'Workflow "{name}" finished with {concl}' + (f' ({url})' if url else ''))
        run_id = run_info.get('id')
        if run_id is None:
            continue
        jobs_data, err = _gh_api_get(f'repos/{owner}/{repo}/actions/runs/{run_id}/jobs?per_page=100', use_gh)
        if err:
            details.append(f'  {err}')
            continue
        for job in (jobs_data.get('jobs') or []) if isinstance(jobs_data, dict) else []:
            if job.get('conclusion') not in HARD_FAIL_CONCLUSIONS:
                continue
            j_name = job.get('name', 'unnamed')
            j_url = job.get('html_url', '')
            details.append(f'  job "{j_name}" [{job.get("conclusion")}]' + (f' ({j_url})' if j_url else ''))
            for step in job.get('steps') or []:
                if step.get('conclusion') in HARD_FAIL_CONCLUSIONS:
                    details.append(
                        f'    step {step.get("number", "?")} "{step.get("name", "unnamed")}" [{step.get("conclusion")}]'
                    )
            job_id = job.get('id')
            if not isinstance(job_id, int):
                continue
            ann_data, _ = _gh_api_get(f'repos/{owner}/{repo}/check-runs/{job_id}/annotations', use_gh)
            if isinstance(ann_data, list):
                for ann in ann_data:
                    if ann.get('annotation_level') != 'failure':
                        continue
                    loc = f'{ann.get("path", "")}:{ann.get("start_line", "")}'
                    msg = str(ann.get('message', '')).strip().splitlines()[0] if ann.get('message') else ''
                    details.append(f'    annotation {loc}: {msg}')
            if use_gh:
                details.extend(_fetch_job_log_tail(owner, repo, job_id, j_name))
    return details


def check_ci_feedback(
    root: Path,
    cfg: dict[str, Any],
    skip: bool = False,
    wait: bool = True,
    timeout_s: int = 300,
    poll_interval_s: float = 10.0,
) -> tuple[str, list[str]]:
    if skip:
        return 'skip', ['Skipped via --skip-ci.']
    if not read_workflows(root):
        return 'na', ['No CI workflow found.']
    rc, porcelain = git_cmd(root, 'status', '--porcelain')
    if rc != 0:
        return 'na', ['Git repository unavailable; skipping CI feedback.']
    if porcelain:
        return 'skip', ['Working tree has uncommitted changes; push to verify CI.']
    rc_sha, sha = git_cmd(root, 'rev-parse', 'HEAD')
    if rc_sha != 0 or not sha:
        return 'na', ['Could not determine HEAD commit SHA.']
    rc_br, remote_branches = git_cmd(root, 'branch', '-r', '--contains', sha)
    if rc_br != 0 or not remote_branches:
        return 'skip', [f'HEAD ({sha[:12]}) is not pushed to a remote branch yet.']
    rc_url, remote_url = git_cmd(root, 'remote', 'get-url', 'origin')
    m = GITHUB_REMOTE_RE.search(remote_url.strip()) if rc_url == 0 else None
    if not m:
        return 'na', ['Non-GitHub remote; inspect CI status via your provider CLI.']

    owner, repo = m.group(1), m.group(2)
    use_gh = shutil.which('gh') is not None
    required_workflows = set((cfg.get('ci') or {}).get('required_workflows') or [])
    endpoint = f'repos/{owner}/{repo}/actions/runs?head_sha={sha}&per_page=100'
    deadline = time.monotonic() + max(0, timeout_s)

    while True:
        payload, err = _gh_api_get(endpoint, use_gh)
        if err or not isinstance(payload, dict):
            return 'fail', [err or f'Unexpected GitHub API response for {endpoint}.']
        runs = payload.get('workflow_runs') or []
        if not runs:
            return 'fail', [f'No GitHub Actions runs reported for pushed commit {sha[:12]}.']
        pending = [r for r in runs if r.get('status') != 'completed']
        if not pending:
            hard_failed = [r for r in runs if r.get('conclusion') in HARD_FAIL_CONCLUSIONS]
            if hard_failed:
                return 'fail', _collect_failures(owner, repo, hard_failed, use_gh)

            succeeded = [r for r in runs if r.get('conclusion') in PASS_CONCLUSIONS]
            unverified = [r for r in runs if r.get('conclusion') not in PASS_CONCLUSIONS]
            succeeded_names = {str(r.get('name', '')) for r in succeeded}
            missing_req = sorted(required_workflows - succeeded_names)
            if missing_req:
                unv_desc = ', '.join(f'{r.get("name")} [{r.get("conclusion")}]' for r in unverified)
                return 'fail', [
                    f'Required workflow(s) did not succeed for {sha[:12]}: {", ".join(missing_req)}.',
                    *([] if not unv_desc else [f'Non-passing runs: {unv_desc}']),
                ]
            if not succeeded:
                unv_desc = ', '.join(f'{r.get("name")} [{r.get("conclusion")}]' for r in unverified)
                return 'fail', [f'0 workflow runs succeeded for {sha[:12]} ({unv_desc}); refusing to report PASS.']

            details = [f'{len(succeeded)} workflow run(s) succeeded for {sha[:12]}.']
            if unverified:
                unv_desc = ', '.join(f'{r.get("name")} [{r.get("conclusion")}]' for r in unverified)
                details.append(f'Note: {len(unverified)} non-required run(s) did not execute: {unv_desc}.')
            return 'pass', details

        names = ', '.join(str(r.get('name', 'unnamed')) for r in pending)
        if not wait or time.monotonic() >= deadline:
            return 'fail', [f'CI still in progress for {sha[:12]}: {names}']
        time.sleep(min(poll_interval_s, max(0.0, deadline - time.monotonic())))
