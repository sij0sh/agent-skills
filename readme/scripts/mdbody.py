"""Brief -> 7-dimension README body (markdown) + opening hero.svg.

Images render inside <picture> so GitHub leaves them unlinked and supports
native dark/light switching via <source media="(prefers-color-scheme: dark)">.
"""
import os
from pathlib import Path
from xml.sax.saxutils import escape

import hero_svg
from schema import (  # noqa: F401
    DEFAULT_ASSETS, GENERATED_MARK, LEGACY, body_path, brief_path, filled, run_dir, validate_brief,
)

Q = {'"': '&quot;'}


def _rel(target_dir, path_str):
    return Path(os.path.relpath(Path(path_str), target_dir or Path('.'))).as_posix()


def img_tag(src, alt, dark_src=''):
    esc_alt = escape(alt, Q)
    if dark_src:
        return (
            '<picture>\n'
            f'  <source media="(prefers-color-scheme: dark)" srcset="{escape(dark_src, Q)}">\n'
            f'  <img src="{escape(src, Q)}" alt="{esc_alt}" width="100%">\n'
            '</picture>'
        )
    return f'<picture><img src="{escape(src, Q)}" alt="{esc_alt}" width="100%"></picture>'


def fence(code, lang):
    ticks = '```'
    while ticks in code:
        ticks += '`'
    return f'{ticks}{lang}\n{code.rstrip()}\n{ticks}'


def untested_alert(msg='Untested: this command was not run while writing this README.'):
    return f'> [!WARNING]\n> {msg}'


def is_unverified(brief, key, cmd=''):
    marks = {str(u).strip() for u in brief.get('unverified') or []}
    return key in marks or (cmd.strip() != '' and cmd.strip() in marks)


def md_table(t, titled=False):
    def cell(s):
        return s.replace('|', '\\|')
    lines = []
    if titled and filled(t.get('title')):
        lines += [f'### {t["title"]}', '']
    lines.append('| ' + ' | '.join(cell(c) for c in t['columns']) + ' |')
    lines.append('|' + '---|' * len(t['columns']))
    lines += ['| ' + ' | '.join(cell(c) for c in r) + ' |' for r in t['rows']]
    if filled(t.get('note')):
        lines += ['', t['note']]
    return '\n'.join(lines)


def details_block(summary, inner_md):
    return f'<details>\n<summary>{summary}</summary>\n\n{inner_md.strip()}\n\n</details>'


def assets_dir(brief):
    return brief.get('assets') or DEFAULT_ASSETS


def _proof_md(brief, target_dir):
    proof = brief.get('proof')
    if not proof:
        return []
    out = []
    if proof['kind'] == 'image':
        src = _rel(target_dir, proof['file'])
        dark = _rel(target_dir, proof['dark_file']) if filled(proof.get('dark_file')) else ''
        out.append(img_tag(src, proof['alt'], dark))
    else:
        if is_unverified(brief, 'proof', proof['command']):
            out.append(untested_alert('Untested: this output was not captured from a live run while writing this README.'))
        block = f'$ {proof["command"].strip()}\n\n{proof["output"].rstrip()}'
        out.append(fence(block, 'text'))
    if filled(proof.get('caption')):
        out.append(f'*{proof["caption"].strip()}*')
    return out


def _start_md(brief):
    start = brief['start']
    out = ['## Quick start']
    if filled(start.get('prereq')):
        out.append(f'**Requires:** {start["prereq"].strip()}')

    inst = start['install']
    if not filled(inst.get('na')):
        out.append('### Install')
        if filled(inst.get('note')):
            out.append(inst['note'].strip())
        if is_unverified(brief, 'install', inst['command']):
            out.append(untested_alert())
        out.append(fence(inst['command'], inst.get('lang') or 'bash'))

    fu = start['first_use']
    out.append('### First run')
    if filled(fu.get('note')):
        out.append(fu['note'].strip())
    if is_unverified(brief, 'first_use', fu['command']):
        out.append(untested_alert())
    out.append(fence(fu['command'], fu.get('lang') or 'bash'))
    out.append(fence(fu['expected'], 'text'))

    rem = start['removal']
    if not filled(rem.get('na')):
        inner = []
        if filled(rem.get('note')):
            inner.append(rem['note'].strip())
        if is_unverified(brief, 'removal', rem['command']):
            inner.append(untested_alert())
        inner.append(fence(rem['command'], rem.get('lang') or 'bash'))
        out.append(details_block('Uninstall', '\n\n'.join(inner)))
    return out


def body(brief):
    target_dir = Path(brief.get('target') or 'README.md').parent
    rel_assets = _rel(target_dir, assets_dir(brief))
    out = [img_tag(f'{rel_assets}/hero.svg', brief['project'])]

    badges = brief.get('badges') or []
    if badges:
        parts = []
        for b in badges:
            img = f'![{b["label"]}]({b["img"]})'
            parts.append(f'[{img}]({b["href"]})' if filled(b.get('href')) else img)
        out.append(' '.join(parts))

    out.append(brief['pitch'].strip())
    out.extend(_proof_md(brief, target_dir))

    # Why <project> (problem + value, trade-offs, alternatives)
    pos = brief['positioning']
    out.append(f'## Why {brief["project"]}')
    out.append(f'{pos["problem"].strip()} {pos["value"].strip()}')
    out.append('**Trade-offs**\n\n' + '\n'.join(f'- {t.strip()}' for t in pos['trade_offs']))
    out.append('**Alternatives**\n\n' + '\n'.join(
        f'- **{a["name"].strip()}** - {a["choose_if"].strip()}' for a in pos['alternatives']
    ))

    # Quick start
    out.extend(_start_md(brief))

    # Reference + collapsible secondary setup
    refs = brief.get('reference') or []
    more = brief.get('more') or []
    if refs or more:
        out.append('## Reference')
        titled = len(refs) > 1 or any(filled(t.get('title')) for t in refs)
        for t in refs:
            out.append(md_table(t, titled=titled))
        for m in more:
            out.append(details_block(m['summary'].strip(), m['markdown']))

    # Troubleshooting
    tr = brief.get('troubleshooting') or []
    if tr:
        out.append('## Troubleshooting')
        out.append('\n'.join(f'- **{item["symptom"].strip()}:** {item["fix"].strip()}' for item in tr))

    # Status & docs
    links = brief.get('links') or []
    if filled(brief.get('status')) or links:
        out.append('## Status & docs')
        if filled(brief.get('status')):
            out.append(brief['status'].strip())
        if links:
            out.append('\n'.join(f'- [{lk["label"].strip()}]({lk["path"].strip()})' for lk in links))

    if filled(brief.get('footer')):
        out.append(f'<sub>{brief["footer"].strip()}</sub>')
    return '\n\n'.join(out).rstrip() + '\n'


def expected(root, brief):
    out_dir = root / assets_dir(brief)
    svg = f'{GENERATED_MARK}\n{hero_svg.hero(brief["project"], brief.get("tag", ""), brief.get("tagline", ""))}'
    return {out_dir / 'hero.svg': svg, body_path(root): body(brief)}


def render(root, brief):
    errors = validate_brief(brief, root)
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
