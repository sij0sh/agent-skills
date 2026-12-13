"""Optional cellular topology checker and repo.map/1 compiler (stdlib only, no subprocesses)."""
from __future__ import annotations

import ast
import json
import math
import os
import re
from pathlib import Path
from typing import Any

CELL_DEFAULTS: dict[str, Any] = {
    'src_root': 'src',
    'cells_dir': 'features',
    'layers': ['shell', 'kernel', 'contracts', 'flows'],
    'enforce_cell_budgets': False,
    'check_filenames': True,
    'max_file_loc': 400,
    'warn_children': 12,
    'max_children': 15,
    'warn_cell_loc': 5000,
    'max_cell_loc': 10000,
    'warn_cell_tokens': 35000,
    'max_cell_tokens': 65000,
}
BARREL_NAMES = ('index.ts', 'index.tsx', 'index.js', '__init__.py')
ALLOWED_ROLES = ('.seam.test', '.internal', '.contract', '.test', '.spec', '.fixture')
KEBAB_RE = re.compile(r'^[a-z0-9]+(?:-[a-z0-9]+)*$')
SNAKE_RE = re.compile(r'^[a-z0-9]+(?:_[a-z0-9]+)*$')
JS_DECL_RE = re.compile(
    r'^\s*export\s+(?:declare\s+)?(?:async\s+)?(?:const|let|function|class|type|interface|enum)\s+([A-Za-z0-9_$]+)',
    re.MULTILINE,
)
JS_BLOCK_RE = re.compile(r'export\s+(?:type\s+)?\{([^}]+)\}')
JS_STAR_RE = re.compile(r'export\s+\*\s+from\s+["\']([^"\']+)["\']')
JS_CONTRACT_RE = re.compile(r'from\s+["\']([^"\']*contracts[^"\']*)["\']')
PY_CONTRACT_RE = re.compile(r'^\s*(?:from|import)\s+([A-Za-z0-9_.]*contracts[A-Za-z0-9_.]*)', re.MULTILINE)


def _check_filename(rel: str) -> str | None:
    path = Path(rel)
    name, ext = path.name, path.suffix
    if ext == '.py' and name in ('__init__.py', 'conftest.py'):
        return None
    stem = name[: -len(ext)]
    for role in ALLOWED_ROLES:
        if stem.endswith(role):
            stem = stem[: -len(role)]
            break
    if ext == '.py':
        return None if SNAKE_RE.match(stem) else f'Filename grammar violation: {rel} (expected snake_case[.role].py)'
    return None if KEBAB_RE.match(stem) else f'Filename grammar violation: {rel} (expected kebab-case[.role]{ext})'


def _parse_py_barrel(raw: str) -> list[str]:
    try:
        tree = ast.parse(raw)
    except SyntaxError:
        return []
    for node in tree.body:
        target = value = None
        if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
            target, value = node.targets[0].id, node.value
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            target, value = node.target.id, node.value
        if target == '__all__' and isinstance(value, (ast.List, ast.Tuple)):
            return sorted({e.value for e in value.elts if isinstance(e, ast.Constant) and isinstance(e.value, str)})
    return sorted({
        node.name
        for node in tree.body
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and not node.name.startswith('_')
    })


def _parse_js_barrel(raw: str) -> list[str]:
    symbols: set[str] = set(JS_DECL_RE.findall(raw))
    for block in JS_BLOCK_RE.findall(raw):
        for part in block.split(','):
            cleaned = re.sub(r'^\s*type\s+', '', part).strip()
            if cleaned:
                alias = re.split(r'\s+as\s+', cleaned, flags=re.IGNORECASE)[-1].strip()
                if alias:
                    symbols.add(alias)
    for star in JS_STAR_RE.findall(raw):
        symbols.add(f'* from {star}')
    return sorted(symbols)


def _parse_barrel(root: Path, cell_dir: Path) -> tuple[str | None, list[str]]:
    barrel = next((cell_dir / name for name in BARREL_NAMES if (cell_dir / name).is_file()), None)
    if barrel is None:
        return None, []
    raw = barrel.read_text(encoding='utf-8', errors='replace')
    exports = _parse_py_barrel(raw) if barrel.suffix == '.py' else _parse_js_barrel(raw)
    return barrel.relative_to(root).as_posix(), exports


