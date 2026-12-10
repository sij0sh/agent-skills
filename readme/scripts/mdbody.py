"""Brief -> README body (markdown) + the SVGs it references.

Hybrid rule: anything a reader might copy or Ctrl+F is markdown (lead, steps,
terms, parts, tables, principles, commands). SVG is only chrome (hero, divider)
and pictures (the how-it-works flow, `visuals[]` recipes, agent-authored files).

Images are emitted as <picture><img></picture>: GitHub leaves those unlinked,
while a bare <img> or an href-less <a><img></a> gets wrapped in a link to the
raw file (checked against the GitHub /markdown API).
"""
import os
import re
from pathlib import Path
from xml.sax.saxutils import escape

import svgrecipes
from svgvalidate import (  # noqa: F401
    DEFAULT_ASSETS, GENERATED_MARK, LEGACY, body_path, brief_path, run_dir, validate, validate_brief,
)

Q = {'"': '&quot;'}


def img_tag(src, alt):
    return f'<picture><img src="{escape(src, Q)}" alt="{escape(alt, Q)}" width="100%"></picture>'


def slug(heading):
    return re.sub(r'[^a-z0-9 -]', '', heading.lower()).strip().replace(' ', '-')


def fence(code, lang):
    ticks = '```'
    while ticks in code:
        ticks += '`'
    return f'{ticks}{lang}\n{code.rstrip()}\n{ticks}'


def alert(kind, text):
    return f'> [!{kind}]\n> {text}'


def md_table(t, title_level=None):
    def cell(s):
        return s.replace('|', '\\|')
    lines = []
    if t.get('title') and title_level:
        lines += [f'{"#" * title_level} {t["title"]}', '']
    lines.append('| ' + ' | '.join(cell(c) for c in t['columns']) + ' |')
    lines.append('|' + '---|' * len(t['columns']))
    lines += ['| ' + ' | '.join(cell(c) for c in r) + ' |' for r in t['rows']]
    if t.get('note'):
        lines += ['', t['note']]
    return '\n'.join(lines)


def assets_dir(brief):
    return brief.get('assets') or DEFAULT_ASSETS


def untested(brief, key, cmd):
    marks = {str(u).strip() for u in brief.get('unverified') or []}
    return key in marks or cmd.strip() in marks


# --- sections -----------------------------------------------------------------
# Each section, in output order: heading (## or None), intro, img (built-in svg
# name, alt), head, the slot's visuals, md.

def sections(ex):
    out = [{'slot': 'hero', 'heading': None, 'img': ('hero', ex['title']),
            'head': '\n\n'.join(ex['lead']), 'md': ''}]

    if ex.get('how') is not None:
        how, steps = ex['how'], ex['how']['steps']
        md = ['\n'.join(f'{i}. **{s["name"]}** - {s["body"]}' for i, s in enumerate(steps, 1))]
        if how.get('key_idea'):
            md.append(alert('TIP', how['key_idea']))
        out.append({'slot': 'how', 'heading': 'How it works', 'intro': how.get('intro'),
                    'img': ('flow', 'Pipeline: ' + ' -> '.join(s['name'] for s in steps)),
                    'md': '\n\n'.join(md)})

    if ex.get('terms') is not None:
        out.append({'slot': 'terms', 'heading': 'Key terms',
                    'md': '\n'.join(f'- **{t["q"]}**: {t["a"]}' for t in ex['terms'])})

    parts = ex['parts']
    out.append({'slot': 'parts', 'heading': 'The parts', 'intro': parts.get('intro'), 'md': ''})
    for i, p in enumerate(parts['items'], 1):
        badge = (p.get('badge') or '').strip()
        meta = f'Source: `{p["file"]}`'
        if p.get('tools'):
            meta += ' | Touches: ' + ', '.join(f'`{t}`' for t in p['tools'])
        head = [f'### {i}. {p["name"]}' + (f' ({badge})' if badge else ''), '', meta]
        md = [f'**What it does.** {p["what"]}', '', f'**Why it matters.** {p["why"]}', '',
              '**How it works.**', ''] + [f'- {h}' for h in p['how']]
        out.append({'slot': f'part-{i}', 'heading': None, 'head': '\n'.join(head), 'md': '\n'.join(md)})

    if ex.get('output'):
        o = ex['output']
        out.append({'slot': 'output', 'heading': o.get('heading') or 'What you get',
                    'intro': o.get('intro'), 'md': md_table(o, 3 if o.get('title') else None)})

    if ex.get('reference'):
        ref = ex['reference']
        out.append({'slot': 'reference', 'heading': 'Quick reference', 'intro': ref.get('intro'),
                    'md': '\n\n'.join(md_table(t, 3) for t in ref['tables'])})

    if ex.get('principles'):
        pr = ex['principles']
        md = ['\n'.join(f'- **{r["name"]}** (`{r["tag"]}`): {r["body"]}' for r in pr['items'])]
        if pr.get('closing'):
            md.append(alert('NOTE', pr['closing']))
        out.append({'slot': 'principles', 'heading': 'Design principles', 'intro': pr.get('intro'),
                    'md': '\n\n'.join(md)})
    return out


