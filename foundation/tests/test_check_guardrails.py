"""Unit and CLI tests for scripts/check_guardrails.py."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / 'scripts'
TESTS = ROOT / 'tests'
for p in (SCRIPTS, TESTS):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import check_guardrails  # noqa: E402
import test_check_convictions  # noqa: E402


def stage_map(result: dict) -> dict[str, dict]:
    return {s['id']: s for s in result['stages']}


class TestCheckGuardrails(unittest.TestCase):
    def test_parse_github_remote(self) -> None:
        self.assertEqual(check_guardrails.parse_github_remote('git@github.com:org/repo.git'), ('org', 'repo'))
        self.assertEqual(check_guardrails.parse_github_remote('https://github.com/org/repo.git'), ('org', 'repo'))
        self.assertEqual(check_guardrails.parse_github_remote('https://github.com/org/repo'), ('org', 'repo'))
        self.assertIsNone(check_guardrails.parse_github_remote('git@gitlab.com:org/repo.git'))

    def test_dirty_or_unpushed_repo_skips_ci_and_passes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            test_check_convictions.make_python_repo(root)
            res = check_guardrails.run(root, skip_mise=True)
            self.assertTrue(res['ok'], res)
            smap = stage_map(res)
            self.assertEqual(smap['convictions']['status'], 'pass')
            self.assertEqual(smap['mise-check']['status'], 'skip')
            self.assertEqual(smap['ci-feedback']['status'], 'skip')

    def test_failing_convictions_fails_overall(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            res = check_guardrails.run(root, skip_mise=True, skip_ci=True)
            self.assertFalse(res['ok'])
            self.assertIn('convictions', res['failed'])

    def test_recursion_guard_skips_nested_mise(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            test_check_convictions.make_python_repo(root)
            with mock.patch.dict(os.environ, {check_guardrails.RECURSION_ENV: '1'}):
                status, details = check_guardrails.run_mise_check(root, skip=False)
            self.assertEqual(status, 'skip')
            self.assertTrue(any('Recursion guard' in d for d in details))

    def test_ci_feedback_green_runs(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            test_check_convictions.make_python_repo(root)
            git_side_effects = [
                (0, ''),
                (0, 'abcdef1234567890'),
                (0, '  origin/main'),
                (0, 'https://github.com/org/repo.git'),
            ]
            payload = {'workflow_runs': [{'id': 1, 'name': 'ci', 'status': 'completed', 'conclusion': 'success'}]}
            with (
                mock.patch.object(check_guardrails, 'git_cmd', side_effect=git_side_effects),
                mock.patch.object(check_guardrails, 'github_api_get', return_value=(payload, None)),
            ):
                status, details = check_guardrails.check_ci_feedback(root, skip=False)
            self.assertEqual(status, 'pass', details)

    def test_ci_feedback_red_surfaces_annotations_and_logs(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            test_check_convictions.make_python_repo(root)
            git_side_effects = [
                (0, ''),
                (0, 'abcdef1234567890'),
                (0, '  origin/main'),
                (0, 'git@github.com:org/repo.git'),
            ]
            api_responses = [
                ({'workflow_runs': [{'id': 42, 'name': 'ci', 'status': 'completed', 'conclusion': 'failure', 'html_url': 'https://example/42'}]}, None),
                ({'jobs': [
                    {'id': 7, 'name': 'ok', 'conclusion': 'success'},
                    {'id': 8, 'name': 'lint', 'conclusion': 'failure', 'html_url': 'https://example/job/8',
                     'steps': [{'number': 1, 'name': 'setup', 'conclusion': 'success'}, {'number': 3, 'name': 'ruff', 'conclusion': 'failure'}]},
                ]}, None),
                ([{'path': 'app.py', 'start_line': 10, 'annotation_level': 'failure', 'message': 'F401 unused import'},
                  {'path': '.github', 'start_line': 1, 'annotation_level': 'warning', 'message': 'Node 20 deprecated'}], None),
            ]
            with (
                mock.patch.object(check_guardrails, 'git_cmd', side_effect=git_side_effects),
                mock.patch.object(check_guardrails.shutil, 'which', return_value='/usr/bin/gh'),
                mock.patch.object(check_guardrails, 'github_api_get', side_effect=api_responses),
                mock.patch.object(check_guardrails, 'fetch_failed_job_log', return_value=['  log for job "lint":', 'boom']) as log_mock,
            ):
                status, details = check_guardrails.check_ci_feedback(root, skip=False)
            self.assertEqual(status, 'fail')
            joined = '\n'.join(details)
            self.assertIn('Workflow "ci" finished with failure', joined)
            self.assertIn('job "lint" [failure]', joined)
            self.assertIn('step 3 "ruff" [failure]', joined)
            self.assertNotIn('job "ok"', joined)
            self.assertIn('F401 unused import', joined)
            self.assertNotIn('Node 20 deprecated', joined)
            self.assertIn('boom', joined)
            log_mock.assert_called_once_with('org', 'repo', 8, 'lint')

    def test_fetch_failed_job_log_strips_ansi_and_timestamps(self) -> None:
        raw = (
            '\ufeff2026-12-10T10:00:00.1234567Z ##[group]Run ruff\n'
            '2026-12-10T10:00:01.0000000Z \x1b[31mapp.py:10: F401\x1b[0m\n'
            '2026-12-10T10:00:02.0000000Z ##[error]Process completed with exit code 1.\n'
            '2026-12-10T10:00:03.0000000Z Cleaning up orphan processes\n'
        )
        proc = subprocess.CompletedProcess(args=[], returncode=0, stdout=raw, stderr='')
        with mock.patch.object(check_guardrails.subprocess, 'run', return_value=proc) as run_mock:
            out = check_guardrails.fetch_failed_job_log('org', 'repo', 8, 'lint')
        self.assertIn('--allow-escape-sequences', run_mock.call_args.args[0])
        joined = '\n'.join(out)
        self.assertIn('    ##[error]Process completed with exit code 1.', joined)
        self.assertIn('    app.py:10: F401', joined)
        self.assertNotIn('\x1b', joined)
        self.assertNotIn('2026-12-10T', joined)

    def test_github_api_get_surfaces_gh_error_without_fallback(self) -> None:
        proc = subprocess.CompletedProcess(args=[], returncode=1, stdout='', stderr='HTTP 403: Resource not accessible\n')
        with (
            mock.patch.object(check_guardrails.subprocess, 'run', return_value=proc),
            mock.patch.object(check_guardrails.urllib.request, 'urlopen') as url_mock,
        ):
            data, err = check_guardrails.github_api_get('repos/o/r/actions/runs', use_gh=True)
        self.assertIsNone(data)
        self.assertIn('HTTP 403', err)
        url_mock.assert_not_called()

    def test_ci_feedback_pending_no_wait_and_poll_transition(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            test_check_convictions.make_python_repo(root)
            git_vals = [(0, ''), (0, 'abcdef1234567890'), (0, '  origin/main'), (0, 'https://github.com/org/repo')]
            pending = {'workflow_runs': [{'id': 1, 'name': 'ci', 'status': 'in_progress', 'conclusion': None}]}
            done = {'workflow_runs': [{'id': 1, 'name': 'ci', 'status': 'completed', 'conclusion': 'success'}]}
            with (
                mock.patch.object(check_guardrails, 'git_cmd', side_effect=git_vals),
                mock.patch.object(check_guardrails, 'github_api_get', return_value=(pending, None)),
            ):
                status, _ = check_guardrails.check_ci_feedback(root, skip=False, wait=False)
            self.assertEqual(status, 'fail')

            with (
                mock.patch.object(check_guardrails, 'git_cmd', side_effect=git_vals),
                mock.patch.object(check_guardrails, 'github_api_get', side_effect=[(pending, None), (done, None)]),
                mock.patch.object(check_guardrails.time, 'sleep', return_value=None),
            ):
                status, _ = check_guardrails.check_ci_feedback(root, skip=False, wait=True, timeout_s=30, poll_interval_s=0.01)
            self.assertEqual(status, 'pass')

    def test_ci_feedback_auth_error_mentions_gh_auth_login(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            test_check_convictions.make_python_repo(root)
            git_vals = [(0, ''), (0, 'abcdef1234567890'), (0, '  origin/main'), (0, 'https://github.com/org/priv')]
            err = 'GitHub API returned HTTP 404 for repos/org/priv/actions/runs?head_sha=abcdef1234567890; run `gh auth login` to inspect private repository CI.'
            with (
                mock.patch.object(check_guardrails, 'git_cmd', side_effect=git_vals),
                mock.patch.object(check_guardrails, 'github_api_get', return_value=(None, err)),
            ):
                status, details = check_guardrails.check_ci_feedback(root, skip=False)
            self.assertEqual(status, 'fail')
            self.assertTrue(any('gh auth login' in d for d in details))

    def test_cli_json_output_and_exit_code(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            test_check_convictions.make_python_repo(root)
            proc = subprocess.run(
                [sys.executable, str(SCRIPTS / 'check_guardrails.py'), '--root', str(root), '--skip-mise', '--skip-ci', '--json'],
                capture_output=True, text=True, check=False,
            )
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            payload = json.loads(proc.stdout)
            self.assertEqual(payload['schema'], 'guardrails.check/1')
            self.assertTrue(payload['ok'])


if __name__ == '__main__':
    unittest.main()
