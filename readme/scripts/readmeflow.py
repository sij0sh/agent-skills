"""State machine that drives the readme skill.

Run from the project root. Python 3.9+; standard library only.

Ephemeral run files live in an OS temp dir per project root (removed on verify):
  workflow.json  current run; script owns it
  brief.json     findings + explainer spec; agent writes it; script reads it
  body.md        README sections rendered by svgcards.py (SVG cards + nav)
"""
import argparse
import json
import re
import shlex
import shutil
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import svgcards  # noqa: E402

SKILL_DIR = Path(__file__).resolve().parent.parent
REFS = SKILL_DIR / 'references'
SVGCARDS = Path(__file__).resolve().parent / 'svgcards.py'


def state_path(root):
    return svgcards.run_dir(root) / 'workflow.json'


def brief_path(root):
    return svgcards.brief_path(root)


def body_path(root):
    return svgcards.body_path(root)

ORDER = ['inspect', 'outline', 'render', 'draft', 'verify']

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

PROMPTS = {
    'inspect': (
        'Read the project before writing. Cover what exists:\n'
        '- Existing README, docs, architecture notes, ADRs, any explainer HTML: '
        'correct commands, claims, terms, voice.\n'
        '- Manifest and entry points (package.json, pyproject.toml, Cargo.toml, go.mod, ...).\n'
        '- Source modules: what each does, the files it lives in, the hooks/commands/APIs it touches.\n'
        '- Config, thresholds, defaults, env vars, commands; invariants and tests that enforce rules.\n'
        '- Install, run, test, and removal paths: scripts, CLI --help, host-app settings.\n'
        'Fill {brief}: `target` (README path), `sources` (files and commands read), '
        '`install` and `removal` (`command`, or `na` with the reason, e.g. hosted '
        'service), `first_use` (smallest runnable `command` and its `expected` '
        'result), `keep` (correct existing content to preserve). Optional per command: '
        '`lang` (fence language, default bash), `note` (1-2 sentences: what it does, or '
        'what remains after removal), `install.prereq` (short pill, e.g. `Python 3.9+`). '
        'Use only commands found in the repo; never invent one.\n'
        'Done when target, sources, install, first_use, and removal are filled.'
    ),
    'outline': (
        'Read {template_md}, {style}, {design}, and {examples}. Fill `explainer` in '
        '{brief}: an explainer for a reader new to the project. Teach what it is, '
        'how it works, and why each piece exists. Every fact needs a source you read.\n'
        '1. `title`, `tag` (optional short category pill, e.g. `CLI tool`, `Agent skill`; '
        'omit if the title is clear; never append `101`), `lead` (1-2 short paragraphs: '
        'what it does, how, one key guarantee; never list the README sections).\n'
        '2. `how`: `steps` = the pipeline/lifecycle in run order (short lowercase '
        'names), `intro`, `key_idea` (the one insight, bold label first). Plain '
        'language; no undefined jargon.\n'
        '3. `terms`: concepts the parts rely on, as a noun label (`brief.json`, '
        '`Step check`) + 1-2 sentence answer.\n'
        '4. `parts.items`: one per real module: `file` (existing path), `tools` '
        '(hooks/commands/files it touches), `what`, `how` (bullets), `why`.\n'
        '5. Optional, only with source: `output` (what the user/system gets, as a '
        'table), `reference.tables` (triggers, controls, config), `principles` '
        '(rules/invariants with `tag`), `footer` (sources line). Delete or null '
        'what has no source.\n'
        'Field caps and inline markup (`code`, **bold**): {design}. ASCII only.\n'
        'Done when the spec validates.'
    ),
    'render': (
        'Run: {python} {svgcards} --root {root} render\n'
        'It writes one SVG per section under `assets` and the README body to {body}. '
        'Open 1-2 SVGs (browser) to check nothing overflows; if text crowds, shorten '
        'the field in the brief and render again. Never hand-edit generated files.\n'
        'Done when the files on disk match the brief.'
    ),
    'draft': (
        'Write `target`: paste {body} verbatim (it already holds every section, '
        'including `## Getting started` with the commands). Existing README: add '
        'preserved `keep` content after it. Then append `<sub>` + `explainer.footer` '
        '+ `</sub>` if set. See {template_md}. Change no other file.\n'
        'Done when `target` exists.'
    ),
    'verify': (
        'Run `install` and `first_use` when safe (no system-wide install, no '
        'network side effects, no secrets). Expected output must come from a real '
        'run. Each command you could not run: add its key (`install`, `first_use`, '
        '`removal`) to `unverified`, re-run render (adds an `untested` pill) and re-paste '
        '{body}. Re-read the README against {style}.\n'
        'Then run `done`; it lints the README (ASCII, placeholders, links and images, '
        'required sections in order, verbatim commands, current body.md included '
        'unchanged). Fix and rerun '
        'until it passes.'
    ),
}

# --- brief ------------------------------------------------------------------

