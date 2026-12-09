#!/usr/bin/env python3
"""Render an explainer (brief.json `explainer`) as GitHub-safe SVG cards.

Run from the project root. Python 3.9+; standard library only.

  svgcards.py render   write <assets>/*.svg and body.md in the temp run dir

Each section becomes one SVG (visible in the README) with <title> and <desc>
for screen readers. SVGs carry their own <style>: light + dark palette,
reduced-motion guard.
"""
import argparse
import json
import os
import re
import sys
from pathlib import Path
from xml.sax.saxutils import escape

from svgblocks import (
    b_action, b_callout, b_flow, b_hero, b_part, b_rules, b_steps, b_table, b_terms,
)
from svgtext import Ctx, style, text_w, tspans, wrap  # noqa: F401
from svgvalidate import (
    DARK, DEFAULT_ASSETS, GAP, GENERATED, INNER, LIGHT, PAD, W,  # noqa: F401
    body_path, brief_path, run_dir, validate, validate_brief, validate_start,  # noqa: F401
)


def plain(md):
    """Markdown copy -> plain text for <desc>."""
    return re.sub(r'[*`#>|]', '', md).strip()


def document(title, md, blocks, n_steps=0):
    """blocks: list of fn(ctx, x, y, w, emit) -> height."""
    ctx = Ctx()
    hs = [b(Ctx(), PAD, 0, INNER, False) for b in blocks]
    height = PAD * 2 + sum(hs) + GAP * (len(blocks) - 1)
    cur = PAD
    for b, h in zip(blocks, hs):
        b(ctx, PAD, cur, INNER, True)
        cur += h + GAP
    head = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {height:.0f}" width="100%" '
            f'role="img" aria-labelledby="t d">\n'
            f'<title id="t">{escape(title)}</title>\n<desc id="d">{escape(plain(md))}</desc>\n'
            f'<style>\n{style(n_steps)}\n</style>\n')
    return head + '\n'.join(ctx.out) + '\n</svg>\n'


def md_table(t):
    def cell(s):
        return s.replace('|', '\\|')
    lines = []
    if t.get('title'):
        lines += [f'**{t["title"]}**', '']
    lines.append('| ' + ' | '.join(cell(c) for c in t['columns']) + ' |')
    lines.append('|' + '---|' * len(t['columns']))
    lines += ['| ' + ' | '.join(cell(c) for c in r) + ' |' for r in t['rows']]
    if t.get('note'):
        lines += ['', t['note']]
    return '\n'.join(lines)


