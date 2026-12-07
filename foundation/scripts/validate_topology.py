#!/usr/bin/env python3
"""Read-only validator for B-Tree topology maps, external context, constraints, and migration ratchets.

Matches foundation's validate.py contract: prints JSON {checks, failed}, exits 1 on any failure.
Never executes project code. Python 3.9+; standard library only.
"""
import argparse
import fnmatch
import json
import os
import re
import sys
from datetime import date
from pathlib import Path

SKIP_DIRS = {'.git', 'node_modules', '.venv', 'venv', 'dist', 'build', '__pycache__', '.agents'}
SOURCE_EXTS = {'.ts', '.tsx', '.js', '.jsx', '.mjs', '.cjs', '.py'}
TEST_MARKERS = ('__tests__', 'tests', 'test', '.test.', '.spec.', '.fixture.')
BUILTIN_ENVS = {'NODE_ENV', 'PATH', 'HOME', 'USER', 'PWD', 'CI', 'TZ', 'LANG', 'DEBUG', 'PORT',
                'MODE', 'DEV', 'PROD', 'BASE_URL', 'SSR'}
SAFE_HOSTS = {'localhost', '127.0.0.1', '0.0.0.0', 'example.com', 'api.example.com', 'www.w3.org'}

ISO_DATE = re.compile(r'^\d{4}-\d{2}-\d{2}$')
UNANSWERED = re.compile(r'^<.*>$')
ENV_REF = re.compile(
    r'(?:(?:process\.env|import\.meta\.env)\.([A-Z][A-Z0-9_]{2,})\b'
    r'|os\.(?:environ(?:\.get)?|getenv)\(\s*["\']([A-Z][A-Z0-9_]{2,})["\'])'
)
URL_HOST = re.compile(r'https?://([A-Za-z0-9.-]+\.[A-Za-z]{2,})')

SYS_REQUIRED = ('kind', 'purpose', 'owner', 'protocol', 'failure_mode', 'blast_radius', 'reviewed')
SYS_KEYS = set(SYS_REQUIRED) | {'hosts', 'sdks', 'env_vars', 'credentials', 'contract_path', 'rate_limit', 'sla'}
SYS_KINDS = ('api', 'database', 'queue', 'saas', 'host', 'storage')
SYS_FAILURES = ('fail-open', 'fail-closed', 'degraded-cache', 'retry-queue')

CON_REQUIRED = ('category', 'owner', 'applies_to', 'rule', 'verify')
CON_KEYS = set(CON_REQUIRED) | {'review_by', 'permanent', 'justification', 'invariants'}
CON_CATEGORIES = ('regulatory', 'cost', 'operational', 'security', 'product')

MIG_STATES = ('queued', 'characterizing', 'severing', 'extracted', 'hardened')
WAIVER_REQUIRED = ('id', 'kind', 'target', 'owner', 'expires_at', 'reason')


def walk_files(root):
    """Repo-relative POSIX paths of all non-skipped files."""
    found = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(d for d in dirnames if d not in SKIP_DIRS)
        rel = Path(dirpath).relative_to(root)
        for name in sorted(filenames):
            found.append((rel / name).as_posix())
    return found


def parse_flat_yaml(path):
    """Parse 2-level `ENTRY:\\n  key: value` YAML without PyYAML."""
    try:
        lines = path.read_text(encoding='utf-8').splitlines()
    except (OSError, UnicodeDecodeError):
        return None
    entries, current = {}, None
    for raw in lines:
        line = raw.split(' #', 1)[0].rstrip()
        if not line.strip() or line.lstrip().startswith('#'):
            continue
        if not line.startswith((' ', '\t')):
            current = line.rstrip(':').strip()
            entries.setdefault(current, {})
            continue
        key, _, value = line.strip().partition(':')
        entries.setdefault(current or '', {}).setdefault(key.strip(), []).append(value.strip())
    return entries


def first_val(fields, key):
    rows = fields.get(key) or []
    return rows[0].strip().strip('"\'') if rows else ''


def parse_list(raw):
    text = (raw or '').strip()
    if text.startswith('[') and text.endswith(']'):
        text = text[1:-1]
    return [item.strip().strip('"\'') for item in text.split(',') if item.strip().strip('"\'')]


def match_glob(paths, pattern):
    pats = [pattern, pattern[3:]] if pattern.startswith('**/') else [pattern]
    return any(any(fnmatch.fnmatch(p, q) for q in pats) for p in paths)


