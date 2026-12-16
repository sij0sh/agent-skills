"""Shared guardrail primitives, workflow/runner parsers, and CLI entrypoint (stdlib only)."""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

RECURSION_ENV = 'FOUNDATION_GUARDRAILS_RUNNING'
PLACEHOLDER_RE = re.compile(r'^\s*(:|true|echo\b)|<your-|placeholder|\btodo\b', re.IGNORECASE)
YAML_FALSE_IF_RE = re.compile(r'^\s*if\s*:\s*(?:\$\{\{\s*)?false(?:\s*\}\})?\s*$', re.IGNORECASE)
CONFIG: dict[str, Any] = {}
LANG_CATALOG: tuple[dict[str, Any], ...] = (
    {'name': 'python', 'extensions': ['.py'], 'comment_prefixes': ['#'],
     'test_patterns': [r'(^|/)(tests?|__tests__)/|(^|/)test_[^/]+\.py$|_test\.py$']},
    {'name': 'typescript', 'extensions': ['.ts', '.tsx'], 'comment_prefixes': ['//'],
     'test_patterns': [r'(\.(test|spec|fixture)\.[jt]sx?$)|(^|/)(tests?|__tests__)/']},
    {'name': 'javascript', 'extensions': ['.js', '.jsx', '.mjs', '.cjs'], 'comment_prefixes': ['//'],
     'test_patterns': [r'(\.(test|spec|fixture)\.[cm]?[jt]sx?$)|(^|/)(tests?|__tests__)/']},
    {'name': 'go', 'extensions': ['.go'], 'comment_prefixes': ['//'], 'test_patterns': [r'_test\.go$']},
    {'name': 'rust', 'extensions': ['.rs'], 'comment_prefixes': ['//'], 'test_patterns': [r'(^|/)tests/|_test\.rs$']},
)
DEFAULT_IGNORED_DIRS = {
    '.git', 'node_modules', '.venv', 'venv', 'dist', 'build',
    'coverage', '__pycache__', '.agents', 'target', 'vendor',
}


def effective_loc(text: str, comment_prefixes: tuple[str, ...]) -> int:
    """Count non-blank lines that do not start with a comment prefix."""
    return sum(1 for ln in text.splitlines() if (s := ln.strip()) and not s.startswith(comment_prefixes))


