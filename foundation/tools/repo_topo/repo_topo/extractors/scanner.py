"""Static Python + TS/JS extractor and import target resolver (never executes project code)."""
import ast
import json
import os
import posixpath
import re
from pathlib import Path

from .ir import FileFact, count_loc, count_tokens

SKIP_DIRS = {'.git', 'node_modules', '.venv', 'venv', 'dist', 'build', '__pycache__', '.agents', 'coverage'}
SOURCE_EXTS = {'.ts', '.tsx', '.js', '.jsx', '.mjs', '.cjs', '.py'}
TEST_MARKERS = ('__tests__', 'tests/', 'test/', '.test.', '.spec.', '.fixture.', 'test_')
ES_EXTS = ('.ts', '.tsx', '.d.ts', '.js', '.jsx', '.mts', '.cts', '.mjs', '.cjs')

TS_IMPORT_RE = re.compile(
    r'(?:import|export)\s+(?:type\s+)?(?:[\s\S]*?\s+from\s+)?["\']([^"\']+)["\']'
    r'|require\(\s*["\']([^"\']+)["\']\s*\)'
)
TS_EXPORT_DECL_RE = re.compile(
    r'^\s*export\s+(?:declare\s+)?(?:async\s+)?(?:const|let|function|class|type|interface|enum)\s+([A-Za-z0-9_$]+)',
    re.MULTILINE,
)
TS_EXPORT_BLOCK_RE = re.compile(r'export\s+(?:type\s+)?\{([^}]+)\}')
ENV_RE = re.compile(
    r'(?:(?:process\.env|import\.meta\.env)\.([A-Z][A-Z0-9_]{2,})\b'
    r'|os\.(?:environ(?:\.get)?|getenv)\(\s*["\']([A-Z][A-Z0-9_]{2,})["\'])'
)
URL_HOST_RE = re.compile(r'https?://([A-Za-z0-9.-]+\.[A-Za-z]{2,})')
INV_RE = re.compile(r'@inv\s+(INV-[A-Z0-9-]+)')
EMIT_RE = re.compile(r'\bemit\(\s*["\']([a-z][a-zA-Z0-9_.-]+)["\']')
CONSUME_RE = re.compile(r'\b(?:on|subscribe)\(\s*["\']([a-z][a-zA-Z0-9_.-]+)["\']')
ROUTE_RE = re.compile(r'path:\s*["\'](/[a-zA-Z0-9_/:.-]*)["\']')


def is_test_path(rel_path):
    lowered = rel_path.lower()
    return any(match in lowered for match in TEST_MARKERS)


def walk_source_files(root):
    """Sorted list of repo-relative POSIX paths for supported source files."""
    found = []
    root_path = Path(root)
    for dirpath, dirnames, filenames in os.walk(root_path):
        dirnames[:] = sorted(d for d in dirnames if d not in SKIP_DIRS)
        rel_dir = Path(dirpath).relative_to(root_path)
        for name in sorted(filenames):
            if Path(name).suffix in SOURCE_EXTS:
                found.append((rel_dir / name).as_posix())
    return found


def load_tsconfig_paths(root):
    """Best-effort tsconfig.json `baseUrl` and `paths` mapping."""
    tsconfig = Path(root) / 'tsconfig.json'
    if not tsconfig.is_file():
        return '', {}
    try:
        raw = re.sub(r'//[^\n]*|/\*.*?\*/', '', tsconfig.read_text(encoding='utf-8'), flags=re.DOTALL)
        raw = re.sub(r',(?=\s*[}\]])', '', raw)
        data = json.loads(raw)
        opts = data.get('compilerOptions') or {}
        base_url = str(opts.get('baseUrl') or '').strip('./')
        paths = opts.get('paths') or {}
        return base_url, paths if isinstance(paths, dict) else {}
    except (OSError, ValueError):
        return '', {}


def resolve_ts_import(src_rel, spec, known_files, base_url='', ts_paths=None):
    """Resolve a TS/JS import specifier to a repo-relative file if local, else None."""
    if not spec:
        return None
    candidates = []
    if spec.startswith('.'):
        base = posixpath.dirname(src_rel)
        joined = posixpath.normpath(posixpath.join(base, spec))
        candidates.append(joined)
    elif ts_paths:
        for pat, targets in ts_paths.items():
            prefix = pat.split('*', 1)[0]
            if spec.startswith(prefix) and isinstance(targets, list):
                rest = spec[len(prefix):]
                for target in targets:
                    mapped = target.replace('*', rest)
                    if base_url:
                        mapped = posixpath.join(base_url, mapped)
                    candidates.append(posixpath.normpath(mapped))
    elif base_url:
        candidates.append(posixpath.normpath(posixpath.join(base_url, spec)))

    for cand in candidates:
        if cand in known_files:
            return cand
        for ext in ES_EXTS:
            if f'{cand}{ext}' in known_files:
                return f'{cand}{ext}'
            if f'{cand}/index{ext}' in known_files:
                return f'{cand}/index{ext}'
    return None


