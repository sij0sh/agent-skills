#!/usr/bin/env python3
"""Read-only repository profiler that emits a foundation.plan/1 JSON plan."""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import Path
from typing import Any

BLOCKS_DIR = Path(__file__).resolve().parent.parent / 'blocks'
if str(BLOCKS_DIR) not in sys.path:
    sys.path.insert(0, str(BLOCKS_DIR))

from core import extract_active_workflow_commands, parse_mise_toml, read_workflows  # noqa: E402
from loc_budget import DEFAULT_IGNORED_DIRS, count_effective_loc  # noqa: E402

LANG_CATALOG: tuple[dict[str, Any], ...] = (
    {
        'name': 'python',
        'extensions': ['.py'],
        'comment_prefixes': ['#'],
        'test_patterns': [r'(^|/)(tests?|__tests__)/|(^|/)test_[^/]+\.py$|_test\.py$'],
    },
    {
        'name': 'typescript',
        'extensions': ['.ts', '.tsx'],
        'comment_prefixes': ['//'],
        'test_patterns': [r'(\.(test|spec|fixture)\.[jt]sx?$)|(^|/)(tests?|__tests__)/'],
    },
    {
        'name': 'javascript',
        'extensions': ['.js', '.jsx', '.mjs', '.cjs'],
        'comment_prefixes': ['//'],
        'test_patterns': [r'(\.(test|spec|fixture)\.[cm]?[jt]sx?$)|(^|/)(tests?|__tests__)/'],
    },
    {
        'name': 'go',
        'extensions': ['.go'],
        'comment_prefixes': ['//'],
        'test_patterns': [r'_test\.go$'],
    },
    {
        'name': 'rust',
        'extensions': ['.rs'],
        'comment_prefixes': ['//'],
        'test_patterns': [r'(^|/)tests/|_test\.rs$'],
    },
)
WF_NAME_RE = re.compile(r'^\s*name\s*:\s*(.+?)\s*$', re.MULTILINE)
SECRET_TOKENS = ['gitleaks', 'trufflehog', 'detect-secrets', 'gitleaks-action']


def _detect_languages(
    root: Path, max_file_loc: int, ignored_dirs: set[str],
) -> tuple[list[dict[str, Any]], dict[str, int], int]:
    ext_to_lang: dict[str, dict[str, Any]] = {}
    for entry in LANG_CATALOG:
        for ext in entry['extensions']:
            ext_to_lang[ext] = entry

    counts: dict[str, int] = {}
    oversized: dict[str, int] = {}
    total_non_test = 0
    compiled = {e['name']: [re.compile(p) for p in e['test_patterns']] for e in LANG_CATALOG}

    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(d for d in dirnames if d not in ignored_dirs)
        cur = Path(dirpath)
        for name in sorted(filenames):
            p = cur / name
            spec = ext_to_lang.get(p.suffix.lower())
            if spec is None:
                continue
            rel = p.relative_to(root).as_posix()
            if rel == 'scripts/guardrails.py':
                continue
            if any(rx.search(rel) for rx in compiled[spec['name']]):
                continue
            counts[spec['name']] = counts.get(spec['name'], 0) + 1
            total_non_test += 1
            loc = count_effective_loc(p, tuple(spec['comment_prefixes']))
            if loc > max_file_loc:
                oversized[rel] = loc

    languages: list[dict[str, Any]] = []
    for entry in LANG_CATALOG:
        cnt = counts.get(entry['name'], 0)
        if cnt > 0:
            languages.append({
                'name': entry['name'],
                'extensions': list(entry['extensions']),
                'comment_prefixes': list(entry['comment_prefixes']),
                'test_patterns': list(entry['test_patterns']),
                'file_count': cnt,
            })
    return languages, oversized, total_non_test


