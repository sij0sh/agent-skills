"""Language-aware LoC budget and brownfield ratchet check (stdlib only, no subprocesses)."""
from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Any

DEFAULT_LANG_SPEC: dict[str, dict[str, Any]] = {
    '.py': {'comments': ('#',), 'test_re': r'(^|/)(tests?|__tests__)/|(^|/)test_[^/]+\.py$|_test\.py$'},
    '.ts': {'comments': ('//',), 'test_re': r'(\.(test|spec|fixture)\.[jt]sx?$)|(^|/)(tests?|__tests__)/'},
    '.tsx': {'comments': ('//',), 'test_re': r'(\.(test|spec|fixture)\.[jt]sx?$)|(^|/)(tests?|__tests__)/'},
    '.js': {'comments': ('//',), 'test_re': r'(\.(test|spec|fixture)\.[jt]sx?$)|(^|/)(tests?|__tests__)/'},
    '.jsx': {'comments': ('//',), 'test_re': r'(\.(test|spec|fixture)\.[jt]sx?$)|(^|/)(tests?|__tests__)/'},
    '.mjs': {'comments': ('//',), 'test_re': r'(\.(test|spec|fixture)\.[cm]?js$)|(^|/)(tests?|__tests__)/'},
    '.cjs': {'comments': ('//',), 'test_re': r'(\.(test|spec|fixture)\.[cm]?js$)|(^|/)(tests?|__tests__)/'},
    '.css': {'comments': ('/*',), 'test_re': r'^$'},
    '.go': {'comments': ('//',), 'test_re': r'_test\.go$'},
    '.rs': {'comments': ('//',), 'test_re': r'(^|/)tests/|_test\.rs$'},
}
DEFAULT_IGNORED_DIRS = {
    '.git', 'node_modules', '.venv', 'venv', 'dist', 'build',
    'coverage', '__pycache__', '.agents', 'target', 'vendor',
}


def count_effective_loc(path: Path, comment_prefixes: tuple[str, ...]) -> int:
    raw = path.read_text(encoding='utf-8', errors='replace')
    count = 0
    for line in raw.splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        if any(stripped.startswith(prefix) for prefix in comment_prefixes):
            continue
        count += 1
    return count


def build_ext_map(cfg: dict[str, Any]) -> dict[str, dict[str, Any]]:
    ext_map: dict[str, dict[str, Any]] = {}
    for lang in cfg.get('languages', []):
        prefixes = tuple(lang.get('comment_prefixes') or ('//',))
        patterns = [re.compile(p) for p in lang.get('test_patterns', [])]
        for ext in lang.get('extensions', []):
            ext_map[ext.lower()] = {'comments': prefixes, 'test_res': patterns}
    if not ext_map:
        for ext, spec in DEFAULT_LANG_SPEC.items():
            ext_map[ext] = {'comments': spec['comments'], 'test_res': [re.compile(spec['test_re'])]}
    return ext_map


def check_loc_budget(root: Path, cfg: dict[str, Any]) -> tuple[str, list[str]]:
    ext_map = build_ext_map(cfg)
    ignored_dirs = set(cfg.get('ignored_dirs') or DEFAULT_IGNORED_DIRS)
    loc_cfg = cfg.get('loc_budget') or {}
    max_file_loc = int(loc_cfg.get('max_file_loc', 400))
    allow_empty = bool(loc_cfg.get('allow_empty_repo', False))
    exclude_paths = set(loc_cfg.get('exclude_paths') or ('scripts/guardrails.py',))
    ratchet: dict[str, int] = {k: int(v) for k, v in (loc_cfg.get('baseline_ratchet') or {}).items()}
    legacy_root = loc_cfg.get('legacy_root')
    max_legacy_loc = loc_cfg.get('max_legacy_loc')

    scanned = 0
    max_seen = 0
    legacy_loc = 0
    errors: list[str] = []
    notes: list[str] = []

    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(d for d in dirnames if d not in ignored_dirs)
        cur = Path(dirpath)
        for name in sorted(filenames):
            p = cur / name
            spec = ext_map.get(p.suffix.lower())
            if spec is None:
                continue
            rel = p.relative_to(root).as_posix()
            if rel in exclude_paths or any(rx.search(rel) for rx in spec['test_res']):
                continue

            loc = count_effective_loc(p, spec['comments'])
            scanned += 1
            if loc > max_seen:
                max_seen = loc

            if legacy_root and (rel == legacy_root or rel.startswith(str(legacy_root).rstrip('/') + '/')):
                legacy_loc += loc
                continue

            if rel in ratchet:
                ceiling = ratchet[rel]
                if loc > ceiling:
                    errors.append(f'Ratchet breached: {rel} grew to {loc} LoC (baseline {ceiling}).')
                elif loc <= max_file_loc:
                    notes.append(f'Ratchet cleared: {rel} is now {loc} LoC; remove it from baseline_ratchet.')
                elif loc < ceiling:
                    notes.append(f'Ratchet shrunk: {rel} dropped {ceiling} -> {loc} LoC; lower baseline.')
            elif loc > max_file_loc:
                errors.append(f'File ceiling exceeded: {rel} has {loc} LoC (max {max_file_loc}).')

    if legacy_root and isinstance(max_legacy_loc, int) and legacy_loc > max_legacy_loc:
        errors.append(f'Legacy LoC ratchet breached: {legacy_loc} exceeds {max_legacy_loc} in {legacy_root}.')

    if scanned == 0:
        exts = ', '.join(sorted(ext_map))
        msg = f'0 non-test source files matched extensions ({exts}).'
        return ('skip', [msg]) if allow_empty else ('fail', [f'{msg} Refusing silent PASS.'])

    summary = f'Scanned {scanned} non-test source file(s); max {max_seen}/{max_file_loc} LoC.'
    if errors:
        return 'fail', [summary, *errors]
    return 'pass', [summary, *notes]
