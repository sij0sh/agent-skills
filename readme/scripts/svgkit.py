"""Palette, stylesheet, and drawing primitives for README visuals.

Import this from a one-off script to build a custom SVG that passes svglint:

    import sys; sys.path.insert(0, '<skill>/scripts')
    from svgkit import Ctx, svg_doc, node, edge
    ctx = Ctx()
    node(ctx, 20, 20, 200, 56, 'parser', 'reads input', tone='accent')
    node(ctx, 400, 20, 200, 56, 'writer', tone='teal')
    edge(ctx, 220, 48, 400, 48)
    open('docs/assets/readme/custom.svg', 'w').write(svg_doc('Title', 'What it shows', 880, 96, ctx))

Colors are literal hex (Qt SVG drops var()); dark mode repeats color rules
inside @media; every animation stops under prefers-reduced-motion.
"""
import re
from xml.sax.saxutils import escape

from svgtext import Ctx, para, pill, rect, text_w, wrap  # noqa: F401

W = 880
SANS = "-apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, 'Helvetica Neue', Arial, sans-serif"
MONO = 'ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace'
TONES = ('accent', 'teal', 'amber', 'neutral')

LIGHT = {
    'surface': '#ffffff', 'inset': '#f0f2f6', 'border': '#e5e7eb',
    'ink': '#111827', 'muted': '#4b5563',
    'accent': '#1d4ed8', 'accent-soft': '#eff6ff', 'accent-border': '#dbe7fe',
    'teal': '#0f766e', 'teal-soft': '#f0fdfa', 'teal-border': '#ccfbf1',
    'amber': '#b45309', 'amber-soft': '#fffbeb', 'amber-border': '#fde68a',
    'neutral': '#4b5563', 'neutral-soft': '#ffffff', 'neutral-border': '#e5e7eb',
}
DARK = {
    'surface': '#161b22', 'inset': '#1f2630', 'border': '#30363d',
    'ink': '#e6edf3', 'muted': '#9ba5b1',
    'accent': '#6ea8fe', 'accent-soft': '#152238', 'accent-border': '#1f3a68',
    'teal': '#2dd4bf', 'teal-soft': '#0f2a28', 'teal-border': '#134e48',
    'amber': '#f0b45a', 'amber-soft': '#2b2112', 'amber-border': '#5c4214',
    'neutral': '#9ba5b1', 'neutral-soft': '#161b22', 'neutral-border': '#30363d',
}

_TONED = [
    '.n-{t}{{fill:var(--{t}-soft);stroke:var(--{t}-border);stroke-width:1.5}}',
    '.f-{t}{{fill:var(--{t})}}',
    '.pill-{t}{{fill:var(--{t}-soft);stroke:var(--{t}-border)}}',
    '.pt-{t}{{fill:var(--{t})}}',
    '.bar-{t}{{fill:var(--{t})}}',
    '.s-{t}{{stroke:var(--{t})}}',
]
RULES = [
    '.card{fill:var(--surface);stroke:var(--border);stroke-width:1.5}',
    '.track{fill:var(--inset)}',
    f'.t{{font-family:{SANS};fill:var(--ink)}}',
    '.m{fill:var(--muted)}',
    '.b{font-weight:700}',
    '.h1{font-weight:700;letter-spacing:-0.02em}',
    f'.mono,.c{{font-family:{MONO}}}',
    '.c{font-size:0.92em;fill:var(--accent)}',
    '.mid{text-anchor:middle}',
    '.end{text-anchor:end}',
    '.up{letter-spacing:0.05em;font-weight:700}',
    '.wire{fill:none;stroke:var(--border);stroke-width:2;stroke-linecap:round}',
    '.head{fill:none;stroke:var(--muted);stroke-width:1.8;stroke-linecap:round;stroke-linejoin:round}',
    '.sig{fill:none;stroke:var(--accent);stroke-width:2.5;stroke-linecap:round;'
    'stroke-dasharray:8 100;stroke-dashoffset:8;animation:sig 3.6s linear infinite}',
    '.grow{transform-box:fill-box;transform-origin:left center;animation:grow 1.2s ease-out}',
    '.pulse{fill:var(--accent);animation:scan 4.5s ease-in-out infinite}',
    '@keyframes sig{0%{stroke-dashoffset:8}100%{stroke-dashoffset:-100}}',
    '@keyframes grow{from{transform:scaleX(0)}to{transform:scaleX(1)}}',
    '@keyframes scan{0%,100%{transform:translateX(0);opacity:.45}50%{transform:translateX(760px);opacity:1}}',
] + [r.format(t=t) for r in _TONED for t in TONES]
STILL = ('@media (prefers-reduced-motion: reduce){.sig,.pulse,.grow,.chip{animation:none}'
         '.sig{opacity:0}.pulse{opacity:.35}}')


def paint(line, pal):
    return re.sub(r'var\(--([a-z-]+)\)', lambda m: pal[m.group(1)], line)


def colors_only(rule):
    """Keep only var()-bearing declarations, so dark overrides never reset fonts or motion."""
    if rule.startswith('@'):
        return rule
    sel, body = rule.split('{', 1)
    decls = [d for d in body.rstrip('}').split(';') if 'var(' in d]
    return f'{sel}{{{";".join(decls)}}}'


