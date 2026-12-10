"""Initialize and verify the readme skill's temporary brief and generated README.

Run from the project root. Python 3.9+; standard library only.

Ephemeral run files live in an OS temp dir per project root (removed on verify):
  brief.json     findings + explainer spec; agent writes it; scripts read it
  body.md        README sections rendered by svgcards.py (SVG cards + nav)
"""
import argparse
import json
import re
import shutil
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import svgcards  # noqa: E402


def brief_path(root):
    return svgcards.brief_path(root)


def body_path(root):
    return svgcards.body_path(root)


SKELETON = {
    'target': 'README.md',
    'assets': svgcards.DEFAULT_ASSETS,
    'sources': [],
    'install': {'command': '', 'na': '', 'lang': 'bash', 'prereq': '', 'note': ''},
    'first_use': {'command': '', 'expected': '', 'lang': 'bash', 'note': ''},
    'removal': {'command': '', 'na': '', 'lang': 'bash', 'note': ''},
    'keep': [],
    'explainer': {
        'title': '', 'tag': '', 'lead': [''],
        'how': {'intro': '', 'steps': [{'name': '', 'body': ''}], 'key_idea': ''},
        'terms': [{'q': '', 'a': ''}],
        'parts': {'intro': '', 'items': [{'name': '', 'file': '', 'tools': [], 'what': '', 'how': [''], 'why': ''}]},
        'output': None,
        'reference': None,
        'principles': None,
        'footer': '',
    },
    'unverified': [],
}


# --- brief ------------------------------------------------------------------

def load_brief(root):
    path = brief_path(root)
    if not path.exists():
        raise ValueError(f'{path} is missing. Run `init`.')
    brief = json.loads(path.read_text(encoding='utf-8'))
    text = json.dumps(brief, ensure_ascii=False)
    bad = sorted({c for c in text if ord(c) > 127})
    if bad:
        raise ValueError(f'brief.json has non-ASCII characters: {"".join(bad)}')
    return brief


def filled(value):
    return isinstance(value, str) and value.strip() != ''


def need(errors, ok, message):
    if not ok:
        errors.append(message)


def one_of(errors, brief, key):
    field = brief.get(key) or {}
    has = [filled(field.get('command')), filled(field.get('na'))]
    need(errors, sum(has) == 1, f'`{key}` needs exactly one of `command` or `na`.')


def raise_if(errors):
    if errors:
        raise ValueError('\n  - '.join(['Verification failed:'] + errors))


def check_brief(root, brief):
    errors = []
    need(errors, filled(brief.get('target')), '`target` is empty.')
    need(errors, any(filled(s) for s in brief.get('sources') or []), '`sources` is empty.')
    one_of(errors, brief, 'install')
    one_of(errors, brief, 'removal')
    fu = brief.get('first_use') or {}
    need(errors, filled(fu.get('command')) and filled(fu.get('expected')),
         '`first_use` needs `command` and `expected`.')
    if not isinstance(brief.get('unverified'), list):
        errors.append('`unverified` must be a list.')
    ex_errors = svgcards.validate_brief(brief)
    errors.extend(ex_errors)
    if not ex_errors:
        ex = brief.get('explainer') or {}
        for i, part in enumerate(ex['parts']['items']):
            if not (root / part['file']).exists():
                errors.append(f'explainer.parts.items[{i}].file not found: {part["file"]}')
    return errors


def stale_files(root, brief):
    stale = []
    for path, content in svgcards.expected(root, brief).items():
        if not path.is_file() or path.read_text(encoding='utf-8') != content:
            try:
                stale.append(str(path.relative_to(root)))
            except ValueError:
                stale.append(path.name)
    if stale:
        raise ValueError('Rendered files missing or stale; run render again:\n  - ' + '\n  - '.join(stale))


# --- README lint --------------------------------------------------------------

LINK = re.compile(r'!?\[([^\]]*)\]\(([^)\s]+)(?:\s+"[^"]*")?\)')
IMG_SRC = re.compile(r'<img\b[^>]*\bsrc="([^"]+)"')
PLACEHOLDER_MD = re.compile(r'\{[A-Za-z][^}\n]*\}|\b(TODO|TBD|FIXME|lorem ipsum)\b', re.IGNORECASE)