def load_waivers(root, today):
    """Return (active_set, problems) keyed by (kind, target)."""
    path = root / '.agents' / 'waivers.json'
    if not path.is_file():
        return set(), []
    try:
        data = json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return set(), ['waivers.json is unreadable JSON']
    if not isinstance(data, dict) or data.get('schema') != 'repo.waivers/1' or not isinstance(data.get('waivers'), list):
        return set(), ['waivers.json must use schema repo.waivers/1 with a waivers list']
    active, problems = set(), []
    for item in data['waivers']:
        if not isinstance(item, dict):
            problems.append('waiver entry must be an object')
            continue
        waiver_id = item.get('id') or '<unnamed>'
        for req in WAIVER_REQUIRED:
            val = item.get(req)
            if not isinstance(val, str) or not val.strip():
                problems.append(f'waiver {waiver_id} is missing required field {req}')
        expires = str(item.get('expires_at') or '')
        if not ISO_DATE.match(expires):
            problems.append(f'waiver {waiver_id} has invalid expires_at {expires!r}')
        elif expires < today.isoformat():
            problems.append(f'waiver {waiver_id} ({item.get("target")}) expired on {expires}')
        else:
            active.add((item.get('kind'), item.get('target')))
    return active, problems


def check_btree_topology(root, waivers):
    """Validate root.map.json recursively: B-Tree branching factor, leaf mass budgets, no broken links."""
    root_map = root / '.agents' / 'maps' / 'root.map.json'
    if not root_map.is_file():
        return None
    problems, visited = [], set()

    def visit(map_path, expected_kind=None):
        key = str(map_path.resolve())
        if key in visited:
            problems.append(f'cycle in map tree at {map_path.relative_to(root).as_posix()}')
            return
        visited.add(key)
        try:
            node = json.loads(map_path.read_text(encoding='utf-8'))
        except (OSError, ValueError):
            problems.append(f'unreadable map: {map_path.relative_to(root).as_posix()}')
            return
        if not isinstance(node, dict):
            problems.append(f'{map_path.name}: map must be a JSON object')
            return
        if node.get('schema') != 'repo.map/1':
            problems.append(f'{map_path.name}: unsupported schema {node.get("schema")!r}')
        kind, nid = node.get('kind'), node.get('id') or map_path.name
        if expected_kind and kind != expected_kind:
            problems.append(f'{nid}: expected kind {expected_kind}, got {kind}')
        budgets = node.get('budgets') or {}
        metrics = node.get('metrics') or {}
        max_children = budgets.get('max_children', 15)
        max_loc = budgets.get('max_loc', 10000)
        max_tokens = budgets.get('max_tokens', 60000)
        if kind in ('root', 'domain'):
            children = node.get('children') or []
            if len(children) > max_children and ('branch-factor', nid) not in waivers:
                problems.append(f'{nid}: {len(children)} children exceeds max_children {max_children}')
            for child in children:
                child_map = root / str(child.get('map_path') or '')
                if not child_map.is_file():
                    problems.append(f'{nid}: missing child map {child.get("map_path")}')
                else:
                    visit(child_map, child.get('kind'))
        elif kind == 'cell':
            loc, tokens = metrics.get('loc', 0), metrics.get('tokens', 0)
            if loc > max_loc and ('cell-budget', nid) not in waivers:
                problems.append(f'{nid}: {loc} LoC exceeds budget {max_loc}')
            if tokens > max_tokens and ('cell-budget', nid) not in waivers:
                problems.append(f'{nid}: {tokens} tokens exceeds budget {max_tokens}')
            entry = (node.get('surface') or {}).get('entry')
            if not entry or not (root / entry).is_file():
                problems.append(f'{nid}: missing public entry {entry!r}')
        else:
            problems.append(f'{nid}: invalid map kind {kind!r}')

    visit(root_map, expected_kind='root')
    return problems