def sections(ex):
    """Return list of dicts: name, heading, intro, alt, svg, md.
    `intro` is plain markdown placed under the heading (searchable), not in the SVG."""
    out = []

    tag = (ex.get('tag') or '').strip()
    md = '\n\n'.join(([f'**{tag}**'] if tag else []) + [f'# {ex["title"]}'] + ex['lead'])
    out.append({'name': 'hero', 'heading': None, 'alt': ex['title'], 'md': md,
                'blocks': [lambda c, x, y, w, e: b_hero(c, ex, x, y, w, e)]})

    if ex.get('how') is not None:
        how = ex['how']
        steps = how['steps']
        md_parts = ['`' + ' -> '.join(s['name'] for s in steps) + '`']
        md_parts.append('\n'.join(f'{i}. **{s["name"]}** - {s["body"]}' for i, s in enumerate(steps, 1)))
        blocks = [lambda c, x, y, w, e, steps=steps: b_flow(c, steps, x, y, w, e),
                  lambda c, x, y, w, e, steps=steps: b_steps(c, steps, x, y, w, e)]
        if how.get('key_idea'):
            md_parts.append(f'> {how["key_idea"]}')
            blocks.append(lambda c, x, y, w, e, ki=how['key_idea']: b_callout(c, ki, x, y, w, 'accent', e))
        out.append({'name': 'how', 'heading': 'How it works', 'intro': how.get('intro'),
                    'alt': 'Pipeline: ' + ' -> '.join(s['name'] for s in steps),
                    'md': '\n\n'.join(md_parts), 'blocks': blocks, 'steps': len(steps)})

    if ex.get('terms') is not None:
        md = '\n'.join(f'- **{t["q"]}** {t["a"]}' for t in ex['terms'])
        out.append({'name': 'terms', 'heading': 'Key terms', 'alt': 'Key terms', 'md': md,
                    'blocks': [lambda c, x, y, w, e: b_terms(c, ex, x, y, w, e)]})

    parts = ex['parts']
    for i, p in enumerate(parts['items'], 1):
        badge = (p.get('badge') or '').strip()
        head = f'### {i}. {p["name"]} ({badge})' if badge else f'### {i}. {p["name"]}'
        lines = [head, '', f'Source: `{p["file"]}`']
        if p.get('tools'):
            lines.append('Touches: ' + ', '.join(f'`{t}`' for t in p['tools']))
        lines += ['', f'**What it does.** {p["what"]}', '', f'**Why it matters.** {p["why"]}',
                  '', '**How it works.**', '']
        lines += [f'- {h}' for h in p['how']]
        out.append({'name': f'part-{i}', 'heading': 'The parts' if i == 1 else None,
                    'intro': parts.get('intro') if i == 1 else None,
                    'alt': f'{i}. {p["name"]}', 'md': '\n'.join(lines),
                    'blocks': [lambda c, x, y, w, e, p=p, i=i: b_part(c, p, i, x, y, w, e)]})

    if ex.get('output'):
        o = ex['output']
        out.append({'name': 'output', 'heading': o.get('heading') or 'What you get', 'intro': o.get('intro'),
                    'alt': o.get('heading') or 'What you get', 'md': md_table(o),
                    'blocks': [lambda c, x, y, w, e: b_table(c, o, x, y, w, e)]})

    if ex.get('reference'):
        ref = ex['reference']
        for i, t in enumerate(ref['tables'], 1):
            out.append({'name': f'reference-{i}', 'heading': 'Quick reference' if i == 1 else None,
                        'intro': ref.get('intro') if i == 1 else None, 'alt': t['title'], 'md': md_table(t),
                        'blocks': [lambda c, x, y, w, e, t=t: b_table(c, t, x, y, w, e)]})

    if ex.get('principles'):
        pr = ex['principles']
        md_parts = ['\n'.join(f'- **{r["name"]}** (`{r["tag"]}`): {r["body"]}' for r in pr['items'])]
        blocks = [lambda c, x, y, w, e: b_rules(c, pr['items'], x, y, w, e)]
        if pr.get('closing'):
            md_parts.append(f'> {pr["closing"]}')
            blocks.append(lambda c, x, y, w, e: b_callout(c, pr['closing'], x, y, w, 'teal', e))
        out.append({'name': 'principles', 'heading': 'Design principles', 'intro': pr.get('intro'),
                    'alt': 'Design principles', 'md': '\n\n'.join(md_parts), 'blocks': blocks})

    for s in out:
        s['svg'] = document(s['alt'], s['md'], s.pop('blocks'), s.pop('steps', 0))
    return out


START = (  # (svg name, brief key, card title, bar tone)
    ('start-install', 'install', 'Install', 'accent'),
    ('start-use', 'first_use', 'First run', 'teal'),
    ('start-uninstall', 'removal', 'Uninstall', 'neutral'),
)


def untested(brief, key, cmd):
    marks = {str(u).strip() for u in brief.get('unverified') or []}
    return key in marks or cmd.strip() in marks