def prose_lines(text):
    """Yield (line_no, line) outside fenced code blocks."""
    fence = None
    for no, line in enumerate(text.splitlines(), 1):
        stripped = line.strip()
        marker = re.match(r'(`{3,}|~{3,})', stripped)
        if marker:
            if fence is None:
                fence = marker.group(1)[0] * len(marker.group(1))
            elif stripped.startswith(fence):
                fence = None
            continue
        if fence is None:
            yield no, line


def headings(text):
    return [line.lstrip('#').strip().lower() for _, line in prose_lines(text) if line.startswith('## ')]


def lint(root, brief):
    target = root / brief['target']
    if not target.is_file():
        return [f'README not found: {brief["target"]}']
    text = target.read_text(encoding='utf-8')
    errors = []
    for no, line in enumerate(text.splitlines(), 1):
        bad = sorted({c for c in line if ord(c) > 127})
        if bad:
            errors.append(f'line {no}: non-ASCII {"".join(bad)}')
    for no, line in prose_lines(text):
        line = re.sub(r'`[^`]*`', '', line)
        m = PLACEHOLDER_MD.search(line)
        if m:
            errors.append(f'line {no}: placeholder {m.group(0)!r}')
        hrefs = [h for _, h in LINK.findall(line)] + IMG_SRC.findall(line)
        for href in hrefs:
            if re.match(r'[a-z][a-z0-9+.-]*:|#', href, re.IGNORECASE):
                continue
            local = href.split('#')[0]
            if local and not (target.parent / local).exists():
                errors.append(f'line {no}: missing link target {local}')
    body = body_path(root)
    if not body.is_file():
        errors.append(f'{body} missing; run svgcards.py render.')
    elif body.read_text(encoding='utf-8').strip() not in text:
        errors.append(f'README does not contain {body.name} verbatim; re-render and paste it unchanged.')
    heads = headings(text)
    ex = brief.get('explainer') or {}
    req = (['how it works'] if ex.get('how') is not None else []) + \
          (['key terms'] if ex.get('terms') is not None else []) + \
          ['the parts', 'getting started']
    for h in req:
        need(errors, h in heads, f'missing `## {h.capitalize()}` heading.')
    if 'how it works' in heads and 'key terms' in heads:
        need(errors, heads.index('how it works') < heads.index('key terms'),
             '`## How it works` must appear before `## Key terms`.')
    for key in ('install', 'first_use', 'removal'):
        cmd = (brief.get(key) or {}).get('command')
        if filled(cmd) and cmd.strip() not in text:
            errors.append(f'`{key}.command` not in README verbatim.')
    return errors


# --- commands ---------------------------------------------------------------

def write_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix('.tmp')
    tmp.write_text(json.dumps(data, indent=2) + '\n', encoding='utf-8')
    tmp.replace(path)


def init_run(root):
    rdir = svgcards.run_dir(root)
    shutil.rmtree(rdir, ignore_errors=True)
    write_json(brief_path(root), SKELETON)
    print(f'brief: {brief_path(root)}')
    print(f'body: {body_path(root)}')


def verify_run(root):
    brief = load_brief(root)
    raise_if(check_brief(root, brief))
    stale_files(root, brief)
    for path in sorted((root / svgcards.assets_dir(brief)).glob('*.svg')):
        try:
            ET.parse(path)
        except ET.ParseError as error:
            raise ValueError(f'{path.relative_to(root)} is not valid XML: {error}')
    raise_if(lint(root, brief))
    target = brief['target']
    assets = svgcards.assets_dir(brief)
    unverified = len(brief['unverified'])
    shutil.rmtree(svgcards.run_dir(root), ignore_errors=True)
    print(f'PASS: {target} ({assets}/, unverified={unverified})')


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--root', type=Path, default=Path.cwd(), help='project root (default: cwd)')
    commands = parser.add_subparsers(dest='command', required=True)
    commands.add_parser('init', help='create a fresh temp brief.json skeleton and print its path')
    commands.add_parser('verify', help='validate brief, rendered SVGs, and README; remove temp dir on pass')
    args = parser.parse_args()
    root = args.root.resolve()
    try:
        if args.command == 'init':
            init_run(root)
        else:
            verify_run(root)
    except (ValueError, OSError, json.JSONDecodeError, KeyError, TypeError, AttributeError) as error:
        print(f'ERROR: {error}', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