def load_brief(root):
    path = brief_path(root)
    if not path.exists():
        raise ValueError(f'{path} is missing. Run `start`.')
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
        raise ValueError('\n  - '.join(['Step not done:'] + errors))


def check_inspect(root, state, args):
    b = load_brief(root)
    errors = []
    need(errors, filled(b.get('target')), '`target` is empty.')
    need(errors, any(filled(s) for s in b.get('sources') or []), '`sources` is empty.')
    one_of(errors, b, 'install')
    one_of(errors, b, 'removal')
    fu = b.get('first_use') or {}
    need(errors, filled(fu.get('command')) and filled(fu.get('expected')),
         '`first_use` needs `command` and `expected`.')
    raise_if(errors)


def check_outline(root, state, args):
    b = load_brief(root)
    ex = b.get('explainer')
    errors = svgcards.validate_brief(b)
    if not errors:
        for i, part in enumerate(ex['parts']['items']):
            if not (root / part['file']).exists():
                errors.append(f'explainer.parts.items[{i}].file not found: {part["file"]}')
    raise_if(errors)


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


def check_render(root, state, args):
    brief = load_brief(root)
    raise_if(svgcards.validate_brief(brief))
    stale_files(root, brief)
    for path in sorted((root / svgcards.assets_dir(brief)).glob('*.svg')):
        try:
            ET.parse(path)
        except ET.ParseError as error:
            raise ValueError(f'{path.relative_to(root)} is not valid XML: {error}')


def check_draft(root, state, args):
    target = load_brief(root).get('target')
    if not (root / target).is_file():
        raise ValueError(f'README not found: {target}')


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
        errors.append(f'{body} missing; go back to render.')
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


def check_verify(root, state, args):
    brief = load_brief(root)
    if not isinstance(brief.get('unverified'), list):
        raise ValueError('`unverified` must be a list.')
    stale_files(root, brief)
    raise_if(lint(root, brief))


CHECKS = {
    'inspect': check_inspect,
    'outline': check_outline,
    'render': check_render,
    'draft': check_draft,
    'verify': check_verify,
}


def done_message(root, state):
    brief = load_brief(root)
    return '\n'.join([
        'DONE: README complete. Report to the user:',
        f'- Path: {brief["target"]}; SVGs in {svgcards.assets_dir(brief)}/',
        '- Summary: 1-2 lines on what changed.',
        f'- Unverified: {len(brief["unverified"])} item(s) from brief `unverified`.',
    ])


# --- state ------------------------------------------------------------------

def write_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix('.tmp')
    tmp.write_text(json.dumps(data, indent=2) + '\n', encoding='utf-8')
    tmp.replace(path)


def load_state(root):
    path = state_path(root)
    if not path.exists():
        raise ValueError('No workflow in progress. Run `start`.')
    return json.loads(path.read_text(encoding='utf-8'))


def show(root, state):
    phase = state['phase']
    print(f'STEP: {phase.upper()}')
    print(PROMPTS[phase].format(
        brief=brief_path(root), body=body_path(root), root=shlex.quote(str(root)),
        python=shlex.quote(sys.executable), svgcards=shlex.quote(str(SVGCARDS)),
        template_md=REFS / 'template.md', style=REFS / 'style.md',
        design=REFS / 'design.md', examples=REFS / 'examples.md'))
    launcher = f'{shlex.quote(sys.executable)} {shlex.quote(str(Path(__file__).resolve()))}'
    if root != Path.cwd().resolve():
        launcher += f' --root {shlex.quote(str(root))}'
    print(f'\nThen run: {launcher} done')
    print('Do NOT skip ahead or edit the state file.')


def start(root):
    rdir = svgcards.run_dir(root)
    shutil.rmtree(rdir, ignore_errors=True)
    write_json(brief_path(root), SKELETON)
    state = {'phase': ORDER[0]}
    write_json(state_path(root), state)
    return state


def complete(root, state, args):
    phase = state['phase']
    CHECKS[phase](root, state, args)
    if phase == ORDER[-1]:
        message = done_message(root, state)
        shutil.rmtree(svgcards.run_dir(root), ignore_errors=True)
        print(message)
        return
    state['phase'] = ORDER[ORDER.index(phase) + 1]
    write_json(state_path(root), state)
    show(root, state)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--root', type=Path, default=Path.cwd(), help='project root (default: cwd)')
    commands = parser.add_subparsers(dest='command', required=True)
    commands.add_parser('start', help='begin a fresh run (replaces any current one and the brief)')
    commands.add_parser('status', help='show the current step without changing it')
    commands.add_parser('done', help='verify the step and advance')
    args = parser.parse_args()
    root = args.root.resolve()
    try:
        if args.command == 'start':
            show(root, start(root))
        elif args.command == 'status':
            show(root, load_state(root))
        else:
            complete(root, load_state(root), args)
    except (ValueError, OSError, json.JSONDecodeError, KeyError, TypeError, AttributeError) as error:
        print(f'ERROR: {error}', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
