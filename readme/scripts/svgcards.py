#!/usr/bin/env python3
"""Render an explainer (brief.json `explainer`) as GitHub-safe SVG cards.

Run from the project root. Python 3.9+; standard library only.

  svgcards.py render   write <assets>/*.svg and body.md in the temp run dir

Each section becomes one SVG (visible in the README) with <title> and <desc>
for screen readers. SVGs carry their own <style>: light + dark palette,
reduced-motion guard.
"""
import argparse
import hashlib
import json
import os
import re
import sys
import tempfile
from pathlib import Path
from xml.sax.saxutils import escape

DEFAULT_ASSETS = 'docs/assets/readme'
GENERATED = re.compile(
    r'^(hero|how|terms|part-\d+|output|reference-\d+|principles|start-(install|use|uninstall))\.svg$')


def run_dir(root):
    key = hashlib.sha256(str(Path(root).resolve()).encode('utf-8')).hexdigest()[:12]
    return Path(tempfile.gettempdir()) / f'readme-skill-{key}'


def brief_path(root):
    return run_dir(root) / 'brief.json'


def body_path(root):
    return run_dir(root) / 'body.md'

W = 880          # viewBox width
PAD = 2          # keeps 1px card strokes from clipping; no outer frame
GAP = 16         # gap between blocks
INNER = W - 2 * PAD

SANS = "-apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, 'Helvetica Neue', Arial, sans-serif"
MONO = "ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace"

LIGHT = {
    'surface': '#ffffff', 'inset': '#f0f2f6', 'border': '#e5e7eb',
    'ink': '#111827', 'muted': '#4b5563',
    'accent': '#1d4ed8', 'accent-soft': '#eff6ff', 'accent-border': '#dbe7fe',
    'teal': '#0f766e', 'teal-soft': '#f0fdfa', 'teal-border': '#ccfbf1',
    'amber': '#b45309', 'amber-soft': '#fffbeb', 'amber-border': '#fde68a',
    'on-accent': '#ffffff',
}
DARK = {
    'surface': '#161b22', 'inset': '#1f2630', 'border': '#30363d',
    'ink': '#e6edf3', 'muted': '#9ba5b1',
    'accent': '#6ea8fe', 'accent-soft': '#152238', 'accent-border': '#1f3a68',
    'teal': '#2dd4bf', 'teal-soft': '#0f2a28', 'teal-border': '#134e48',
    'amber': '#f0b45a', 'amber-soft': '#2b2112', 'amber-border': '#5c4214',
    'on-accent': '#0d1117',
}

# --- limits -----------------------------------------------------------------
# Caps keep cards readable at README width. Chars, not words.
LIMITS = {
    'title': 90, 'tag': 40, 'lead': 240, 'lead_items': 2,
    'term_q': 40, 'term_a': 180, 'terms': (2, 8),
    'intro': 180, 'step_name': 16, 'step_body': 200, 'steps': (2, 6), 'callout': 200,
    'part_name': 48, 'file': 48, 'tools': 8, 'tool': 40, 'what': 220, 'how_item': 140,
    'how_items': (1, 4), 'why': 220, 'parts': (1, 12),
    'heading': 60, 'cols': (2, 5), 'rows': (1, 14), 'cell': 240, 'note': 320, 'tables': (1, 4),
    'rule_tag': 30, 'rule_name': 48, 'rule_body': 200, 'rules': (2, 12), 'footer': 400,
    'start_note': 200, 'prereq': 40, 'lang': 20,
}
START_KEYS = ('install', 'first_use', 'removal')
LANG = re.compile(r'^[a-z0-9+#-]*$')


def _ascii(errors, where, value):
    bad = sorted({c for c in value if ord(c) > 127})
    if bad:
        errors.append(f'{where}: non-ASCII {"".join(bad)}')


def _text(errors, obj, key, where, cap, required=True):
    value = obj.get(key) if isinstance(obj, dict) else None
    if not isinstance(value, str) or not value.strip():
        if required:
            errors.append(f'{where}.{key} is empty.')
        return
    if len(value) > cap:
        errors.append(f'{where}.{key} is {len(value)} chars > {cap}.')
    _ascii(errors, f'{where}.{key}', value)


def _count(errors, items, where, bounds):
    lo, hi = bounds
    n = len(items) if isinstance(items, list) else 0
    if not lo <= n <= hi:
        errors.append(f'{where} needs {lo}-{hi} items (has {n}).')
    return items if isinstance(items, list) else []


