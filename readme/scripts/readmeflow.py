"""Stateless init, render, and verify for a 7-dimension GitHub README.

Run from the project root. Python 3.9+; standard library only.

  init     extract prior pitch/Why from existing README.md; write temp brief.json
  render   validate brief, write <assets>/hero.svg and temp body.md
  verify   check brief, proof artifact, render freshness, svglint, prose word budget,
           and README lint; remove the temp dir on pass
"""
import argparse
import copy
import json
import os
import re
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import mdbody  # noqa: E402
from schema import LIMITS, body_path, brief_path, filled, run_dir, validate_brief  # noqa: E402
from svglint import fatal, lint_svg  # noqa: E402

SKELETON = {
    'target': 'README.md',
    'assets': mdbody.DEFAULT_ASSETS,
    'sources': [],
    'prior': None,
    'project': '',
    'tag': '',
    'tagline': '',
    'pitch': '',
    'badges': [],
    'positioning': {
        'prior_decision': '',
        'evidence': [],
        'problem': '',
        'value': '',
        'trade_offs': [''],
        'alternatives': [{'name': '', 'choose_if': ''}],
    },
    'proof': None,
    'start': {
        'prereq': '',
        'install': {'command': '', 'na': '', 'lang': 'bash', 'note': ''},
        'first_use': {'command': '', 'expected': '', 'lang': 'bash', 'note': ''},
        'removal': {'command': '', 'na': '', 'lang': 'bash', 'note': ''},
    },
    'reference': None,
    'more': None,
    'troubleshooting': None,
    'status': '',
    'links': None,
    'footer': '',
    'unverified': [],
}

LINK = re.compile(r'!?\[([^\]]*)\]\(([^)\s]+)(?:\s+"[^"]*")?\)')
ATTR_SRC = re.compile(r'<(?:img|source)\b[^>]*\b(?:src|srcset)="([^"]+)"')
PLACEHOLDER = re.compile(r'\{[A-Za-z][^}\n]*\}|\b(TODO|TBD|FIXME|lorem ipsum)\b', re.IGNORECASE)
BADGE_LINE = re.compile(r'^(\[?!\[[^\]]*\]\([^)]+\)(\]\([^)]+\))?\s*)+$')


def prose_lines(text):
    """Yield (line_no, line) outside fenced code blocks."""
    fence = None
    for no, line in enumerate(text.splitlines(), 1):
        stripped = line.strip()
        m = re.match(r'(`{3,}|~{3,})', stripped)
        if m:
            if fence is None:
                fence = m.group(1)[0] * len(m.group(1))
            elif stripped.startswith(fence):
                fence = None
            continue
        if fence is None:
            yield no, line


def extract_prior(text):
    """Pull existing opening pitch and ## Why section from README.md as read-only context."""
    pitch_lines, why_lines = [], []
    section = 'top'
    for _, line in prose_lines(text):
        s = line.strip()
        if s.startswith('## '):
            section = 'why' if s[3:].strip().lower().startswith('why') else 'other'
            continue
        if section == 'top':
            if not s or s.startswith(('<', '#', '*', '>')) or BADGE_LINE.match(s):
                continue
            pitch_lines.append(s)
        elif section == 'why':
            why_lines.append(line)
    pitch = ' '.join(pitch_lines).strip()
    why = '\n'.join(why_lines).strip()
    return {'pitch': pitch, 'why': why} if (pitch or why) else None


def prose_word_count(text):
    """Count visible prose words (excluding code fences, tables, HTML, headings, and <details>)."""
    words, in_details = 0, False
    for _, line in prose_lines(text):
        s = line.strip()
        if s.lower().startswith('<details'):
            in_details = True
            continue
        if s.lower().startswith('</details'):
            in_details = False
            continue
        if in_details or not s or s.startswith(('#', '|', '>', '<', '---')):
            continue
        if BADGE_LINE.match(s):
            continue
        clean = LINK.sub(r'\1', re.sub(r'<[^>]+>', ' ', s))
        words += len(re.findall(r"[A-Za-z0-9][A-Za-z0-9_'-]*", clean))
    return words


def load_brief(root):
    path = brief_path(root)
    if not path.exists():
        raise ValueError(f'{path} is missing. Run `init`.')
    brief = json.loads(path.read_text(encoding='utf-8'))
    bad = sorted({c for c in json.dumps(brief, ensure_ascii=False) if ord(c) > 127})
    if bad:
        raise ValueError(f'brief.json has non-ASCII characters: {"".join(bad)}')
    return brief


def stale_files(root, brief):
    stale = []
    for path, content in mdbody.expected(root, brief).items():
        if not path.is_file() or path.read_text(encoding='utf-8') != content:
            stale.append(str(path.relative_to(root)) if path.is_relative_to(root) else path.name)
    if stale:
        raise ValueError('Rendered files missing or stale; run render again:\n  - ' + '\n  - '.join(stale))


def headings(text):
    return [line[3:].strip().lower() for _, line in prose_lines(text) if line.startswith('## ')]


