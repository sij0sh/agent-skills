"""Secrets and git-index hygiene check (comment-stripped, stdlib only)."""
from __future__ import annotations

from pathlib import Path
from typing import Any

from core import extract_active_workflow_commands, git_cmd, parse_runner_commands, read_workflows, strip_hash_comment

ENV_TEMPLATE_NAMES = {'.env.example', '.env.sample', '.env.template'}


def check_secrets_hygiene(root: Path, cfg: dict[str, Any]) -> tuple[str, list[str]]:
    errors: list[str] = []
    gi = root / '.gitignore'
    if not gi.is_file():
        errors.append('.gitignore is missing.')
    else:
        gi_active = [
            strip_hash_comment(ln).strip()
            for ln in gi.read_text(encoding='utf-8', errors='replace').splitlines()
        ]
        if not any(ln and not ln.startswith('!') and '.env' in ln for ln in gi_active):
            errors.append('.gitignore has no active (uncommented) rule ignoring .env files.')

    rc, tracked_out = git_cmd(root, 'ls-files')
    if rc != 0:
        errors.append('Git repository unavailable; cannot verify tracked .env or artifact hygiene.')
    else:
        for rel in (ln.strip() for ln in tracked_out.splitlines() if ln.strip()):
            name = Path(rel).name
            if (name == '.env' or name.startswith('.env.')) and name not in ENV_TEMPLATE_NAMES:
                errors.append(f'Tracked secret env file in git index: {rel}')
            if rel.startswith('.agents/artifacts/') or '/.agents/artifacts/' in rel:
                errors.append(f'Tracked ephemeral artifact in git index: {rel}')

    secret_tokens = [str(t).lower() for t in ((cfg.get('ci') or {}).get('required_secret_tokens') or [])]
    if secret_tokens:
        active_ci_cmds: list[str] = []
        for text in read_workflows(root).values():
            active_ci_cmds.extend(extract_active_workflow_commands(text))
        runner_kind = str((cfg.get('runner') or {}).get('kind') or 'none')
        combined = ('\n'.join(active_ci_cmds) + '\n' + parse_runner_commands(root, runner_kind)).lower()
        if not any(tok in combined for tok in secret_tokens):
            errors.append('No active (uncommented) secret scanner found in CI steps or runner tasks.')

    if errors:
        return 'fail', errors
    return 'pass', ['Active .env ignore rule, clean git index, and active secret scanner verified.']
