"""Qt-safe, light/dark opening hero SVG banner for README.md.

Literal hex colors (Qt SVG drops CSS var()); dark mode repeats color declarations
only inside @media; <clipPath> lives in <defs>. Passes svglint cleanly.
"""
import re
from xml.sax.saxutils import escape

W = 880
PAD = 2
CW = W - 2 * PAD
SANS = "-apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, 'Helvetica Neue', Arial, sans-serif"
MONO = 'ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace'

LIGHT = {
    'surface': '#ffffff', 'border': '#e5e7eb', 'ink': '#111827', 'muted': '#4b5563',
    'accent': '#1d4ed8', 'accent-soft': '#eff6ff', 'accent-border': '#dbe7fe',
}
DARK = {
    'surface': '#161b22', 'border': '#30363d', 'ink': '#e6edf3', 'muted': '#9ba5b1',
    'accent': '#6ea8fe', 'accent-soft': '#152238', 'accent-border': '#1f3a68',
}

RULES = [
    '.card{fill:var(--surface);stroke:var(--border);stroke-width:1.5}',
    f'.t{{font-family:{SANS};fill:var(--ink)}}',
    '.m{fill:var(--muted)}',
    '.b{font-weight:700}',
    '.h1{font-weight:700;letter-spacing:-0.02em}',
    f'.mono,.c{{font-family:{MONO}}}',
    '.c{font-size:0.92em;fill:var(--accent)}',
    '.up{letter-spacing:0.05em;font-weight:700}',
    '.pill{fill:var(--accent-soft);stroke:var(--accent-border)}',
    '.pt{fill:var(--accent)}',
    '.bar{fill:var(--accent)}',
]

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


def _wrap(text, width, size, style=''):
    lines, cur, used = [], [], 0.0
    space = char_w(' ', size, style)
    for word in text.split():
        ww = text_w(word, size, style)
        extra = ww if not cur else ww + space
        if cur and used + extra > width:
            lines.append(' '.join(cur))
            cur, used = [word], ww
        else:
            cur.append(word)
            used += extra
    if cur:
        lines.append(' '.join(cur))
    return lines or ['']


def _paint(rule, pal):
    return re.sub(r'var\(--([a-z-]+)\)', lambda m: pal[m.group(1)], rule)


def _colors_only(rule):
    sel, body = rule.split('{', 1)
    decls = [d for d in body.rstrip('}').split(';') if 'var(' in d]
    return f'{sel}{{{";".join(decls)}}}'


def _stylesheet():
    light = [_paint(r, LIGHT) for r in RULES]
    dark = [_paint(_colors_only(r), DARK) for r in RULES if 'var(' in r]
    return '\n'.join(light + ['@media (prefers-color-scheme: dark){', *dark, '}'])


def hero(project, tag='', tagline=''):
    """Render opening pitch hero banner: optional tag pill, project title, optional tagline."""
    pad_in = 28
    inner = CW - 2 * pad_in
    tag = (tag or '').strip()
    tagline = (tagline or '').strip()

    cur = PAD + pad_in + 4
    pill_dims = None
    if tag:
        label = tag.upper()
        pw = text_w(label, 11, 'b', 0.05) + 20
        ph = 23.0
        pill_dims = (label, pw, ph, cur)
        cur += ph + 12

    title_lines = _wrap(project, inner, 30, 'b')
    title_y = cur
    cur += len(title_lines) * (30 * 1.2)

    tag_lines = _wrap(tagline, inner, 16, '') if tagline else []
    line_y = cur + 10
    if tag_lines:
        cur = line_y + len(tag_lines) * (16 * 1.5)

    h = cur - PAD + pad_in - 4
    total_h = h + 2 * PAD
    q = {'"': '&quot;'}
    desc = ' '.join(x for x in (project, tagline) if x)

    out = [
        f'<rect x="{PAD}" y="{PAD}" width="{CW}" height="{h:.1f}" rx="12" class="card"/>',
        f'<rect x="{PAD}" y="{PAD}" width="{CW}" height="5" class="bar" clip-path="url(#clip1)"/>',
    ]
    if pill_dims:
        label, pw, ph, py = pill_dims
        px = PAD + pad_in
        out.append(f'<rect x="{px}" y="{py:.1f}" width="{pw:.1f}" height="{ph:.1f}" rx="{ph / 2:.1f}" class="pill"/>')
        out.append(f'<text x="{px + 10}" y="{py + 14.5:.1f}" class="t pt up" font-size="11">{escape(label)}</text>')
    for i, line in enumerate(title_lines):
        by = title_y + 30 * 1.05 + i * (30 * 1.2)
        out.append(f'<text x="{PAD + pad_in}" y="{by:.1f}" class="t h1" font-size="30">{escape(line)}</text>')
    for i, line in enumerate(tag_lines):
        by = line_y + 16 * 1.05 + i * (16 * 1.5)
        out.append(f'<text x="{PAD + pad_in}" y="{by:.1f}" class="t m" font-size="16">{escape(line)}</text>')

    defs = f'<defs><clipPath id="clip1"><rect x="{PAD}" y="{PAD}" width="{CW}" height="{h:.1f}" rx="12"/></clipPath></defs>'
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {total_h:.0f}" width="100%" '
        f'role="img" aria-labelledby="t d">\n'
        f'<title id="t">{escape(project, q)}</title>\n'
        f'<desc id="d">{escape(desc, q)}</desc>\n'
        f'<style>\n{_stylesheet()}\n</style>\n'
        f'{defs}\n' + '\n'.join(out) + '\n</svg>\n'
    )