def lint_readme(root, brief):
    target = root / brief['target']
    if not target.is_file():
        return [f'README not found: {brief["target"]}'], 0
    text = target.read_text(encoding='utf-8')
    errors = []
    for no, line in enumerate(text.splitlines(), 1):
        bad = sorted({c for c in line if ord(c) > 127})
        if bad:
            errors.append(f'line {no}: non-ASCII {"".join(bad)}')
    for no, line in prose_lines(text):
        stripped = re.sub(r'`[^`]*`', '', line)
        m = PLACEHOLDER.search(stripped)
        if m:
            errors.append(f'line {no}: placeholder {m.group(0)!r}')
        hrefs = [h for _, h in LINK.findall(line)] + ATTR_SRC.findall(line)
        for href in hrefs:
            if re.match(r'[a-z][a-z0-9+.-]*:|#', href, re.IGNORECASE):
                continue
            local = href.split('#')[0]
            if local and not (target.parent / local).exists():
                errors.append(f'line {no}: missing local target {local}')
    bp = body_path(root)
    if not bp.is_file():
        errors.append(f'{bp} missing; run `readmeflow.py render`.')
    elif bp.read_text(encoding='utf-8').strip() not in text:
        errors.append(f'README does not contain {bp.name} verbatim; re-render and paste unchanged.')

    heads = headings(text)
    why_h = f'why {brief["project"].lower()}'
    for req, label in ((why_h, f'Why {brief["project"]}'), ('quick start', 'Quick start')):
        if req not in heads:
            errors.append(f'missing `## {label}` heading.')
    if why_h in heads and 'quick start' in heads and heads.index(why_h) > heads.index('quick start'):
        errors.append(f'`## Why {brief["project"]}` must appear before `## Quick start`.')

    start = brief.get('start') or {}
    for key in ('install', 'first_use', 'removal'):
        cmd = (start.get(key) or {}).get('command')
        if filled(cmd) and cmd.strip() not in text:
            errors.append(f'start.{key}.command not in README verbatim.')

    words = prose_word_count(text)
    if words > LIMITS['word_fail']:
        errors.append(f'prose word count {words} > {LIMITS["word_fail"]}; trim or move details to docs/.')
    return errors, words


def readme_svgs(root, brief):
    target = root / brief['target']
    if not target.is_file():
        return []
    out = []
    for _, line in prose_lines(target.read_text(encoding='utf-8')):
        for href in [h for _, h in LINK.findall(line)] + ATTR_SRC.findall(line):
            local = href.split('#')[0]
            if not local.endswith('.svg'):
                continue
            path = (target.parent / local).resolve()
            if path.is_file() and path not in out:
                out.append(path)
    return out


def init_run(root):
    rdir = run_dir(root)
    shutil.rmtree(rdir, ignore_errors=True)
    data = copy.deepcopy(SKELETON)
    existing = root / data['target']
    if existing.is_file():
        data['prior'] = extract_prior(existing.read_text(encoding='utf-8', errors='replace'))
    bp = brief_path(root)
    bp.parent.mkdir(parents=True, exist_ok=True)
    bp.write_text(json.dumps(data, indent=2) + '\n', encoding='utf-8')
    print(f'brief: {bp}')
    print(f'body: {body_path(root)}')
    if data['prior']:
        print('prior: extracted existing pitch/Why from README.md (weigh heavily before rewording)')


def verify_run(root):
    brief = load_brief(root)
    errors = validate_brief(brief, root)
    if errors:
        raise ValueError('\n  - '.join(['Verification failed:'] + errors))
    stale_files(root, brief)
    problems = []
    for path in readme_svgs(root, brief):
        problems += lint_svg(path, os.path.relpath(path, root))
    for p in problems:
        if p.startswith('warning:'):
            print(p, file=sys.stderr)
    readme_errs, words = lint_readme(root, brief)
    if LIMITS['word_warn'] < words <= LIMITS['word_fail']:
        print(f'warning: prose word count {words} > {LIMITS["word_warn"]} target', file=sys.stderr)
    all_errs = fatal(problems) + readme_errs
    if all_errs:
        raise ValueError('\n  - '.join(['Verification failed:'] + all_errs))
    proof_kind = (brief.get('proof') or {}).get('kind') or 'none'
    shutil.rmtree(run_dir(root), ignore_errors=True)
    print(f'PASS: {brief["target"]} (words={words}, proof={proof_kind}, unverified={len(brief["unverified"])})')


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--root', type=Path, default=Path.cwd(), help='project root (default: cwd)')
    sub = parser.add_subparsers(dest='command', required=True)
    sub.add_parser('init', help='extract prior positioning and write temp brief.json')
    sub.add_parser('render', help='validate brief; write hero.svg and temp body.md')
    sub.add_parser('verify', help='verify brief, proof, SVGs, word budget, and README; clean temp dir')
    args = parser.parse_args()
    root = args.root.resolve()
    try:
        if args.command == 'init':
            init_run(root)
        elif args.command == 'render':
            for path in mdbody.render(root, load_brief(root)):
                print(path.relative_to(root) if path.is_relative_to(root) else path)
        else:
            verify_run(root)
    except (ValueError, OSError, json.JSONDecodeError, KeyError, TypeError, AttributeError) as err:
        print(f'ERROR: {err}', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