def build_ext_map(cfg: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """Map extension -> {comments, test_res}; falls back to LANG_CATALOG when no languages configured."""
    ext_map: dict[str, dict[str, Any]] = {}
    for lang in cfg.get('languages') or LANG_CATALOG:
        prefixes = tuple(lang.get('comment_prefixes') or ('//',))
        patterns = [re.compile(p) for p in lang.get('test_patterns', [])]
        for ext in lang.get('extensions', []):
            ext_map[ext.lower()] = {'comments': prefixes, 'test_res': patterns}
    return ext_map


def strip_hash_comment(line: str) -> str:
    """Strip unquoted `#` comments from YAML, shell, TOML, or .gitignore lines."""
    in_single = False
    in_double = False
    escaped = False
    for i, ch in enumerate(line):
        if escaped:
            escaped = False
            continue
        if ch == '\\' and in_double:
            escaped = True
            continue
        if ch == "'" and not in_double:
            in_single = not in_single
        elif ch == '"' and not in_single:
            in_double = not in_double
        elif ch == '#' and not in_single and not in_double:
            if i == 0 or line[i - 1].isspace():
                return line[:i].rstrip()
    return line.rstrip()


def git_cmd(root: Path, *args: str) -> tuple[int, str]:
    try:
        proc = subprocess.run(['git', *args], cwd=root, capture_output=True, text=True, timeout=10)
        return proc.returncode, proc.stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return 1, ''


def read_workflows(root: Path) -> dict[str, str]:
    found: dict[str, str] = {}
    wf_dir = root / '.github' / 'workflows'
    if wf_dir.is_dir():
        for p in sorted(wf_dir.iterdir()):
            if p.suffix in ('.yml', '.yaml') and p.is_file():
                found[p.relative_to(root).as_posix()] = p.read_text(encoding='utf-8', errors='replace')
    gitlab = root / '.gitlab-ci.yml'
    if gitlab.is_file():
        found['.gitlab-ci.yml'] = gitlab.read_text(encoding='utf-8', errors='replace')
    return found


def active_ci_commands(root: Path) -> list[str]:
    return [c for text in read_workflows(root).values() for c in extract_active_workflow_commands(text)]


def extract_active_workflow_commands(yaml_text: str) -> list[str]:
    """Extract uncommented `run:` commands and `uses:` actions from active steps."""
    lines = yaml_text.splitlines()
    commands: list[str] = []
    step_indent: int | None = None
    step_disabled = False
    step_cmds: list[str] = []
    i = 0

    def flush_step() -> None:
        nonlocal step_cmds
        if not step_disabled:
            commands.extend(step_cmds)
        step_cmds = []

    while i < len(lines):
        cleaned = strip_hash_comment(lines[i])
        stripped = cleaned.strip()
        if not stripped:
            i += 1
            continue
        indent = len(cleaned) - len(cleaned.lstrip(' '))
        if stripped.startswith('- '):
            if step_indent is None or indent <= step_indent:
                flush_step()
                step_indent = indent
                step_disabled = False
            body = stripped[2:].strip()
            key_indent = indent + 2
        else:
            if step_indent is not None and indent <= step_indent:
                flush_step()
                step_indent = None
                step_disabled = False
            body = stripped
            key_indent = indent

        if YAML_FALSE_IF_RE.match(body):
            step_disabled = True
            i += 1
            continue

        m_uses = re.match(r'^uses\s*:\s*(.+)$', body)
        if m_uses:
            uses_val = m_uses.group(1).strip().strip("'\"")
            step_cmds.append(f'uses:{uses_val}')
            i += 1
            continue

        m_run = re.match(r'^run\s*:\s*(.*)$', body)
        if m_run:
            val = m_run.group(1).strip()
            if val in ('|', '|-', '|+', '>', '>-', '>+'):
                block_lines: list[str] = []
                i += 1
                while i < len(lines):
                    nxt = lines[i]
                    if not nxt.strip():
                        i += 1
                        continue
                    nxt_indent = len(nxt) - len(nxt.lstrip(' '))
                    if nxt_indent <= key_indent:
                        break
                    cmd_line = strip_hash_comment(nxt).strip()
                    if cmd_line:
                        block_lines.append(cmd_line)
                    i += 1
                if block_lines:
                    step_cmds.append('\n'.join(block_lines))
                continue
            cleaned_val = val.strip('\'"')
            if cleaned_val:
                step_cmds.append(cleaned_val)
        i += 1

    flush_step()
    return [c for c in commands if c and not PLACEHOLDER_RE.search(c)]


def parse_mise_toml(root: Path) -> dict[str, Any]:
    """Parse mise.toml using tomllib on Python 3.11+ with a comment-stripped fallback."""
    path = next((root / n for n in ('mise.toml', '.mise.toml') if (root / n).is_file()), None)
    info: dict[str, Any] = {'path': path, 'tools': {}, 'lockfile': False, 'tasks': {}}
    if path is None:
        return info
    raw_text = path.read_text(encoding='utf-8', errors='replace')
    try:
        import tomllib

        data = tomllib.loads(raw_text)
        tools = data.get('tools') or {}
        if isinstance(tools, dict):
            info['tools'] = {str(k): str(v) for k, v in tools.items()}
        settings = data.get('settings') or {}
        if isinstance(settings, dict):
            info['lockfile'] = bool(settings.get('lockfile', False))
        tasks = data.get('tasks') or {}
        if isinstance(tasks, dict):
            for name, entry in tasks.items():
                if isinstance(entry, str):
                    info['tasks'][str(name)] = {'run': entry, 'depends': []}
                elif isinstance(entry, list):
                    info['tasks'][str(name)] = {'run': ' && '.join(str(x) for x in entry), 'depends': []}
                elif isinstance(entry, dict):
                    run_val = entry.get('run', '')
                    run_str = ' && '.join(str(x) for x in run_val) if isinstance(run_val, list) else str(run_val)
                    deps = [str(d) for d in (entry.get('depends') or [])]
                    info['tasks'][str(name)] = {'run': run_str, 'depends': deps}
        return info
    except (ImportError, ValueError):
        pass

    task_hdr = re.compile(r'^\[tasks\.["\']?([^"\'\]]+)["\']?\]\s*$')
    section, task = '', ''
    for raw in raw_text.splitlines():
        line = strip_hash_comment(raw).strip()
        if not line:
            continue
        if line.startswith('['):
            m = task_hdr.match(line)
            if m:
                section, task = 'task', m.group(1)
                info['tasks'].setdefault(task, {'run': '', 'depends': []})
            else:
                section, task = line.strip('[]').strip(), ''
            continue
        key, sep, val = line.partition('=')
        if not sep:
            continue
        k, v = key.strip().strip('"\''), val.strip()
        if section == 'tools':
            info['tools'][k] = v.strip('"\'')
        elif section == 'settings' and k == 'lockfile':
            info['lockfile'] = v.lower() == 'true'
        elif section == 'task' and task:
            if k == 'run':
                info['tasks'][task]['run'] = v.strip('"\'')
            elif k == 'depends':
                info['tasks'][task]['depends'] = [d.strip().strip('"\'') for d in v.strip('[]').split(',') if d.strip()]
    return info


def parse_runner_commands(root: Path, runner_kind: str) -> str:
    """Return active (comment-stripped) command text for the repo's task runner."""
    chunks: list[str] = []
    if runner_kind == 'mise':
        mise = parse_mise_toml(root)
        for task in mise['tasks'].values():
            if task.get('run'):
                chunks.append(str(task['run']))
    elif runner_kind == 'make' and (root / 'Makefile').is_file():
        for raw in (root / 'Makefile').read_text(encoding='utf-8', errors='replace').splitlines():
            if raw.startswith('\t'):
                cmd = strip_hash_comment(raw).strip().lstrip('@-')
                if cmd:
                    chunks.append(cmd)
    elif runner_kind == 'just' and (root / 'justfile').is_file():
        for raw in (root / 'justfile').read_text(encoding='utf-8', errors='replace').splitlines():
            if raw.startswith((' ', '\t')):
                cmd = strip_hash_comment(raw).strip().lstrip('@-')
                if cmd:
                    chunks.append(cmd)
    if (root / 'package.json').is_file():
        try:
            scripts = json.loads((root / 'package.json').read_text(encoding='utf-8')).get('scripts') or {}
            if isinstance(scripts, dict):
                chunks.extend(str(v) for v in scripts.values())
        except (OSError, ValueError):
            pass
    return '\n'.join(c for c in chunks if c and not PLACEHOLDER_RE.search(c))


def run_repo_check(root: Path, cfg: dict[str, Any], skip: bool) -> tuple[str, list[str]]:
    if skip:
        return 'skip', ['Skipped via --skip-runner.']
    if os.environ.get(RECURSION_ENV) == '1':
        return 'skip', ['Recursion guard active; skipping nested runner check.']
    cmd = list((cfg.get('runner') or {}).get('check_cmd') or [])
    if not cmd:
        return 'na', ['No runner check command configured.']
    if shutil.which(cmd[0]) is None:
        return 'fail', [f'`{cmd[0]}` binary not found on PATH.']
    env = dict(os.environ)
    env[RECURSION_ENV] = '1'
    try:
        proc = subprocess.run(cmd, cwd=root, env=env, capture_output=True, text=True)
    except (OSError, subprocess.SubprocessError) as exc:
        return 'fail', [f'Failed to run `{" ".join(cmd)}`: {exc}']
    if proc.returncode == 0:
        return 'pass', [f'`{" ".join(cmd)}` passed.']
    combined = ((proc.stdout or '') + '\n' + (proc.stderr or '')).strip().splitlines()
    tail = combined[-20:] if combined else [f'`{" ".join(cmd)}` exited with code {proc.returncode}.']
    return 'fail', [f'`{" ".join(cmd)}` failed (exit {proc.returncode}):', *tail]


def run_guardrails(
    root: Path,
    cfg: dict[str, Any] | None = None,
    *,
    skip_runner: bool = False,
    skip_ci: bool = False,
    wait_ci: bool = True,
    ci_timeout: int = 300,
    poll_interval: float = 10.0,
    write_maps: bool = False,
) -> dict[str, Any]:
    active_cfg = CONFIG if cfg is None else cfg
    g = globals()
    plan = (
        ('loc-budget', 'check_loc_budget', {}),
        ('maps-cellular', 'check_maps_cellular', {'write': write_maps}),
        ('ci-parity', 'check_ci_parity', {}),
        ('secrets-hygiene', 'check_secrets_hygiene', {}),
        ('runner-check', 'run_repo_check', {'skip': skip_runner}),
        ('ci-feedback', 'check_ci_feedback',
         {'skip': skip_ci, 'wait': wait_ci, 'timeout_s': ci_timeout, 'poll_interval_s': poll_interval}),
    )
    stages: list[dict[str, Any]] = []
    for stage_id, fn_name, kwargs in plan:
        if fn_name in g:
            status, details = g[fn_name](root, active_cfg, **kwargs)
            stages.append({'id': stage_id, 'status': status, 'details': details})

    failed = [s['id'] for s in stages if s['status'] == 'fail']
    return {
        'schema': 'guardrails.check/2',
        'root': str(root),
        'mode': active_cfg.get('mode', 'brownfield'),
        'ok': not failed,
        'failed': failed,
        'stages': stages,
    }


def print_table(result: dict[str, Any]) -> None:
    print(f'\nGuardrails ({result["root"]}) [{result.get("mode", "brownfield")}]\n{"-" * 64}')
    for s in result['stages']:
        tag = s['status'].upper().ljust(4)
        print(f'[{tag}] {s["id"]}')
        for detail in s['details']:
            print(f'       - {detail}')
    print('-' * 64)
    print('PASS' if result['ok'] else f'FAIL ({len(result["failed"])} failing: {", ".join(result["failed"])})')


def main() -> int:
    parser = argparse.ArgumentParser(description='Repo-local guardrail and CI feedback runner.')
    parser.add_argument('--root', default='.', help='Project root directory')
    parser.add_argument('--json', action='store_true', help='Emit machine-readable JSON')
    parser.add_argument('--skip-runner', action='store_true', help='Skip running the repo check command')
    parser.add_argument('--skip-ci', action='store_true', help='Skip GitHub CI feedback check')
    parser.add_argument('--no-wait', action='store_true', help='Do not wait for in-progress CI runs')
    parser.add_argument('--ci-timeout', type=int, default=300, help='Max seconds to wait for CI (default: 300)')
    if 'check_maps_cellular' in globals():
        parser.add_argument('--write-maps', action='store_true', help='Regenerate repo.map/1 files atomically')
    args = parser.parse_args()
    result = run_guardrails(
        Path(args.root).resolve(),
        skip_runner=args.skip_runner,
        skip_ci=args.skip_ci,
        wait_ci=not args.no_wait,
        ci_timeout=args.ci_timeout,
        write_maps=bool(getattr(args, 'write_maps', False)),
    )
    if args.json:
        print(json.dumps(result, indent=2))
    else:
        print_table(result)
    return 0 if result['ok'] else 1


if __name__ == '__main__':
    sys.exit(main())