def check_system_context(root):
    """Validate .agents/system-context.yaml and return (problems_or_None, declared_envs, declared_hosts)."""
    path = root / '.agents' / 'system-context.yaml'
    if not path.is_file():
        return None, set(), set()
    entries = parse_flat_yaml(path)
    if entries is None:
        return ['unreadable system-context.yaml'], set(), set()
    creds_path = root / '.agents' / 'credentials.yaml'
    known_creds = set(parse_flat_yaml(creds_path) or {}) if creds_path.is_file() else set()
    problems, envs, hosts = ([] if entries else ['system-context.yaml lists no systems']), set(), set()
    for name, fields in entries.items():
        unknown = sorted(set(fields) - SYS_KEYS)
        if unknown:
            problems.append(f'{name}: unknown keys {", ".join(unknown)}')
        for key in SYS_REQUIRED:
            val = first_val(fields, key)
            if not val or UNANSWERED.match(val):
                problems.append(f'{name}: missing or placeholder {key}')
        kind, failure = first_val(fields, 'kind'), first_val(fields, 'failure_mode')
        if kind and kind not in SYS_KINDS:
            problems.append(f'{name}: invalid kind {kind}')
        if failure and failure not in SYS_FAILURES:
            problems.append(f'{name}: invalid failure_mode {failure}')
        reviewed = first_val(fields, 'reviewed')
        if reviewed and not ISO_DATE.match(reviewed):
            problems.append(f'{name}: reviewed {reviewed!r} is not YYYY-MM-DD')
        contract = first_val(fields, 'contract_path')
        if contract and not (root / contract).is_file():
            problems.append(f'{name}: contract_path missing ({contract})')
        for cred in parse_list(first_val(fields, 'credentials')):
            envs.add(cred)
            if creds_path.is_file() and cred not in known_creds:
                problems.append(f'{name}: credential {cred} absent from .agents/credentials.yaml')
        envs.update(parse_list(first_val(fields, 'env_vars')))
        hosts.update(h.lower() for h in parse_list(first_val(fields, 'hosts')))
    return problems, envs, hosts


def check_external_closure(root, files, declared_envs, declared_hosts, waivers):
    """Ensure every env var and outbound HTTPS host in source code is declared in .agents/."""
    creds_path = root / '.agents' / 'credentials.yaml'
    sys_path = root / '.agents' / 'system-context.yaml'
    if not creds_path.is_file() and not sys_path.is_file():
        return None
    known_envs = set(BUILTIN_ENVS) | set(declared_envs)
    if creds_path.is_file():
        known_envs.update(parse_flat_yaml(creds_path) or {})
    for env_file in ('.env.example', '.env.sample', '.env.template'):
        p = root / env_file
        if p.is_file():
            for line in p.read_text(encoding='utf-8', errors='replace').splitlines():
                if '=' in line and not line.lstrip().startswith('#'):
                    known_envs.add(line.split('=', 1)[0].strip())
    known_hosts = set(SAFE_HOSTS) | set(declared_hosts)
    problems = []
    for rel in files:
        if Path(rel).suffix not in SOURCE_EXTS or any(m in rel for m in TEST_MARKERS):
            continue
        try:
            text = (root / rel).read_text(encoding='utf-8', errors='replace')
        except OSError:
            continue
        for m in ENV_REF.finditer(text):
            var = m.group(1) or m.group(2)
            if var not in known_envs and ('env-closure', var) not in waivers:
                problems.append(f'undeclared env var {var} in {rel}')
        if sys_path.is_file():
            for host in URL_HOST.findall(text):
                low = host.lower()
                if low not in known_hosts and ('host-closure', low) not in waivers:
                    problems.append(f'undeclared external host {low} in {rel}')
    return sorted(set(problems))


def check_constraints(root, files, today):
    """Validate .agents/constraints.yaml: closed keys, valid globs, unexpired review dates."""
    path = root / '.agents' / 'constraints.yaml'
    if not path.is_file():
        return None
    entries = parse_flat_yaml(path)
    if entries is None:
        return ['unreadable constraints.yaml']
    problems = [] if entries else ['constraints.yaml lists no rules']
    for rule_id, fields in entries.items():
        unknown = sorted(set(fields) - CON_KEYS)
        if unknown:
            problems.append(f'{rule_id}: unknown keys {", ".join(unknown)}')
        for key in CON_REQUIRED:
            val = first_val(fields, key)
            if not val or UNANSWERED.match(val):
                problems.append(f'{rule_id}: missing or placeholder {key}')
        cat = first_val(fields, 'category')
        if cat and cat not in CON_CATEGORIES:
            problems.append(f'{rule_id}: invalid category {cat}')
        permanent = first_val(fields, 'permanent').lower() == 'true'
        review_by = first_val(fields, 'review_by')
        if permanent:
            if not first_val(fields, 'justification'):
                problems.append(f'{rule_id}: permanent constraint requires justification')
        elif not ISO_DATE.match(review_by):
            problems.append(f'{rule_id}: review_by {review_by!r} must be YYYY-MM-DD (or set permanent: true)')
        elif review_by < today.isoformat():
            problems.append(f'{rule_id}: review_by expired on {review_by}')
        globs = parse_list(first_val(fields, 'applies_to'))
        if globs and not any(match_glob(files, g) for g in globs):
            problems.append(f'{rule_id}: applies_to globs match no repo files')
    return problems


