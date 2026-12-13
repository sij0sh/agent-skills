#!/usr/bin/env python3
"""Negative self-test gate for a generated scripts/guardrails.py."""
from __future__ import annotations

import argparse
import importlib.util
import json
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any
from unittest import mock


def _load_module(script_path: Path) -> Any:
    spec = importlib.util.spec_from_file_location('generated_guardrails', script_path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f'Unable to load generated script: {script_path}')
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _run_script(script_path: Path, repo_root: Path) -> tuple[int, dict[str, Any]]:
    proc = subprocess.run(
        [sys.executable, str(script_path), '--root', str(repo_root), '--skip-runner', '--skip-ci', '--json'],
        capture_output=True, text=True, timeout=30,
    )
    payload = json.loads(proc.stdout) if proc.stdout.strip() else {}
    return proc.returncode, payload


def _init_git(repo_root: Path) -> None:
    subprocess.run(['git', 'init', '-q'], cwd=repo_root, check=True, capture_output=True)


def run_self_test(script_path: Path) -> tuple[bool, list[str]]:
    mod = _load_module(script_path)
    cfg: dict[str, Any] = getattr(mod, 'CONFIG', {})
    failures: list[str] = []
    results: list[str] = []

    langs = cfg.get('languages') or [{'extensions': ['.py'], 'comment_prefixes': ['#']}]
    primary_ext = langs[0]['extensions'][0]
    max_loc = int((cfg.get('loc_budget') or {}).get('max_file_loc', 400))
    allow_empty = bool((cfg.get('loc_budget') or {}).get('allow_empty_repo', False))
    ci_cfg = cfg.get('ci') or {}
    req_tokens = list(ci_cfg.get('required_ci_tokens') or ['make check'])
    secret_tokens = list(ci_cfg.get('required_secret_tokens') or ['gitleaks'])

    # 1. Oversized file in the repo's primary detected language must fail loc-budget.
    if hasattr(mod, 'check_loc_budget'):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            _init_git(repo)
            (repo / f'oversized{primary_ext}').write_text('\n'.join(f'x{i} = {i}' for i in range(max_loc + 5)) + '\n', encoding='utf-8')
            rc, data = _run_script(script_path, repo)
            if rc == 0 or 'loc-budget' not in data.get('failed', []):
                failures.append(f'Oversized {primary_ext} file ({max_loc + 5} LoC) did not fail loc-budget.')
            else:
                results.append(f'[PASS] oversized {primary_ext} ({max_loc + 5} LoC) rejected')

        # 2. Zero matching source files must fail (unless allow_empty_repo is True).
        if not allow_empty:
            with tempfile.TemporaryDirectory() as tmp:
                repo = Path(tmp)
                _init_git(repo)
                rc, data = _run_script(script_path, repo)
                if rc == 0 or 'loc-budget' not in data.get('failed', []):
                    failures.append('Empty repo (0 matching source files) did not fail loc-budget.')
                else:
                    results.append('[PASS] zero-file repo rejected (no silent PASS)')

    # 3. Commented-out CI steps, if: false steps, and commented .gitignore .env must fail.
    if hasattr(mod, 'check_ci_parity') or hasattr(mod, 'check_secrets_hygiene'):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            _init_git(repo)
            (repo / f'ok{primary_ext}').write_text('x = 1\n', encoding='utf-8')
            (repo / '.gitignore').write_text('# .env\n', encoding='utf-8')
            wf = repo / '.github' / 'workflows' / 'ci.yml'
            wf.parent.mkdir(parents=True, exist_ok=True)
            wf.write_text(
                'name: ci\non: [push]\njobs:\n  check:\n    runs-on: ubuntu-latest\n    steps:\n'
                f'      # - run: {req_tokens[0]}\n'
                '      - if: false\n'
                f'        run: {secret_tokens[0]}\n',
                encoding='utf-8',
            )
            rc, data = _run_script(script_path, repo)
            failed = set(data.get('failed', []))
            if hasattr(mod, 'check_ci_parity') and 'ci-parity' not in failed:
                failures.append('Commented-out / if: false CI workflow did not fail ci-parity.')
            else:
                results.append('[PASS] commented-out / if: false CI steps rejected')
            if hasattr(mod, 'check_secrets_hygiene') and 'secrets-hygiene' not in failed:
                failures.append('Commented-out .gitignore .env and secret scanner did not fail secrets-hygiene.')
            else:
                results.append('[PASS] commented-out .gitignore .env and secret scanner rejected')

    # 4. Skipped or neutral GitHub Actions conclusions must never pass.
    if hasattr(mod, 'check_ci_feedback'):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            wf = repo / '.github' / 'workflows' / 'ci.yml'
            wf.parent.mkdir(parents=True, exist_ok=True)
            wf.write_text('name: ci\n', encoding='utf-8')
            for concl in ('skipped', 'neutral'):
                git_vals = [(0, ''), (0, 'abc1234567890'), (0, 'origin/main'), (0, 'https://github.com/org/repo.git')]
                payload = {'workflow_runs': [{'name': 'ci', 'status': 'completed', 'conclusion': concl}]}
                with (
                    mock.patch.object(mod, 'git_cmd', side_effect=git_vals),
                    mock.patch.object(mod, '_gh_api_get', return_value=(payload, None)),
                ):
                    status, _ = mod.check_ci_feedback(repo, cfg, skip=False, wait=False)
                if status == 'pass':
                    failures.append(f'GitHub Actions conclusion "{concl}" returned PASS instead of FAIL.')
                else:
                    results.append(f'[PASS] GitHub Actions conclusion "{concl}" rejected ({status})')

    return (not failures), (results + [f'[FAIL] {f}' for f in failures])


def main() -> int:
    parser = argparse.ArgumentParser(description='Run negative self-tests against a generated scripts/guardrails.py.')
    parser.add_argument('--script', required=True, help='Path to generated scripts/guardrails.py')
    args = parser.parse_args()
    ok, lines = run_self_test(Path(args.script).resolve())
    for line in lines:
        print(line)
    return 0 if ok else 1


if __name__ == '__main__':
    sys.exit(main())
