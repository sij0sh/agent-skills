"""Validation, constants, and temp-run paths for svgcards."""
import hashlib
import re
import tempfile
from pathlib import Path

DEFAULT_ASSETS = 'docs/assets/readme'
GENERATED = re.compile(
    r'^(hero|how|terms|part-\d+|output|reference-\d+|principles|start-(install|use|uninstall))\.svg$'
)

W = 880          # viewBox width
PAD = 2          # keeps 1px card strokes from clipping; no outer frame
GAP = 16         # gap between blocks
INNER = W - 2 * PAD

SANS = "-apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, 'Helvetica Neue', Arial, sans-serif"
MONO = 'ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace'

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

# Caps keep cards readable at README width. Chars, not words.
LIMITS = {
    'title': 90, 'tag': 40, 'lead': 240, 'lead_items': 2,
    'term_q': 40, 'term_a': 180, 'terms': (2, 8),
    'intro': 180, 'step_name': 16, 'step_body': 200, 'steps': (2, 6), 'callout': 200,
    'part_name': 48, 'file': 48, 'badge': 48, 'tools': 8, 'tool': 40, 'what': 220, 'how_item': 140,
    'how_items': (1, 4), 'why': 220, 'parts': (1, 12),
    'heading': 60, 'cols': (2, 5), 'rows': (1, 14), 'cell': 240, 'note': 320, 'tables': (1, 4),
    'rule_tag': 30, 'rule_name': 48, 'rule_body': 200, 'rules': (2, 12), 'footer': 400,
    'start_note': 200, 'prereq': 40, 'lang': 20,
}
START_KEYS = ('install', 'first_use', 'removal')
LANG = re.compile(r'^[a-z0-9+#-]*$')


def run_dir(root):
    key = hashlib.sha256(str(Path(root).resolve()).encode('utf-8')).hexdigest()[:12]
    return Path(tempfile.gettempdir()) / f'readme-skill-{key}'


def brief_path(root):
    return run_dir(root) / 'brief.json'


def body_path(root):
    return run_dir(root) / 'body.md'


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
    if ex.get('terms') is not None:
        for i, t in enumerate(_count(errors, ex.get('terms'), 'explainer.terms', LIMITS['terms'])):
            _text(errors, t, 'q', f'explainer.terms[{i}]', LIMITS['term_q'])
            _text(errors, t, 'a', f'explainer.terms[{i}]', LIMITS['term_a'])

    if ex.get('how') is not None:
        how = ex['how'] if isinstance(ex['how'], dict) else {}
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
        _text(errors, p, 'badge', w, LIMITS['badge'], required=False)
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