def _table(errors, t, where):
    if not isinstance(t, dict):
        errors.append(f'{where} must be an object.')
        return
    cols = _count(errors, t.get('columns'), f'{where}.columns', LIMITS['cols'])
    for i, c in enumerate(cols):
        _text(errors, {'c': c}, 'c', f'{where}.columns[{i}]', LIMITS['cell'])
    rows = _count(errors, t.get('rows'), f'{where}.rows', LIMITS['rows'])
    for r, row in enumerate(rows):
        if not isinstance(row, list) or len(row) != len(cols):
            errors.append(f'{where}.rows[{r}] needs {len(cols)} cells.')
            continue
        for c, cell in enumerate(row):
            if not isinstance(cell, str):
                errors.append(f'{where}.rows[{r}][{c}] must be a string.')
            elif len(cell) > LIMITS['cell']:
                errors.append(f'{where}.rows[{r}][{c}] is {len(cell)} chars > {LIMITS["cell"]}.')
            else:
                _ascii(errors, f'{where}.rows[{r}][{c}]', cell)
    _text(errors, t, 'title', where, LIMITS['heading'], required=False)
    _text(errors, t, 'note', where, LIMITS['note'], required=False)


def validate(ex):
    """Return a list of problems with the explainer spec (empty = ok)."""
    errors = []
    if not isinstance(ex, dict):
        return ['`explainer` must be an object.']
    _text(errors, ex, 'title', 'explainer', LIMITS['title'])
    _text(errors, ex, 'tag', 'explainer', LIMITS['tag'], required=False)
    lead = ex.get('lead')
    _count(errors, lead, 'explainer.lead', (1, LIMITS['lead_items']))
    for i, p in enumerate(lead if isinstance(lead, list) else []):
        _text(errors, {'p': p}, 'p', f'explainer.lead[{i}]', LIMITS['lead'])
    for i, t in enumerate(_count(errors, ex.get('terms'), 'explainer.terms', LIMITS['terms'])):
        _text(errors, t, 'q', f'explainer.terms[{i}]', LIMITS['term_q'])
        _text(errors, t, 'a', f'explainer.terms[{i}]', LIMITS['term_a'])

    how = ex.get('how') or {}
    _text(errors, how, 'intro', 'explainer.how', LIMITS['intro'], required=False)
    _text(errors, how, 'key_idea', 'explainer.how', LIMITS['callout'], required=False)
    for i, s in enumerate(_count(errors, how.get('steps'), 'explainer.how.steps', LIMITS['steps'])):
        _text(errors, s, 'name', f'explainer.how.steps[{i}]', LIMITS['step_name'])
        _text(errors, s, 'body', f'explainer.how.steps[{i}]', LIMITS['step_body'])

    parts = ex.get('parts') or {}
    _text(errors, parts, 'intro', 'explainer.parts', LIMITS['intro'], required=False)
    for i, p in enumerate(_count(errors, parts.get('items'), 'explainer.parts.items', LIMITS['parts'])):
        w = f'explainer.parts.items[{i}]'
        _text(errors, p, 'name', w, LIMITS['part_name'])
        _text(errors, p, 'file', w, LIMITS['file'])
        _text(errors, p, 'what', w, LIMITS['what'])
        _text(errors, p, 'why', w, LIMITS['why'])
        tools = p.get('tools', []) if isinstance(p, dict) else []
        if not isinstance(tools, list) or len(tools) > LIMITS['tools']:
            errors.append(f'{w}.tools needs 0-{LIMITS["tools"]} items.')
            tools = []
        for j, t in enumerate(tools):
            _text(errors, {'t': t}, 't', f'{w}.tools[{j}]', LIMITS['tool'])
        for j, h in enumerate(_count(errors, p.get('how') if isinstance(p, dict) else None,
                                     f'{w}.how', LIMITS['how_items'])):
            _text(errors, {'h': h}, 'h', f'{w}.how[{j}]', LIMITS['how_item'])

    if ex.get('output') is not None:
        out = ex['output']
        _table(errors, out, 'explainer.output')
        if isinstance(out, dict):
            _text(errors, out, 'heading', 'explainer.output', LIMITS['heading'], required=False)
            _text(errors, out, 'intro', 'explainer.output', LIMITS['intro'], required=False)
    if ex.get('reference') is not None:
        ref = ex['reference'] if isinstance(ex['reference'], dict) else {}
        _text(errors, ref, 'intro', 'explainer.reference', LIMITS['intro'], required=False)
        for i, t in enumerate(_count(errors, ref.get('tables'), 'explainer.reference.tables', LIMITS['tables'])):
            _table(errors, t, f'explainer.reference.tables[{i}]')
            _text(errors, t if isinstance(t, dict) else {}, 'title',
                  f'explainer.reference.tables[{i}]', LIMITS['heading'])
    if ex.get('principles') is not None:
        pr = ex['principles'] if isinstance(ex['principles'], dict) else {}
        _text(errors, pr, 'intro', 'explainer.principles', LIMITS['intro'], required=False)
        _text(errors, pr, 'closing', 'explainer.principles', LIMITS['callout'], required=False)
        for i, r in enumerate(_count(errors, pr.get('items'), 'explainer.principles.items', LIMITS['rules'])):
            w = f'explainer.principles.items[{i}]'
            _text(errors, r, 'tag', w, LIMITS['rule_tag'])
            _text(errors, r, 'name', w, LIMITS['rule_name'])
            _text(errors, r, 'body', w, LIMITS['rule_body'])
    _text(errors, ex, 'footer', 'explainer', LIMITS['footer'], required=False)
    return errors


