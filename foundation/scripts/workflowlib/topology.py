"""The topology engine probe: an external binary behind a subprocess contract, found on PATH, never installed.

Mirrors `guard.py` for `repo-topo`: reads the repo's optional `topology` block from `.agents/foundation.json`,
probes the binary (`--version` with `build-maps --help` fallback), builds argv lists, and executes them with
a single retry on tool-fault exit 2. Python 3.9+, standard library only.
"""
import json
import shutil
import subprocess
from pathlib import Path

TOPO_TOOL = 'repo-topo'
RECORD_PATH = '.agents/foundation.json'
PROBE_TIMEOUT = 10.0
RUN_TIMEOUT = 300.0
ARTIFACT_DIR = '.agents/artifacts/topo'


def _text(value):
    """A non-empty stripped string, else None."""
    return value.strip() if isinstance(value, str) and value.strip() else None


def config(root):
    """The repo's optional `topology` block as `{pin, source, strict, error}`."""
    base = {'pin': None, 'source': None, 'strict': False, 'error': None}
    try:
        text = (Path(root) / RECORD_PATH).read_text(encoding='utf-8')
    except FileNotFoundError:
        return base
    except (OSError, UnicodeDecodeError):
        return dict(base, error='unreadable-record')
    try:
        data = json.loads(text)
    except ValueError:
        return dict(base, error='malformed-record')
    if not isinstance(data, dict):
        return dict(base, error='malformed-record')
    block = data.get('topology')
    if block is None:
        return base
    if not isinstance(block, dict):
        return dict(base, error='malformed-topology')
    pin, source, strict = block.get('pin'), block.get('source'), block.get('strict', False)
    wrong = ((pin is not None and not isinstance(pin, str))
             or (source is not None and not isinstance(source, str))
             or not isinstance(strict, bool))
    if wrong:
        return dict(base, error='malformed-topology')
    return {'pin': _text(pin), 'source': _text(source), 'strict': strict, 'error': None}


def _same_version(pin, version):
    """True or False when both sides are readable, else None."""
    left, right = _text(pin), _text(version)
    if left is None or right is None:
        return None
    return left.lstrip('vV') == right.lstrip('vV')


def probe(root):
    """Locate `repo-topo` and prove it runs: `{available, path, version, pin, match, error}`."""
    settings = config(root)
    path = shutil.which(TOPO_TOOL)
    result = {'available': False, 'path': path, 'version': None, 'pin': settings['pin'],
              'match': None, 'error': 'not-found'}
    if path is None:
        return result
    version = None
    try:
        ver_run = subprocess.run([path, '--version'], capture_output=True, text=True,
                                 stdin=subprocess.DEVNULL, timeout=PROBE_TIMEOUT, shell=False)
        if ver_run.returncode == 0 and _text(ver_run.stdout):
            version = ver_run.stdout.strip().splitlines()[0].strip()
        else:
            help_run = subprocess.run([path, 'build-maps', '--help'], capture_output=True, text=True,
                                      stdin=subprocess.DEVNULL, timeout=PROBE_TIMEOUT, shell=False)
            if help_run.returncode != 0:
                return dict(result, error='probe-failed')
    except subprocess.TimeoutExpired:
        return dict(result, error='probe-timeout')
    except OSError:
        return dict(result, error='probe-failed')
    return {'available': True, 'path': path, 'version': version, 'pin': settings['pin'],
            'match': _same_version(settings['pin'], version), 'error': None}


def is_available(root):
    """Whether `repo-topo` can run for this root."""
    return probe(root)['available']


def build_maps_argv(root, should_write=False, path=None):
    """argv for `repo-topo build-maps`."""
    flag = '--write' if should_write else '--check'
    return [path or TOPO_TOOL, 'build-maps', '--root', str(root), flag]


def scope_pack_argv(root, targets, intent='intra-cell', path=None):
    """argv for `repo-topo scope-pack`."""
    argv = [path or TOPO_TOOL, 'scope-pack', '--root', str(root), '--intent', str(intent)]
    for target in targets:
        argv.extend(['--target', str(target)])
    return argv


def mri_argv(root, path=None):
    """argv for `repo-topo mri`."""
    return [path or TOPO_TOOL, 'mri', '--root', str(root)]


def migration_next_argv(root, verify_advance=False, path=None):
    """argv for `repo-topo migration next`."""
    argv = [path or TOPO_TOOL, 'migration', 'next', '--root', str(root)]
    if verify_advance:
        argv.append('--verify-advance')
    return argv


def _parse_json(stdout):
    try:
        data = json.loads(stdout)
        return data if isinstance(data, dict) else None
    except ValueError:
        return None


def run_argv(root, argv, timeout=RUN_TIMEOUT):
    """Execute one `repo-topo` argv list; retry once on exit 2 when no JSON verdict was produced."""
    for attempt in range(2):
        try:
            proc = subprocess.run(argv, cwd=str(root), capture_output=True, text=True,
                                  stdin=subprocess.DEVNULL, timeout=timeout, shell=False)
        except subprocess.TimeoutExpired:
            return {'status': 'blocked', 'reason': 'topo-timeout', 'exit_code': 2, 'violations': []}
        except OSError as exc:
            return {'status': 'blocked', 'reason': f'topo-exec-failed: {exc}', 'exit_code': 2, 'violations': []}
        payload = _parse_json(proc.stdout)
        if proc.returncode == 2 and payload is None and attempt == 0:
            continue
        if payload is not None:
            payload.setdefault('exit_code', proc.returncode)
            return payload
        return {'status': 'blocked', 'reason': 'topo-invalid-json', 'exit_code': proc.returncode,
                'stderr': (proc.stderr or '')[:300], 'violations': []}
    return {'status': 'blocked', 'reason': 'topo-fault', 'exit_code': 2, 'violations': []}


def report(root, name, verdict):
    """Persist a bounded JSON verdict under `.agents/artifacts/topo/<name>.json`."""
    out_dir = Path(root) / ARTIFACT_DIR
    out_dir.mkdir(parents=True, exist_ok=True)
    target = out_dir / f'{name}.json'
    target.write_text(json.dumps(verdict, indent=2) + '\n', encoding='utf-8')
    return target