def _detect_runner(root: Path) -> dict[str, Any]:
    mise = parse_mise_toml(root)
    if mise['path'] is not None:
        check_cmd = ['mise', 'run', 'check'] if 'check' in mise['tasks'] else []
        return {
            'kind': 'mise',
            'config_file': mise['path'].name,
            'check_cmd': check_cmd,
            'runtime_pins': [mise['path'].name, 'mise.lock'],
        }
    if (root / 'Makefile').is_file():
        text = (root / 'Makefile').read_text(encoding='utf-8', errors='replace')
        if re.search(r'^check\s*:', text, re.MULTILINE):
            cmd = ['make', 'check']
        elif re.search(r'^test\s*:', text, re.MULTILINE):
            cmd = ['make', 'test']
        else:
            cmd = []
        return {'kind': 'make', 'config_file': 'Makefile', 'check_cmd': cmd, 'runtime_pins': []}
    if (root / 'justfile').is_file():
        text = (root / 'justfile').read_text(encoding='utf-8', errors='replace')
        cmd = ['just', 'check'] if re.search(r'^check\b', text, re.MULTILINE) else []
        return {'kind': 'just', 'config_file': 'justfile', 'check_cmd': cmd, 'runtime_pins': []}
    if (root / 'package.json').is_file():
        try:
            scripts = json.loads((root / 'package.json').read_text(encoding='utf-8')).get('scripts') or {}
        except (OSError, ValueError):
            scripts = {}
        pm = 'pnpm' if (root / 'pnpm-lock.yaml').is_file() else (
            'yarn' if (root / 'yarn.lock').is_file() else (
                'bun' if ((root / 'bun.lock').is_file() or (root / 'bun.lockb').is_file()) else 'npm'
            )
        )
        target = 'check' if 'check' in scripts else ('test' if 'test' in scripts else '')
        cmd = [pm, 'run', target] if target else []
        return {'kind': pm, 'config_file': 'package.json', 'check_cmd': cmd, 'runtime_pins': ['package.json']}
    if (root / 'Cargo.toml').is_file():
        pins = [p for p in ('rust-toolchain.toml', 'Cargo.lock') if (root / p).is_file()]
        return {'kind': 'cargo', 'config_file': 'Cargo.toml', 'check_cmd': ['cargo', 'test'], 'runtime_pins': pins}
    if (root / 'go.mod').is_file():
        return {'kind': 'go', 'config_file': 'go.mod', 'check_cmd': ['go', 'test', './...'], 'runtime_pins': ['go.mod']}
    return {'kind': 'none', 'config_file': None, 'check_cmd': [], 'runtime_pins': []}


def _detect_boundaries(root: Path) -> dict[str, Any]:
    configs: list[str] = []
    tokens: list[str] = []
    checks = (
        ('.dependency-cruiser.cjs', ['depcruise', 'dependency-cruiser']),
        ('.dependency-cruiser.js', ['depcruise', 'dependency-cruiser']),
        ('.dependency-cruiser.json', ['depcruise', 'dependency-cruiser']),
        ('tach.toml', ['tach']),
        ('.importlinter', ['import-linter', 'lint-imports']),
        ('tests/test_imports.py', ['test_imports', 'unittest', 'pytest']),
        ('architecture_test.go', ['go test']),
        ('deny.toml', ['cargo deny', 'cargo-deny']),
    )
    for rel, toks in checks:
        if (root / rel).is_file():
            configs.append(rel)
            for t in toks:
                if t not in tokens:
                    tokens.append(t)
    for gl in ('.golangci.yml', '.golangci.yaml'):
        if (root / gl).is_file():
            text = (root / gl).read_text(encoding='utf-8', errors='replace')
            if 'depguard' in text:
                configs.append(gl)
                if 'golangci-lint' not in tokens:
                    tokens.append('golangci-lint')
    return {'mode': 'existing' if configs else 'none', 'configs': configs, 'required_tokens': tokens}


def _detect_linters(root: Path) -> list[str]:
    linters: list[str] = []
    if (root / 'ruff.toml').is_file() or (
        (root / 'pyproject.toml').is_file()
        and '[tool.ruff' in (root / 'pyproject.toml').read_text(encoding='utf-8', errors='replace')
    ):
        linters.append('ruff')
    if (root / 'biome.json').is_file() or (root / 'biome.jsonc').is_file():
        linters.append('biome')
    if any((root / p).is_file() for p in ('.eslintrc', '.eslintrc.json', '.eslintrc.js', 'eslint.config.js', 'eslint.config.mjs')):
        linters.append('eslint')
    if (root / '.golangci.yml').is_file() or (root / '.golangci.yaml').is_file():
        linters.append('golangci-lint')
    if (root / 'Cargo.toml').is_file():
        linters.append('clippy')
    return linters