def validate_start(brief):
    """Problems with the optional Getting started fields (note, prereq, lang)."""
    errors = []
    for key in START_KEYS:
        f = brief.get(key) or {}
        if not isinstance(f, dict):
            errors.append(f'`{key}` must be an object.')
            continue
        _text(errors, f, 'note', key, LIMITS['start_note'], required=False)
        _text(errors, f, 'prereq', key, LIMITS['prereq'], required=False)
        lang = f.get('lang') or ''
        if not isinstance(lang, str) or len(lang) > LIMITS['lang'] or not LANG.match(lang):
            errors.append(f'{key}.lang must be a short lowercase fence language (e.g. bash).')
    return errors


def validate_brief(brief):
    return validate(brief.get('explainer')) + validate_start(brief)


# --- text measuring + inline markup ----------------------------------------

NARROW = set("il.,:;'|!`")
SEMI = set('fjrt()[]-/ ')
WIDE = set('mwMW@')


def char_w(ch, size, style):
    if style == 'c':
        return size * 0.61
    if ch in NARROW:
        f = 0.28
    elif ch in SEMI:
        f = 0.36
    elif ch in WIDE:
        f = 0.85
    elif ch.isupper() or ch.isdigit():
        f = 0.66 if ch.isupper() else 0.56
    else:
        f = 0.53
    return size * f * (1.07 if style == 'b' else 1.0)


def text_w(text, size, style='', spacing=0.0):
    return sum(char_w(c, size, style) + spacing * size for c in text)


INLINE = re.compile(r'(\*\*[^*]+\*\*|`[^`]+`)')


def runs(text):
    """Split inline markdown into (text, style); style '' | 'b' | 'c'."""
    out = []
    for piece in INLINE.split(text):
        if not piece:
            continue
        if piece.startswith('**') and piece.endswith('**'):
            out.append((piece[2:-2], 'b'))
        elif piece.startswith('`') and piece.endswith('`'):
            out.append((piece[1:-1], 'c'))
        else:
            out.append((piece, ''))
    return out


def words(text, base=''):
    """Inline markdown -> list of (word, style, glued); glued = no space before."""
    out, prev_space = [], True
    for chunk, style in runs(text):
        style = style or base
        for i, w in enumerate(chunk.split(' ')):
            if w == '':
                continue
            glued = i == 0 and not prev_space and bool(out)
            out.append((w, style, glued))
        prev_space = chunk.endswith(' ')
    return out


def wrap(text, width, size, base=''):
    """Greedy word-wrap. Returns list of lines; a line is a list of (word, style, glued)."""
    lines, line, used = [], [], 0.0
    space = char_w(' ', size, '')
    for w, style, glued in words(text, base):
        ww = text_w(w, size, style)
        extra = ww if not line else ww + (0 if glued else space)
        if line and used + extra > width:
            lines.append(line)
            line, used = [(w, style, True)], ww
        else:
            line.append((w, style, glued))
            used += extra
    if line:
        lines.append(line)
    return lines or [[]]


def tspans(line):
    segs = []  # [style, text]
    for w, style, glued in line:
        sep = '' if (glued or not segs) else ' '
        if segs and segs[-1][0] == style:
            segs[-1][1] += sep + w
        elif sep and segs and segs[-1][0] == '':
            segs[-1][1] += sep
            segs.append([style, w])
        elif sep and style == '':
            segs.append([style, sep + w])
        else:
            if sep and segs:
                segs[-1][1] += sep
            segs.append([style, w])
    html = []
    for style, t in segs:
        t = escape(t)
        html.append(f'<tspan class="{style}">{t}</tspan>' if style else t)
    return ''.join(html)


# --- svg primitives ----------------------------------------------------------

class Ctx:
    """Collects svg fragments plus unique ids for one document."""
    def __init__(self):
        self.out = []
        self.defs = []
        self.n = 0

    def uid(self, prefix):
        self.n += 1
        return f'{prefix}{self.n}'

    def add(self, s):
        self.out.append(s)