def resolve_py_import(src_rel, module_name, level, known_files):
    """Resolve a Python import to a repo-relative file if local, else None."""
    if level > 0:
        parts = posixpath.dirname(src_rel).split('/') if posixpath.dirname(src_rel) else []
        levels_up = level - 1
        base_parts = parts[:max(0, len(parts) - levels_up)]
        if module_name:
            base_parts.extend(module_name.split('.'))
        cand = '/'.join(base_parts)
    elif module_name:
        cand = module_name.replace('.', '/')
    else:
        return None
    for suffix in ('.py', '/__init__.py'):
        if f'{cand}{suffix}' in known_files:
            return f'{cand}{suffix}'
    return None


def extract_file_fact(root, rel_path, text, known_files, base_url='', ts_paths=None):
    """Extract FileFact deterministically from `text`."""
    ext = Path(rel_path).suffix
    imports, exports = [], []
    if ext == '.py':
        try:
            tree = ast.parse(text, filename=rel_path)
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        resolved = resolve_py_import(rel_path, alias.name, 0, known_files)
                        if resolved:
                            imports.append(resolved)
                elif isinstance(node, ast.ImportFrom):
                    mod = node.module or ''
                    resolved = resolve_py_import(rel_path, mod, node.level, known_files)
                    if resolved:
                        imports.append(resolved)
                    for alias in node.names:
                        if alias.name == '*':
                            continue
                        sub = f'{mod}.{alias.name}' if mod else alias.name
                        sub_resolved = resolve_py_import(rel_path, sub, node.level, known_files)
                        if sub_resolved:
                            imports.append(sub_resolved)
            for node in tree.body:
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                    if not node.name.startswith('_'):
                        exports.append(node.name)
                elif isinstance(node, ast.Assign):
                    for tgt in node.targets:
                        if isinstance(tgt, ast.Name) and not tgt.id.startswith('_'):
                            exports.append(tgt.id)
        except SyntaxError:
            pass
    else:
        for match in TS_IMPORT_RE.finditer(text):
            spec = match.group(1) or match.group(2)
            resolved = resolve_ts_import(rel_path, spec, known_files, base_url, ts_paths)
            if resolved:
                imports.append(resolved)
        for match in TS_EXPORT_DECL_RE.finditer(text):
            exports.append(match.group(1))
        for match in TS_EXPORT_BLOCK_RE.finditer(text):
            for part in match.group(1).split(','):
                cleaned = re.sub(r'^\s*type\s+', '', part).strip()
                alias = cleaned.split(' as ')[-1].strip()
                if alias:
                    exports.append(alias)

    env_refs = sorted({match.group(1) or match.group(2) for match in ENV_RE.finditer(text)})
    host_refs = sorted({h.lower() for h in URL_HOST_RE.findall(text)})
    invariants = sorted(set(INV_RE.findall(text)))
    emits = sorted(set(EMIT_RE.findall(text)))
    consumes = sorted(set(CONSUME_RE.findall(text)))
    routes = sorted(set(ROUTE_RE.findall(text)))

    return FileFact(
        path=rel_path,
        loc=count_loc(text),
        tokens=count_tokens(text),
        is_test=is_test_path(rel_path),
        imports=sorted(set(imports)),
        exports=sorted(set(exports)),
        routes=routes,
        emits=emits,
        consumes=consumes,
        env_refs=env_refs,
        host_refs=host_refs,
        invariants=invariants,
    )


def scan_repository(root, cache=None):
    """Scan all source files in `root`, using optional SQLite cache."""
    files = walk_source_files(root)
    known = set(files)
    base_url, ts_paths = load_tsconfig_paths(root)
    facts = {}
    for rel in files:
        full = Path(root) / rel
        try:
            stat = full.stat()
            raw_bytes = full.read_bytes()
        except OSError:
            continue
        if cache is not None:
            cached = cache.get(rel, stat.st_mtime_ns, stat.st_size, raw_bytes)
            if cached is not None:
                facts[rel] = cached
                continue
        text = raw_bytes.decode('utf-8', errors='replace')
        fact = extract_file_fact(root, rel, text, known, base_url, ts_paths)
        facts[rel] = fact
        if cache is not None:
            cache.put(rel, stat.st_mtime_ns, stat.st_size, raw_bytes, fact)
    return facts