def _detect_maps(root: Path, force_maps: bool) -> dict[str, Any]:
    if (root / 'domains').is_dir() and any((p / 'cells').is_dir() for p in (root / 'domains').iterdir() if p.is_dir()):
        return {'enabled': True, 'layout': 'domains'}
    if (root / 'cells').is_dir():
        return {'enabled': True, 'layout': 'cells'}
    if (root / 'src' / 'features').is_dir():
        return {'enabled': True, 'layout': 'features'}
    return {'enabled': force_maps, 'layout': 'features' if force_maps else 'none'}


def profile(root: Path, mode: str = 'auto', max_file_loc: int = 400, force_maps: bool = False) -> dict[str, Any]:
    ignored_dirs = sorted(DEFAULT_IGNORED_DIRS)
    languages, oversized, total_non_test = _detect_languages(root, max_file_loc, set(ignored_dirs))
    resolved_mode = mode if mode in ('greenfield', 'brownfield') else ('greenfield' if total_non_test <= 3 else 'brownfield')
    runner = _detect_runner(root)
    wfs = read_workflows(root)

    wf_names: list[str] = []
    active_ci_cmds: list[str] = []
    for text in wfs.values():
        m = WF_NAME_RE.search(text)
        if m:
            wf_names.append(m.group(1).strip().strip('\'"'))
        active_ci_cmds.extend(extract_active_workflow_commands(text))
    ci_blob = '\n'.join(active_ci_cmds).lower()

    required_ci_tokens: list[str] = []
    if runner['check_cmd']:
        cmd_str = ' '.join(runner['check_cmd'])
        if cmd_str.lower() in ci_blob or resolved_mode == 'greenfield':
            required_ci_tokens.append(cmd_str)

    maps = _detect_maps(root, force_maps=force_maps)
    blocks = ['core', 'loc_budget', 'ci_parity', 'secrets_hygiene', 'ci_feedback']
    if maps['enabled']:
        blocks.append('maps_cellular')

    return {
        'schema': 'foundation.plan/1',
        'root': str(root),
        'mode': resolved_mode,
        'languages': languages,
        'ignored_dirs': ignored_dirs,
        'runner': runner,
        'ci': {
            'provider': 'github' if any(k.startswith('.github/') for k in wfs) else ('gitlab' if '.gitlab-ci.yml' in wfs else 'none'),
            'workflows': sorted(wfs),
            'required_workflows': wf_names,
            'required_ci_tokens': required_ci_tokens,
            'required_linter_tokens': _detect_linters(root),
            'required_secret_tokens': list(SECRET_TOKENS),
        },
        'boundaries': _detect_boundaries(root),
        'loc_budget': {
            'max_file_loc': max_file_loc,
            'allow_empty_repo': resolved_mode == 'greenfield' and total_non_test == 0,
            'exclude_paths': ['scripts/guardrails.py'],
            'baseline_ratchet': oversized if resolved_mode == 'brownfield' else {},
            'legacy_root': None,
            'max_legacy_loc': None,
        },
        'maps': maps,
        'blocks': blocks,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description='Read-only repository profiler for foundation guardrails.')
    parser.add_argument('--root', default='.', help='Target repository root')
    parser.add_argument('--mode', choices=('auto', 'greenfield', 'brownfield'), default='auto')
    parser.add_argument('--max-loc', type=int, default=400, help='Default per-file effective LoC ceiling')
    parser.add_argument('--maps', action='store_true', help='Opt into derived cellular maps')
    parser.add_argument('--json', action='store_true', help='Emit JSON (default output format)')
    args = parser.parse_args()
    plan = profile(Path(args.root).resolve(), mode=args.mode, max_file_loc=args.max_loc, force_maps=args.maps)
    print(json.dumps(plan, indent=2))
    return 0


if __name__ == '__main__':
    sys.exit(main())