def para(ctx, text, x, y, width, size, cls='t', base='', lh=1.5, emit=True):
    """Wrapped paragraph; returns height. y = top of the block."""
    lines = wrap(text, width, size, base)
    step = size * lh
    if emit:
        for i, line in enumerate(lines):
            by = y + size * 1.05 + i * step
            ctx.add(f'<text x="{x:.1f}" y="{by:.1f}" class="{cls}" font-size="{size}">{tspans(line)}</text>')
    return len(lines) * step


def rect(ctx, x, y, w, h, cls, rx=12):
    ctx.add(f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" rx="{rx}" class="{cls}"/>')


def pill(ctx, text, x, y, size, tone, mono=True, upper=False, emit=True):
    """Pill at (x, y top). Returns (width, height)."""
    label = text.upper() if upper else text
    spacing = 0.05 if upper else 0
    tw = text_w(label, size, 'c' if mono else 'b', spacing)
    w, h = tw + 20, size + 12
    if emit:
        rect(ctx, x, y, w, h, f'pill-{tone}', rx=h / 2)
        fam = ' mono' if mono else ''
        ls = ' up' if upper else ''
        ctx.add(f'<text x="{x + 10:.1f}" y="{y + size + 3.5:.1f}" class="pt-{tone}{fam}{ls}" '
                f'font-size="{size}">{escape(label)}</text>')
    return w, h


def left_bar(ctx, x, y, w, h, tone, top=False, rx=12):
    """Coloured accent edge clipped to a rounded card (rx must match the card)."""
    cid = ctx.uid('clip')
    ctx.add(f'<defs><clipPath id="{cid}"><rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" rx="{rx}"/></clipPath></defs>')
    if top:
        ctx.add(f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="5" class="bar-{tone}" clip-path="url(#{cid})"/>')
    else:
        ctx.add(f'<rect x="{x:.1f}" y="{y:.1f}" width="4" height="{h:.1f}" class="bar-{tone}" clip-path="url(#{cid})"/>')


# --- blocks: each returns height; emit=False only measures ---------------------

def b_hero(ctx, ex, x, y, w, emit=True):
    p = 28
    inner = w - 2 * p
    cur = y + p + 4
    tag = (ex.get('tag') or '').strip()
    if tag:
        _, ph = pill(Ctx(), tag, 0, 0, 11, 'accent', mono=False, upper=True, emit=False)
        cur += ph + 12
    title_y = cur
    title_h = para(ctx, ex['title'], x + p, cur, inner, 30, 't h1', base='b', lh=1.2, emit=False)
    cur += title_h + 14
    leads = []
    for text in ex['lead']:
        lh = para(ctx, text, x + p, cur, inner, 15.5, 't m', lh=1.6, emit=False)
        leads.append((text, cur))
        cur += lh + 10
    h = cur - y - 10 + p
    if emit:
        rect(ctx, x, y, w, h, 'card')
        left_bar(ctx, x, y, w, h, 'accent', top=True)
        if tag:
            pill(ctx, tag, x + p, y + p + 4, 11, 'accent', mono=False, upper=True)
        para(ctx, ex['title'], x + p, title_y, inner, 30, 't h1', base='b', lh=1.2)
        for text, ty in leads:
            para(ctx, text, x + p, ty, inner, 15.5, 't m', lh=1.6)
    return h


def grid(ctx, items, cell, x, y, w, cols, gap=14, emit=True):
    """Lay items out in rows; cell(ctx, item, i, x, y, w, h_or_None, emit) -> height."""
    cw = (w - gap * (cols - 1)) / cols
    cur = y
    for r in range(0, len(items), cols):
        row = items[r:r + cols]
        hs = [cell(ctx, it, r + i, 0, 0, cw, None, False) for i, it in enumerate(row)]
        rh = max(hs)
        if emit:
            for i, it in enumerate(row):
                cell(ctx, it, r + i, x + i * (cw + gap), cur, cw, rh, True)
        cur += rh + gap
    return cur - y - gap


def c_term(ctx, t, i, x, y, w, h, emit):
    p = 18
    qh = para(ctx, t['q'], x + p, y + p, w - 2 * p, 15, 't', base='b', lh=1.35, emit=False)
    ah = para(ctx, t['a'], x + p, y + p + qh + 6, w - 2 * p, 13.5, 't m', lh=1.55, emit=False)
    need = p + qh + 6 + ah + p
    if emit:
        rect(ctx, x, y, w, h, 'card')
        para(ctx, t['q'], x + p, y + p, w - 2 * p, 15, 't', base='b', lh=1.35)
        para(ctx, t['a'], x + p, y + p + qh + 6, w - 2 * p, 13.5, 't m', lh=1.55)
    return need


def b_terms(ctx, ex, x, y, w, emit=True):
    return grid(ctx, ex['terms'], c_term, x, y, w, 2, emit=emit)


def b_flow(ctx, steps, x, y, w, emit=True):
    names = [s['name'] for s in steps]
    n = len(names)
    size, arrow = 13.0, 44.0
    while True:
        widths = [text_w(nm, size, 'c') + 32 for nm in names]
        total = sum(widths) + arrow * (n - 1)
        if total <= w - 40 or size <= 10:
            break
        size -= 0.5
        arrow = max(28.0, arrow - 2)
    h = 84
    if not emit:
        return h
    rect(ctx, x, y, w, h, 'card')
    cur = x + (w - total) / 2
    cy = y + h / 2
    cycle = 1.4 * n
    for i, (nm, cw) in enumerate(zip(names, widths)):
        if i:
            x1, x2 = cur - arrow + 6, cur - 6
            ctx.add(f'<line x1="{x1:.1f}" y1="{cy:.1f}" x2="{x2:.1f}" y2="{cy:.1f}" class="wire"/>')
            ctx.add(f'<line x1="{x1:.1f}" y1="{cy:.1f}" x2="{x2:.1f}" y2="{cy:.1f}" class="signal" '
                    f'style="animation-delay:{(i - 0.5) * 1.4:.2f}s;animation-duration:{cycle:.1f}s"/>')
            ctx.add(f'<path d="M{x2 - 6:.1f} {cy - 5:.1f} L{x2:.1f} {cy:.1f} L{x2 - 6:.1f} {cy + 5:.1f}" class="head"/>')
        ctx.add(f'<rect x="{cur:.1f}" y="{cy - 18:.1f}" width="{cw:.1f}" height="36" rx="18" class="chip" '
                f'style="animation-delay:{i * 1.4:.2f}s;animation-duration:{cycle:.1f}s"/>')
        ctx.add(f'<text x="{cur + cw / 2:.1f}" y="{cy + size * 0.36:.1f}" class="t mono mid" '
                f'font-size="{size}">{escape(nm)}</text>')
        cur += cw + arrow
    return h


def c_step(ctx, s, i, x, y, w, h, emit):
    p = 18
    nh = para(ctx, s['name'], x + p, y + p + 20, w - 2 * p, 17, 't', base='b', lh=1.3, emit=False)
    bh = para(ctx, s['body'], x + p, y + p + 20 + nh + 6, w - 2 * p, 13.5, 't m', lh=1.55, emit=False)
    need = p + 20 + nh + 6 + bh + p
    if emit:
        rect(ctx, x, y, w, h, 'card')
        ctx.add(f'<text x="{x + p:.1f}" y="{y + p + 11:.1f}" class="label-accent" font-size="11">STEP {i + 1}</text>')
        para(ctx, s['name'], x + p, y + p + 20, w - 2 * p, 17, 't', base='b', lh=1.3)
        para(ctx, s['body'], x + p, y + p + 20 + nh + 6, w - 2 * p, 13.5, 't m', lh=1.55)
    return need


def b_steps(ctx, steps, x, y, w, emit=True):
    cols = 3 if len(steps) in (3, 6) else 2
    return grid(ctx, steps, c_step, x, y, w, cols, emit=emit)


def b_callout(ctx, text, x, y, w, tone='accent', emit=True):
    p = 18
    th = para(ctx, text, x + p + 4, y + p, w - 2 * p - 4, 14.5, 't', lh=1.55, emit=False)
    h = th + 2 * p
    if emit:
        rect(ctx, x, y, w, h, f'soft-{tone}', rx=10)
        left_bar(ctx, x, y, w, h, tone, rx=10)
        para(ctx, text, x + p + 4, y + p, w - 2 * p - 4, 14.5, 't', lh=1.55)
    return h


def whw_box(ctx, label, body, bullets, x, y, w, h, emit):
    p = 14
    cur = p + 18
    tw = w - 2 * p
    if bullets:
        for b in bullets:
            cur += para(ctx, b, x + p + 12, y + cur, tw - 12, 13, 't m', lh=1.5, emit=False) + 6
        cur -= 6
    else:
        cur += para(ctx, body, x + p, y + cur, tw, 13, 't m', lh=1.5, emit=False)
    need = cur + p
    if emit:
        rect(ctx, x, y, w, h, 'inset', rx=8)
        ctx.add(f'<text x="{x + p:.1f}" y="{y + p + 9:.1f}" class="label-accent" font-size="10.5">{label}</text>')
        c = p + 18
        if bullets:
            for b in bullets:
                ctx.add(f'<circle cx="{x + p + 3:.1f}" cy="{y + c + 8.5:.1f}" r="2.2" class="dot"/>')
                c += para(ctx, b, x + p + 12, y + c, tw - 12, 13, 't m', lh=1.5) + 6
        else:
            para(ctx, body, x + p, y + c, tw, 13, 't m', lh=1.5)
    return need


def b_part(ctx, part, n, x, y, w, emit=True):
    p = 22
    inner = w - 2 * p
    probe = Ctx()
    fw, fh = pill(probe, part['file'], 0, 0, 12, 'teal', emit=False)
    name_w = inner - 40 - fw - 16
    nh = para(ctx, part['name'], 0, 0, name_w, 18, 't', base='b', lh=1.3, emit=False)
    head_h = max(nh, 30, fh)
    cur = y + p + head_h + 14
    # tools row (wrapping)
    tools_layout, tx, ty = [], 0.0, 0.0
    for t in part.get('tools') or []:
        tw, th = pill(probe, t, 0, 0, 11.5, 'neutral', emit=False)
        if tx and tx + tw > inner:
            tx, ty = 0.0, ty + th + 8
        tools_layout.append((t, tx, ty))
        tx += tw + 8
    if tools_layout:
        cur += ty + 11.5 + 12 + 16
    gap = 12
    bw = (inner - gap) / 2
    top_h = max(whw_box(ctx, lb, body, None, 0, 0, bw, None, False)
                for lb, body in (('WHAT IT DOES', part['what']), ('WHY IT MATTERS', part['why'])))
    how_h = whw_box(ctx, 'HOW IT WORKS', None, part['how'], 0, 0, inner, None, False)
    h = cur - y + top_h + gap + how_h + p
    if emit:
        rect(ctx, x, y, w, h, 'card')
        cy = y + p + head_h / 2
        ctx.add(f'<circle cx="{x + p + 15:.1f}" cy="{cy:.1f}" r="15" class="num"/>')
        ctx.add(f'<text x="{x + p + 15:.1f}" y="{cy + 4.5:.1f}" class="num-t mid" font-size="13">{n}</text>')
        para(ctx, part['name'], x + p + 40, cy - nh / 2, name_w, 18, 't', base='b', lh=1.3)
        pill(ctx, part['file'], x + w - p - fw, cy - fh / 2, 12, 'teal')
        top = y + p + head_h + 14
        for t, tx, ty in tools_layout:
            pill(ctx, t, x + p + tx, top + ty, 11.5, 'neutral')
        whw_box(ctx, 'WHAT IT DOES', part['what'], None, x + p, cur, bw, top_h, True)
        whw_box(ctx, 'WHY IT MATTERS', part['why'], None, x + p + bw + gap, cur, bw, top_h, True)
        whw_box(ctx, 'HOW IT WORKS', None, part['how'], x + p, cur + top_h + gap, inner, how_h, True)
    return h


def column_widths(cols, rows, inner, cp):
    """Each column gets its longest word (no mid-word breaks), rest by text length."""
    floor, weight = [], []
    for c in range(len(cols)):
        cells = [cols[c].upper()] + [r[c] for r in rows]
        longest_word = max(text_w(w, 13, st) for cell in cells for w, st, _ in words(cell) or [('', '', 0)])
        floor.append(longest_word + 2 * cp + 2)
        weight.append(min(max(max(len(cell) for cell in cells), 8), 70))
    spare = inner - sum(floor)
    if spare <= 0:
        return [inner * f / sum(floor) for f in floor]
    return [f + spare * wt / sum(weight) for f, wt in zip(floor, weight)]


def b_table(ctx, t, x, y, w, emit=True):
    p = 20
    inner = w - 2 * p
    cols = t['columns']
    rows = t['rows']
    cp = 10
    widths = column_widths(cols, rows, inner, cp)
    cur = y + p
    if t.get('title'):
        cur += para(ctx, t['title'], x + p, cur, inner, 16, 't', base='b', lh=1.3, emit=False) + 12
    title_end = cur
    head_h = max(para(ctx, c.upper(), 0, 0, widths[i] - 2 * cp, 11, 'th', lh=1.4, emit=False)
                 for i, c in enumerate(cols)) + 2 * cp
    cur += head_h
    row_hs = []
    for r in rows:
        rh = max(para(ctx, r[i], 0, 0, widths[i] - 2 * cp, 13, 't', lh=1.5, emit=False)
                 for i in range(len(cols))) + 2 * cp
        row_hs.append(rh)
        cur += rh
    note_h = 0
    if t.get('note'):
        note_h = 12 + para(ctx, t['note'], x + p, 0, inner, 12.5, 't m', lh=1.5, emit=False)
    h = cur - y + note_h + p
    if emit:
        rect(ctx, x, y, w, h, 'card')
        if t.get('title'):
            para(ctx, t['title'], x + p, y + p, inner, 16, 't', base='b', lh=1.3)
        rect(ctx, x + p, title_end, inner, head_h, 'inset', rx=6)
        cx = x + p
        for i, c in enumerate(cols):
            para(ctx, c.upper(), cx + cp, title_end + cp, widths[i] - 2 * cp, 11, 'th', lh=1.4)
            cx += widths[i]
        ry = title_end + head_h
        for n, (r, rh) in enumerate(zip(rows, row_hs), 1):
            cx = x + p
            for i in range(len(cols)):
                para(ctx, r[i], cx + cp, ry + cp, widths[i] - 2 * cp, 13, 't', lh=1.5)
                cx += widths[i]
            ry += rh
            if n == len(rows) and not t.get('note'):
                break
            ctx.add(f'<line x1="{x + p:.1f}" y1="{ry:.1f}" x2="{x + p + inner:.1f}" y2="{ry:.1f}" class="rule"/>')
        if t.get('note'):
            para(ctx, t['note'], x + p, ry + 12, inner, 12.5, 't m', lh=1.5)
    return h


def c_rule(ctx, r, i, x, y, w, h, emit):
    p = 18
    probe = Ctx()
    _, ph = pill(probe, r['tag'], 0, 0, 11, 'amber', emit=False)
    nh = para(ctx, r['name'], 0, 0, w - 2 * p, 16, 't', base='b', lh=1.3, emit=False)
    bh = para(ctx, r['body'], 0, 0, w - 2 * p, 13.5, 't m', lh=1.55, emit=False)
    need = p + ph + 10 + nh + 6 + bh + p
    if emit:
        rect(ctx, x, y, w, h, 'card')
        pill(ctx, r['tag'], x + p, y + p, 11, 'amber')
        para(ctx, r['name'], x + p, y + p + ph + 10, w - 2 * p, 16, 't', base='b', lh=1.3)
        para(ctx, r['body'], x + p, y + p + ph + 10 + nh + 6, w - 2 * p, 13.5, 't m', lh=1.55)
    return need


def b_rules(ctx, items, x, y, w, emit=True):
    return grid(ctx, items, c_rule, x, y, w, 2, emit=emit)


def b_action(ctx, step_no, title, note, pills, tone, x, y, w, emit=True):
    """Compact header card that sits right above a copyable markdown code fence.
    pills: list of (text, tone), right-aligned."""
    p = 18
    inner = w - 2 * p
    probe = Ctx()
    sizes = [pill(probe, t, 0, 0, 11, pt, emit=False) for t, pt in pills]
    pills_w = sum(pw + 8 for pw, _ in sizes)
    head_h = max([26] + [ph for _, ph in sizes])
    title_w = inner - 36 - pills_w
    th = para(ctx, title, 0, 0, title_w, 16, 't', base='b', lh=1.25, emit=False)
    head_h = max(head_h, th)
    nh = para(ctx, note, x + p, 0, inner, 13.5, 't m', lh=1.5, emit=False) + 10 if note else 0
    h = p + head_h + nh + p
    if emit:
        rect(ctx, x, y, w, h, 'card')
        left_bar(ctx, x, y, w, h, tone)
        cy = y + p + head_h / 2
        ctx.add(f'<circle cx="{x + p + 13:.1f}" cy="{cy:.1f}" r="13" class="num"/>')
        ctx.add(f'<text x="{x + p + 13:.1f}" y="{cy + 4.5:.1f}" class="num-t mid" font-size="12">{step_no}</text>')
        para(ctx, title, x + p + 36, cy - th / 2, title_w, 16, 't', base='b', lh=1.25)
        px = x + w - p
        for (t, pt), (pw, ph) in reversed(list(zip(pills, sizes))):
            px -= pw
            pill(ctx, t, px, cy - ph / 2, 11, pt)
            px -= 8
        if note:
            para(ctx, note, x + p, y + p + head_h + 10, inner, 13.5, 't m', lh=1.5)
    return h


# --- document ----------------------------------------------------------------

def style(n_steps=0):
    """Literal hex colors, no CSS custom properties: Qt SVG (KDE Dolphin, Gwenview)
    and other SVG-Tiny renderers drop var() and paint black. Light rules come first;
    dark overrides repeat only color-bearing rules inside @media, which those
    renderers ignore (so they show light)."""
    hi = 100 / max(n_steps, 1)
    rules = f"""
.card{{fill:var(--surface);stroke:var(--border)}}
.inset{{fill:var(--inset)}}
.t,.th,.label-accent,.num-t{{font-family:{SANS}}}
.t{{fill:var(--ink)}}
.m{{fill:var(--muted)}}
.h1{{letter-spacing:-0.02em}}
.b{{font-weight:700;fill:var(--ink)}}
.c,.mono{{font-family:{MONO}}}
.c{{font-size:0.92em;fill:var(--accent)}}
.mid{{text-anchor:middle}}
.up{{letter-spacing:0.05em;font-weight:700}}
.label-accent{{font-weight:800;letter-spacing:0.08em;fill:var(--accent)}}
.th{{font-weight:700;letter-spacing:0.06em;fill:var(--muted)}}
.rule{{stroke:var(--border);stroke-width:1}}
.dot{{fill:var(--accent)}}
.num{{fill:var(--accent)}}
.num-t{{font-weight:800;fill:var(--on-accent)}}
.pill-accent{{fill:var(--accent-soft);stroke:var(--accent-border)}}
.pill-teal{{fill:var(--teal-soft);stroke:var(--teal-border)}}
.pill-amber{{fill:var(--amber-soft);stroke:var(--amber-border)}}
.pill-neutral{{fill:var(--inset);stroke:var(--border)}}
.pt-accent{{fill:var(--accent);font-family:{SANS}}}
.pt-teal{{fill:var(--teal);font-family:{MONO}}}
.pt-amber{{fill:var(--amber);font-family:{MONO}}}
.pt-neutral{{fill:var(--ink);font-family:{MONO}}}
.soft-accent{{fill:var(--accent-soft);stroke:var(--accent-border)}}
.soft-teal{{fill:var(--teal-soft);stroke:var(--teal-border)}}
.bar-accent{{fill:var(--accent)}}
.bar-teal{{fill:var(--teal)}}
.bar-neutral{{fill:var(--muted)}}
.chip{{fill:var(--surface);stroke:var(--border);stroke-width:1.5;animation:hi 5.6s ease infinite}}
.wire{{stroke:var(--border);stroke-width:2;stroke-linecap:round}}
.head{{fill:none;stroke:var(--muted);stroke-width:1.8;stroke-linecap:round;stroke-linejoin:round}}
.signal{{stroke:var(--accent);stroke-width:2.5;stroke-linecap:round;stroke-dasharray:10 60;opacity:0;animation:flow 5.6s linear infinite}}
@keyframes hi{{0%,{hi:.1f}%,100%{{fill:var(--surface);stroke:var(--border)}}{hi * 0.15:.1f}%,{hi * 0.75:.1f}%{{fill:var(--accent-soft);stroke:var(--accent)}}}}
@keyframes flow{{0%{{stroke-dashoffset:10;opacity:1}}{hi * 0.5:.1f}%{{stroke-dashoffset:-60;opacity:1}}{hi * 0.5 + 0.1:.1f}%,100%{{opacity:0}}}}
""".strip().splitlines()

    def paint(line, pal):
        return re.sub(r'var\(--([a-z-]+)\)', lambda m: pal[m.group(1)], line)
    light = [paint(r, LIGHT) for r in rules]
    dark = [paint(r, DARK) for r in rules if 'var(' in r]
    return '\n'.join(light + [
        '@media (prefers-color-scheme: dark){',
        *dark,
        '}',
        '@media (prefers-reduced-motion: reduce){.chip,.signal{animation:none}.signal{opacity:0}}',
    ])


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


# --- sections ------------------------------------------------------------------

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

    how = ex['how']
    steps = how['steps']
    md_parts = ['`' + ' -> '.join(s['name'] for s in steps) + '`']
    md_parts.append('\n'.join(f'{i}. **{s["name"]}** - {s["body"]}' for i, s in enumerate(steps, 1)))
    blocks = [lambda c, x, y, w, e: b_flow(c, steps, x, y, w, e),
              lambda c, x, y, w, e: b_steps(c, steps, x, y, w, e)]
    if how.get('key_idea'):
        md_parts.append(f'> {how["key_idea"]}')
        blocks.append(lambda c, x, y, w, e: b_callout(c, how['key_idea'], x, y, w, 'accent', e))
    out.append({'name': 'how', 'heading': 'How it works', 'intro': how.get('intro'),
                'alt': 'Pipeline: ' + ' -> '.join(s['name'] for s in steps),
                'md': '\n\n'.join(md_parts), 'blocks': blocks, 'steps': len(steps)})

    md = '\n'.join(f'- **{t["q"]}** {t["a"]}' for t in ex['terms'])
    out.append({'name': 'terms', 'heading': 'Key terms', 'alt': 'Key terms', 'md': md,
                'blocks': [lambda c, x, y, w, e: b_terms(c, ex, x, y, w, e)]})

    parts = ex['parts']
    for i, p in enumerate(parts['items'], 1):
        lines = [f'### {i}. {p["name"]}', '', f'Source: `{p["file"]}`']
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
        blk = (lambda c, x, y, w, e, n=n, title=title, note=note, pills=pills, tone=tone:
               b_action(c, n, title, note, pills, tone, x, y, w, e))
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


# --- README body -------------------------------------------------------------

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