def start_sections(brief):
    """Getting started: one compact SVG card per command + the command as a markdown fence."""
    out, n = [], 0
    for name, key, title, tone in START:
        f = brief.get(key) or {}
        cmd = f.get('command') or ''
        if f.get('na') or not cmd.strip():
            continue
        n += 1
        pills = []
        if f.get('prereq'):
            pills.append((f['prereq'], 'neutral'))
        if untested(brief, key, cmd):
            pills.append(('untested', 'amber'))
        note = f.get('note') or ''
        md = '\n\n'.join([f'{n}. {title}'] + ([note] if note else []) + [cmd])
        def blk(c, x, y, w, e, n=n, title=title, note=note, pills=pills, tone=tone):
            return b_action(c, n, title, note, pills, tone, x, y, w, e)
        fences = [fence(cmd, f.get('lang') or 'bash')]
        if key == 'first_use' and (f.get('expected') or '').strip():
            fences.append(fence(f['expected'], 'text'))
        out.append({'name': name, 'alt': f'{n}. {title}', 'svg': document(f'{n}. {title}', md, [blk]),
                    'fences': fences})
    return out


def fence(code, lang):
    ticks = '```'
    while ticks in code:
        ticks += '`'
    return f'{ticks}{lang}\n{code.rstrip()}\n{ticks}'


def slug(heading):
    return re.sub(r'[^a-z0-9 -]', '', heading.lower()).strip().replace(' ', '-')


def assets_dir(brief):
    return brief.get('assets') or DEFAULT_ASSETS


def img_tag(src, alt):
    """Non-clickable image: GitHub wraps a bare <img> in a link to the raw file
    unless it already sits inside an <a>; an href-less <a> is inert."""
    return f'<a><img src="{escape(src, {chr(34): "&quot;"})}" alt="{escape(alt, {chr(34): "&quot;"})}" width="100%"></a>'


def body(brief, secs, start=None):
    target_dir = Path(brief.get('target') or 'README.md').parent
    rel = Path(os.path.relpath(Path(assets_dir(brief)), target_dir or Path('.'))).as_posix()
    start = start_sections(brief) if start is None else start
    heads = [s['heading'] for s in secs if s['heading']] + ['Getting started']
    nav = ' - '.join(f'[{h}](#{slug(h)})' for h in heads)
    out = []
    for s in secs:
        if s['heading']:
            out += [f'## {s["heading"]}', '']
        if s.get('intro'):
            out += [s['intro'], '']
        out += [img_tag(f'{rel}/{s["name"]}.svg', s['alt']), '']
        if s['name'] == 'hero':
            out += ['<p align="center">', '', nav, '', '</p>', '']
    out += ['## Getting started', '']
    for s in start:
        out += [img_tag(f'{rel}/{s["name"]}.svg', s['alt']), '']
        for f in s['fences']:
            out += [f, '']
    return '\n'.join(out).rstrip() + '\n'


def expected(root, brief):
    """Map of path -> content that `render` writes."""
    secs = sections(brief['explainer'])
    start = start_sections(brief)
    files = {root / assets_dir(brief) / f'{s["name"]}.svg': s['svg'] for s in secs + start}
    files[body_path(root)] = body(brief, secs, start)
    return files


def render(root, brief):
    errors = validate_brief(brief)
    if errors:
        raise ValueError('\n  - '.join(['explainer invalid:'] + errors))
    files = expected(root, brief)
    out_dir = root / assets_dir(brief)
    out_dir.mkdir(parents=True, exist_ok=True)
    for old in out_dir.iterdir():
        if GENERATED.match(old.name) and old not in files:
            old.unlink()
    for path, content in files.items():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding='utf-8')
    return sorted(files)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--root', type=Path, default=Path.cwd(), help='project root (default: cwd)')
    parser.add_argument('command', choices=['render'])
    args = parser.parse_args()
    root = args.root.resolve()
    try:
        brief = json.loads(brief_path(root).read_text(encoding='utf-8'))
        for path in render(root, brief):
            try:
                print(path.relative_to(root))
            except ValueError:
                print(path)
    except (ValueError, OSError, json.JSONDecodeError, KeyError, TypeError) as error:
        print(f'ERROR: {error}', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
