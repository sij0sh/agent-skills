"""Comment-stripped CI, task-runner, and boundary parity checks (stdlib only)."""
from __future__ import annotations

from pathlib import Path
from typing import Any

from core import extract_active_workflow_commands, parse_mise_toml, parse_runner_commands, read_workflows


def check_ci_parity(root: Path, cfg: dict[str, Any]) -> tuple[str, list[str]]:
    errors: list[str] = []
    wfs = read_workflows(root)
    if not wfs:
        return 'fail', ['No CI workflow files found (.github/workflows/*.yml or .gitlab-ci.yml).']

    active_ci_cmds: list[str] = []
    for text in wfs.values():
        active_ci_cmds.extend(extract_active_workflow_commands(text))
    if not active_ci_cmds:
        return 'fail', ['CI workflows exist, but zero active (uncommented, non-placeholder) commands were found.']

    ci_blob = '\n'.join(active_ci_cmds).lower()
    runner_cfg = cfg.get('runner') or {}
    runner_kind = str(runner_cfg.get('kind') or 'none')
    runner_blob = parse_runner_commands(root, runner_kind).lower()
    combined = f'{ci_blob}\n{runner_blob}'

    if runner_kind == 'mise':
        mise = parse_mise_toml(root)
        if mise['path'] is None:
            errors.append('Missing mise.toml (configured runner).')
        else:
            if not mise['tools']:
                errors.append('mise.toml declares no pinned tools under [tools].')
            for tool, ver in mise['tools'].items():
                if 'latest' in ver.lower():
                    errors.append(f'mise.toml pins {tool} to "{ver}" instead of a fixed version.')
            if not mise['lockfile']:
                errors.append('mise.toml missing [settings] lockfile = true.')
            if not (root / 'mise.lock').is_file():
                errors.append('Missing committed mise.lock.')

    ci_cfg = cfg.get('ci') or {}
    for tok in ci_cfg.get('required_ci_tokens') or []:
        if str(tok).lower() not in ci_blob:
            errors.append(f'Active CI steps do not invoke required command/token "{tok}".')

    boundaries = cfg.get('boundaries') or {}
    boundary_tokens = [str(t).lower() for t in (boundaries.get('required_tokens') or [])]
    if boundary_tokens and not any(tok in combined for tok in boundary_tokens):
        errors.append(f'Boundary/architecture check ({", ".join(boundary_tokens)}) is not wired in active runner or CI.')

    linter_tokens = [str(t).lower() for t in (ci_cfg.get('required_linter_tokens') or [])]
    if linter_tokens and not any(tok in combined for tok in linter_tokens):
        errors.append(f'Linter ({", ".join(linter_tokens)}) is not wired in active runner or CI.')

    if errors:
        return 'fail', errors
    return 'pass', [f'Verified {len(active_ci_cmds)} active CI command(s) across {len(wfs)} workflow(s).']