def _sync_map_json(
    root: Path, target: Path, payload: dict[str, Any], write: bool, written: list[str], errors: list[str],
) -> None:
    rel = target.relative_to(root).as_posix()
    serialized = json.dumps(payload, indent=2) + '\n'
    if write:
        target.parent.mkdir(parents=True, exist_ok=True)
        tmp = target.with_suffix(target.suffix + '.tmp')
        tmp.write_text(serialized, encoding='utf-8')
        os.replace(tmp, target)
        written.append(rel)
        return
    existing = target.read_text(encoding='utf-8') if target.is_file() else ''
    if existing != serialized:
        errors.append(f'{rel} is stale. Run `python3 scripts/guardrails.py --root . --write-maps` and commit.')


def _discover_cells(root: Path, mcfg: dict[str, Any]) -> tuple[str, list[tuple[str, Path, list[tuple[str, Path]]]]]:
    domains_dir = root / 'domains'
    if domains_dir.is_dir():
        domains = [
            (d.name, d, [(c.name, c) for c in sorted(p for p in (d / 'cells').iterdir() if p.is_dir())])
            for d in sorted(p for p in domains_dir.iterdir() if p.is_dir() and (p / 'cells').is_dir())
        ]
        if domains:
            return 'domains', domains
    cells_root = root / 'cells'
    if cells_root.is_dir():
        return 'cells', [('', cells_root, [(c.name, c) for c in sorted(p for p in cells_root.iterdir() if p.is_dir())])]
    features_root = root / str(mcfg['src_root']) / str(mcfg['cells_dir'])
    if features_root.is_dir():
        return 'features', [
            ('', features_root, [(c.name, c) for c in sorted(p for p in features_root.iterdir() if p.is_dir())]),
        ]
    return 'none', []


def _measure_cell(
    root: Path, cell_id: str, folder: Path, ext_map: dict[str, dict[str, Any]],
    ignored_dirs: set[str], check_names: bool,
) -> dict[str, Any]:
    files = loc = test_loc = tokens = 0
    contract_refs: set[str] = set()
    bad_names: list[str] = []
    for dirpath, dirnames, filenames in os.walk(folder):
        dirnames[:] = sorted(d for d in dirnames if d not in ignored_dirs)
        cur = Path(dirpath)
        if check_names:
            for d in dirnames:
                if d != '__tests__' and not (KEBAB_RE.match(d) or SNAKE_RE.match(d)):
                    bad_names.append(f'Directory grammar violation: {(cur / d).relative_to(root).as_posix()}')
        for name in sorted(filenames):
            p = cur / name
            spec = ext_map.get(p.suffix.lower())
            if spec is None:
                continue
            files += 1
            rel = p.relative_to(root).as_posix()
            if check_names:
                err = _check_filename(rel)
                if err:
                    bad_names.append(err)
            raw = p.read_text(encoding='utf-8', errors='replace')
            floc = sum(1 for ln in raw.splitlines() if (s := ln.strip()) and not any(s.startswith(c) for c in spec['comments']))
            tokens += math.ceil(len(raw.encode('utf-8')) / 4)
            if any(rx.search(rel) for rx in spec['test_res']):
                test_loc += floc
                continue
            loc += floc
            pat = PY_CONTRACT_RE if p.suffix == '.py' else JS_CONTRACT_RE
            contract_refs.update(pat.findall(raw))
    return {
        'id': cell_id, 'path': folder.relative_to(root).as_posix(), 'files': files, 'loc': loc,
        'test_loc': test_loc, 'tokens': tokens, 'contract_refs': sorted(contract_refs), 'bad_names': bad_names,
    }