def count_loc(folder):
    total = 0
    if not folder.is_dir():
        return 0
    for dirpath, dirnames, filenames in os.walk(folder):
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS]
        for name in filenames:
            p = Path(dirpath) / name
            if p.suffix in SOURCE_EXTS:
                try:
                    total += sum(1 for line in p.read_text(encoding='utf-8', errors='replace').splitlines()
                                 if line.strip())
                except OSError:
                    continue
    return total


def check_migration_ledger(root, today):
    """Validate .agents/migration-ledger.json: state invariants, adapter TTLs, monotonic legacy LoC."""
    path = root / '.agents' / 'migration-ledger.json'
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return ['unreadable migration-ledger.json']
    if not isinstance(data, dict):
        return ['migration-ledger.json must be a JSON object']
    problems = []
    if data.get('schema') != 'repo.migration/1':
        problems.append(f'unsupported schema {data.get("schema")!r}')
    ratchet = data.get('ratchet') or {}
    legacy_root = ratchet.get('legacy_root')
    max_loc = ratchet.get('max_legacy_loc')
    if legacy_root and isinstance(max_loc, int):
        live_loc = count_loc(root / legacy_root)
        if live_loc > max_loc:
            problems.append(f'legacy LoC ratchet breached: {live_loc} > {max_loc} in {legacy_root}')
    for cell in data.get('cells') or []:
        cell_id, state = cell.get('id') or '<unnamed>', cell.get('state')
        if state not in MIG_STATES:
            problems.append(f'{cell_id}: invalid state {state!r}')
        for adapter in cell.get('adapters') or []:
            expires = str(adapter.get('expires_at') or '')
            if not ISO_DATE.match(expires) or expires < today.isoformat():
                problems.append(f'{cell_id}: adapter {adapter.get("path")} expired or invalid ({expires})')
        if state == 'hardened':
            if cell.get('cut_set'):
                problems.append(f'{cell_id}: hardened cell still has non-empty cut_set')
            if cell.get('adapters'):
                problems.append(f'{cell_id}: hardened cell still has active legacy adapters')
            cell_map = root / str(cell.get('target_path') or '') / 'cell.map.json'
            if not cell_map.is_file():
                problems.append(f'{cell_id}: hardened cell missing {cell_map.relative_to(root).as_posix()}')
    return problems


def run_checks(root, today=None):
    """Run all topology/external-context/migration checks and return (checks, failed)."""
    today = today or date.today()
    files = walk_files(root)
    checks = []

    def record(name, problems):
        if problems is None:
            checks.append({'name': name, 'status': 'skipped', 'detail': 'not evidenced'})
        elif problems:
            checks.append({'name': name, 'status': 'fail', 'detail': '; '.join(problems)[:500]})
        else:
            checks.append({'name': name, 'status': 'pass', 'detail': ''})

    waivers, waiver_problems = load_waivers(root, today)
    if (root / '.agents' / 'waivers.json').is_file():
        record('waivers are valid and unexpired', waiver_problems)
    else:
        record('waivers are valid and unexpired', None)

    record('btree topology budgets hold', check_btree_topology(root, waivers))

    sys_problems, declared_envs, declared_hosts = check_system_context(root)
    record('system context inventory is complete', sys_problems)
    record('external references are closed',
           check_external_closure(root, files, declared_envs, declared_hosts, waivers))
    record('non-code constraints are valid', check_constraints(root, files, today))
    record('migration ledger ratchet holds', check_migration_ledger(root, today))

    failed = [c['name'] for c in checks if c['status'] == 'fail']
    return checks, failed


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', default='.', help='project root')
    root = Path(parser.parse_args().root).resolve()
    if not root.is_dir():
        print(json.dumps({'error': f'not a directory: {root}'}))
        return 1
    checks, failed = run_checks(root)
    print(json.dumps({'checks': checks, 'failed': failed}, indent=2))
    return 1 if failed else 0


if __name__ == '__main__':
    sys.exit(main())