START = (('install', 'Install'), ('first_use', 'First run'), ('removal', 'Uninstall'))


def start_md(brief):
    """`## Getting started` body: numbered ### steps, prereq, untested alert, copyable fences."""
    out, n = [], 0
    for key, title in START:
        f = brief.get(key) or {}
        cmd = f.get('command') or ''
        if f.get('na') or not cmd.strip():
            continue
        n += 1
        out += [f'### {n}. {title}', '']
        if f.get('prereq'):
            out += [f'**Requires:** {f["prereq"]}', '']
        if f.get('note'):
            out += [f['note'], '']
        if untested(brief, key, cmd):
            out += [alert('WARNING', 'Untested: this command was not run while writing this README.'), '']
        out += [fence(cmd, f.get('lang') or 'bash'), '']
        if key == 'first_use' and (f.get('expected') or '').strip():
            out += [fence(f['expected'], 'text'), '']
    return '\n'.join(out).rstrip()


# --- body + files ---------------------------------------------------------------

def body(brief, secs=None):
    secs = sections(brief['explainer']) if secs is None else secs
    target_dir = Path(brief.get('target') or 'README.md').parent
    rel = Path(os.path.relpath(Path(assets_dir(brief)), target_dir or Path('.'))).as_posix()
    by_slot = {}
    for v in brief.get('visuals') or []:
        by_slot.setdefault(v['after'], []).append(img_tag(f'{rel}/{v["name"]}.svg', v['alt']))
    dividers = bool((brief.get('chrome') or {}).get('dividers'))
    heads = [s['heading'] for s in secs if s['heading']] + ['Getting started']
    nav = ' - '.join(f'[{h}](#{slug(h)})' for h in heads)

    out = []

    def heading(text):
        if dividers:
            out.extend([f'<picture><img src="{rel}/divider.svg" alt="" width="100%"></picture>', ''])
        out.extend([f'## {text}', ''])

    for s in secs:
        if s['heading']:
            heading(s['heading'])
        if s.get('intro'):
            out += [s['intro'], '']
        if s.get('img'):
            out += [img_tag(f'{rel}/{s["img"][0]}.svg', s['img'][1]), '']
        if s.get('head'):
            out += [s['head'], '']
        for tag in by_slot.get(s['slot'], []):
            out += [tag, '']
        if s['md']:
            out += [s['md'], '']
        if s['slot'] == 'hero':
            out += ['<p align="center">', '', nav, '', '</p>', '']
    heading('Getting started')
    for tag in by_slot.get('start', []):
        out += [tag, '']
    out += [start_md(brief)]
    return '\n'.join(out).rstrip() + '\n'


def svgs(brief):
    """name -> svg text for every file render owns (chrome + recipe visuals)."""
    ex = brief['explainer']
    files = {'hero': svgrecipes.hero(ex)}
    if ex.get('how') is not None:
        steps = [s['name'] for s in ex['how']['steps']]
        files['flow'] = svgrecipes.flow({'steps': steps}, 'Pipeline: ' + ' -> '.join(steps))
    if (brief.get('chrome') or {}).get('dividers'):
        files['divider'] = svgrecipes.divider()
    for v in brief.get('visuals') or []:
        if v['kind'] != 'file':
            files[v['name']] = svgrecipes.RECIPES[v['kind']](v['spec'], v['alt'])
    return {k: f'{GENERATED_MARK}\n{v}' for k, v in files.items()}


def expected(root, brief):
    """Map of path -> content that `render` writes."""
    out_dir = root / assets_dir(brief)
    files = {out_dir / f'{k}.svg': v for k, v in svgs(brief).items()}
    files[body_path(root)] = body(brief)
    return files


def render(root, brief):
    errors = validate_brief(brief)
    if errors:
        raise ValueError('\n  - '.join(['brief invalid:'] + errors))
    files = expected(root, brief)
    out_dir = root / assets_dir(brief)
    out_dir.mkdir(parents=True, exist_ok=True)
    for old in out_dir.glob('*.svg'):
        if old in files:
            continue
        mine = old.read_text(encoding='utf-8', errors='replace').startswith(GENERATED_MARK)
        if mine or LEGACY.match(old.name):
            old.unlink()
    for path, content in files.items():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding='utf-8')
    return sorted(files)