def stylesheet(extra=()):
    """Light rules, dark color overrides in @media, reduced-motion guard. No var() survives."""
    rules = list(RULES) + list(extra)
    light = [paint(r, LIGHT) for r in rules]
    dark = [paint(colors_only(r), DARK) for r in rules if 'var(' in r]
    return '\n'.join(light + ['@media (prefers-color-scheme: dark){', *dark, '}', STILL])


def plain(md):
    """Markdown copy -> plain text for <desc>."""
    return re.sub(r'[*`#>|]', '', md).strip()


def svg_doc(title, desc, w, h, ctx, extra=()):
    """Wrap ctx output in a lint-clean root: viewBox, width 100%, role, title, desc, style."""
    q = {'"': '&quot;'}
    defs = f'<defs>{"".join(ctx.defs)}</defs>\n' if ctx.defs else ''
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w:.0f} {h:.0f}" width="100%" '
            f'role="img" aria-labelledby="t d">\n'
            f'<title id="t">{escape(title, q)}</title>\n<desc id="d">{escape(plain(desc), q)}</desc>\n'
            f'<style>\n{stylesheet(extra)}\n</style>\n' + defs + '\n'.join(ctx.out) + '\n</svg>\n')


def fit(text, w, size, style='b', floor=10.0):
    """Largest font size <= size at which text fits in w."""
    while size > floor and text_w(text, size, style) > w:
        size -= 0.5
    return size


def label(ctx, text, x, y, size, cls='t b mid', style='b'):
    ctx.add(f'<text x="{x:.1f}" y="{y:.1f}" class="{cls}" font-size="{size}">{escape(text)}</text>')


def node(ctx, x, y, w, h, title, note='', tone='neutral', rx=10):
    """Rounded box with a bold centered label and an optional muted note under it."""
    rect(ctx, x, y, w, h, f'n-{tone}', rx=rx)
    size = fit(title, w - 20, 14)
    nsize = fit(note, w - 20, 12, 'c') if note else 0
    total = size + (nsize + 6 if note else 0)
    top = y + (h - total) / 2
    label(ctx, title, x + w / 2, top + size * 0.82, size)
    if note:
        label(ctx, note, x + w / 2, top + size + 6 + nsize * 0.82, nsize, 't m mono mid', 'c')


def arrow_head(ctx, x, y, dx=1.0, dy=0.0, size=6):
    """Open chevron at (x, y) pointing along (dx, dy)."""
    n = (dx * dx + dy * dy) ** 0.5 or 1
    ux, uy = dx / n, dy / n
    bx, by = x - ux * size, y - uy * size
    px, py = -uy * size * 0.8, ux * size * 0.8
    ctx.add(f'<path d="M{bx + px:.1f} {by + py:.1f} L{x:.1f} {y:.1f} L{bx - px:.1f} {by - py:.1f}" class="head"/>')


def edge(ctx, x1, y1, x2, y2, curve=True, pulse=True, delay=0.0, tone='accent', head=True):
    """Wire from (x1,y1) to (x2,y2): horizontal S-curve or straight, with a travelling pulse."""
    if curve and abs(y2 - y1) > 1:
        mx = (x1 + x2) / 2
        d = f'M{x1:.1f} {y1:.1f} C{mx:.1f} {y1:.1f}, {mx:.1f} {y2:.1f}, {x2:.1f} {y2:.1f}'
        tx, ty = 1.0, 0.0
    else:
        d = f'M{x1:.1f} {y1:.1f} L{x2:.1f} {y2:.1f}'
        tx, ty = x2 - x1, y2 - y1
    ctx.add(f'<path d="{d}" class="wire"/>')
    if pulse:
        ctx.add(f'<path d="{d}" pathLength="100" class="sig s-{tone}" style="animation-delay:{delay:.2f}s"/>')
    if head:
        arrow_head(ctx, x2, y2, tx, ty)


def arc_edge(ctx, x1, y1, x2, y2, r, pulse=True, delay=0.0, tone='accent'):
    """Clockwise circular arc of radius r from (x1,y1) to (x2,y2) with a pulse."""
    d = f'M{x1:.1f} {y1:.1f} A{r:.1f} {r:.1f} 0 0 1 {x2:.1f} {y2:.1f}'
    ctx.add(f'<path d="{d}" class="wire"/>')
    if pulse:
        ctx.add(f'<path d="{d}" pathLength="100" class="sig s-{tone}" style="animation-delay:{delay:.2f}s"/>')


def bar(ctx, x, y, w, h, frac, tone='accent'):
    """Track plus a fill of frac * w that grows once on load (no delay: static renderers show it full)."""
    rect(ctx, x, y, w, h, 'track', rx=h / 4)
    fw = max(w * min(max(frac, 0.0), 1.0), h / 2)
    ctx.add(f'<rect x="{x:.1f}" y="{y:.1f}" width="{fw:.1f}" height="{h:.1f}" rx="{h / 4:.1f}" '
            f'class="bar-{tone} grow"/>')


def accent_edge(ctx, x, y, w, h, tone='accent', rx=12, top=True):
    """Colored top (or left) edge clipped to a rounded card; clipPath lives in <defs>."""
    cid = ctx.uid('clip')
    ctx.defs.append(f'<clipPath id="{cid}"><rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" '
                    f'height="{h:.1f}" rx="{rx}"/></clipPath>')
    bw, bh = (w, 5) if top else (4, h)
    ctx.add(f'<rect x="{x:.1f}" y="{y:.1f}" width="{bw:.1f}" height="{bh:.1f}" class="bar-{tone}" '
            f'clip-path="url(#{cid})"/>')