def check_maps_cellular(root: Path, cfg: dict[str, Any], write: bool = False) -> tuple[str, list[str]]:
    mcfg = dict(CELL_DEFAULTS)
    mcfg.update(cfg.get('maps') or {})
    if not mcfg.get('enabled', False):
        return 'na', ['Derived cellular maps disabled.']

    ext_map: dict[str, dict[str, Any]] = {}
    for lang in cfg.get('languages', []):
        prefixes = tuple(lang.get('comment_prefixes') or ('//',))
        patterns = [re.compile(p) for p in lang.get('test_patterns', [])]
        for ext in lang.get('extensions', []):
            ext_map[ext.lower()] = {'comments': prefixes, 'test_res': patterns}
    if not ext_map:
        ext_map = {
            '.py': {'comments': ('#',), 'test_res': [re.compile(r'(^|/)tests?/|test_[^/]+\.py$|_test\.py$')]},
            '.ts': {'comments': ('//',), 'test_res': [re.compile(r'\.(test|spec|fixture)\.[jt]sx?$')]},
            '.tsx': {'comments': ('//',), 'test_res': [re.compile(r'\.(test|spec|fixture)\.[jt]sx?$')]},
            '.js': {'comments': ('//',), 'test_res': [re.compile(r'\.(test|spec|fixture)\.[jt]sx?$')]},
        }
    ignored_dirs = set(cfg.get('ignored_dirs') or {'.git', 'node_modules', '.venv', 'dist', 'build', '__pycache__', '.agents'})

    mode, groups = _discover_cells(root, mcfg)
    if not groups:
        return 'na', ['No cellular layout directories detected.']

    errors: list[str] = []
    notes: list[str] = []
    written: list[str] = []
    all_cells: list[dict[str, Any]] = []
    root_children: list[dict[str, Any]] = []

    def eval_cell(cid: str, cdir: Path) -> dict[str, Any]:
        u = _measure_cell(root, cid, cdir, ext_map, ignored_dirs, bool(mcfg['check_filenames']))
        entry, exports = _parse_barrel(root, cdir)
        if not entry:
            errors.append(f"Cell '{cid}' is missing a public barrel ({', '.join(BARREL_NAMES)}).")
        errors.extend(u['bad_names'])
        cmap = {
            'schema': 'repo.map/1', 'kind': 'cell', 'id': cid, 'path': u['path'],
            'budgets': {'max_children': 0, 'max_loc': mcfg['max_cell_loc'], 'max_tokens': mcfg['max_cell_tokens']},
            'metrics': {'files': u['files'], 'loc': u['loc'], 'test_loc': u['test_loc'], 'tokens': u['tokens'], 'child_count': 0},
            'surface': {'entry': entry, 'exports': exports, 'contract_refs': u['contract_refs']},
        }
        _sync_map_json(root, cdir / 'cell.map.json', cmap, write, written, errors)
        if u['loc'] > mcfg['max_cell_loc'] or u['tokens'] > mcfg['max_cell_tokens']:
            msg = f"Cell '{cid}' exceeds cap ({u['loc']} LoC / {u['tokens']} tokens)."
            (errors if mcfg['enforce_cell_budgets'] else notes).append(msg)
        u['exports_count'] = len(exports)
        u['map_path'] = f"{u['path']}/cell.map.json"
        return u

    for dom_name, dom_dir, cells in groups:
        if len(cells) > mcfg['max_children']:
            msg = f"{dom_name or 'app-root'} has {len(cells)} children (max {mcfg['max_children']})."
            (errors if mcfg['enforce_cell_budgets'] else notes).append(msg)
        dom_cells = [eval_cell(f'{dom_name}-{cn}' if dom_name else cn, cd) for cn, cd in cells]
        all_cells.extend(dom_cells)
        if mode == 'domains':
            dmap = {
                'schema': 'repo.map/1', 'kind': 'domain', 'id': dom_name, 'path': dom_dir.relative_to(root).as_posix(),
                'budgets': {'max_children': mcfg['max_children'], 'max_loc': mcfg['max_cell_loc'], 'max_tokens': mcfg['max_cell_tokens']},
                'metrics': {
                    'files': sum(c['files'] for c in dom_cells), 'loc': sum(c['loc'] for c in dom_cells),
                    'tokens': sum(c['tokens'] for c in dom_cells), 'child_count': len(dom_cells),
                },
                'children': [
                    {'id': c['id'], 'kind': 'cell', 'path': c['path'], 'map_path': c['map_path'],
                     'loc': c['loc'], 'tokens': c['tokens'], 'exports_count': c['exports_count']}
                    for c in dom_cells
                ],
            }
            _sync_map_json(root, dom_dir / 'domain.map.json', dmap, write, written, errors)
            root_children.append({'id': dom_name, 'kind': 'domain', 'path': dmap['path'], 'map_path': f"{dmap['path']}/domain.map.json"})
        else:
            for c in dom_cells:
                root_children.append({'id': c['id'], 'kind': 'cell', 'path': c['path'], 'map_path': c['map_path']})

    root_map = {
        'schema': 'repo.map/1', 'kind': 'root', 'id': 'app-root', 'path': '.',
        'metrics': {
            'files': sum(c['files'] for c in all_cells), 'loc': sum(c['loc'] for c in all_cells),
            'tokens': sum(c['tokens'] for c in all_cells), 'child_count': len(root_children),
        },
        'children': root_children,
    }
    _sync_map_json(root, root / '.agents' / 'maps' / 'root.map.json', root_map, write, written, errors)

    summary = f'Checked {len(all_cells)} cell(s) ({mode}); wrote {len(written)} map(s).' if written else f'Checked {len(all_cells)} cell(s) ({mode}).'
    return ('fail', [summary, *errors]) if errors else ('pass', [summary, *notes])
