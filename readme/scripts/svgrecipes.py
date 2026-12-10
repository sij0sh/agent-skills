"""Data-driven README visuals. Each recipe: fn(spec, alt) -> SVG text.

Chrome: hero (title banner), divider (animated bar).
Visuals (brief `visuals[].kind`): flow, graph, bars, loop, layers, compare.
Specs are checked by svgvalidate.check_spec; output passes svglint.
"""
import math

from svgkit import (
    TONES, W, Ctx, accent_edge, arrow_head, bar, edge, fit, label, node, para, pill, rect, svg_doc, text_w,
)

PAD = 2           # keeps 1.5px strokes from clipping
IN = 20           # card inner padding
CW = W - 2 * PAD  # card width


def _tone(item, i, cycle=('accent', 'teal', 'amber', 'neutral')):
    t = item.get('tone') if isinstance(item, dict) else None
    return t if t in TONES else cycle[i % len(cycle)]


def _desc(alt, *labels):
    return ' '.join([alt] + [str(x) for x in labels if x])


# --- chrome -----------------------------------------------------------------

def hero(ex):
    """Title banner: optional tag pill, title, optional one-line tagline. Lead stays in markdown."""
    ctx, x, y, p = Ctx(), PAD, PAD, 28
    inner = CW - 2 * p
    tag = (ex.get('tag') or '').strip()
    tagline = (ex.get('tagline') or '').strip()
    cur = y + p + 4
    if tag:
        cur += pill(Ctx(), tag, 0, 0, 11, 'accent', mono=False, upper=True, emit=False)[1] + 12
    title_y = cur
    cur += para(Ctx(), ex['title'], x + p, cur, inner, 30, emit=False, base='b', lh=1.2)
    line_y = cur + 10
    if tagline:
        cur = line_y + para(Ctx(), tagline, x + p, line_y, inner, 16, lh=1.5, emit=False)
    h = cur - y + p - 4
    rect(ctx, x, y, CW, h, 'card')
    accent_edge(ctx, x, y, CW, h)
    if tag:
        pill(ctx, tag, x + p, y + p + 4, 11, 'accent', mono=False, upper=True)
    para(ctx, ex['title'], x + p, title_y, inner, 30, 't h1', base='b', lh=1.2)
    if tagline:
        para(ctx, tagline, x + p, line_y, inner, 16, 't m', lh=1.5)
    return svg_doc(ex['title'], _desc(ex['title'], tagline), W, h + 2 * PAD, ctx)


def divider(_spec=None, alt='Section divider'):
    ctx = Ctx()
    rect(ctx, 0, 4, W, 4, 'track', rx=2)
    rect(ctx, 0, 4, 120, 4, 'pulse', rx=2)
    return svg_doc(alt, 'Animated accent bar between README sections.', W, 12, ctx)


# --- visuals ----------------------------------------------------------------

def flow(spec, alt):
    """Linear pipeline: chips joined by arrows; a highlight walks the chain."""
    names = spec['steps']
    n = len(names)
    size, gap = 13.0, 44.0
    while True:
        widths = [text_w(nm, size, 'c') + 32 for nm in names]
        total = sum(widths) + gap * (n - 1)
        if total <= CW - 40 or size <= 10:
            break
        size -= 0.5
        gap = max(28.0, gap - 2)
    ctx, h = Ctx(), 84
    rect(ctx, PAD, PAD, CW, h, 'card')
    cur, cy, step = PAD + (CW - total) / 2, PAD + h / 2, 1.4
    for i, (nm, cw) in enumerate(zip(names, widths)):
        if i:
            edge(ctx, cur - gap + 6, cy, cur - 6, cy, curve=False, delay=(i - 0.5) * step)
        ctx.add(f'<rect x="{cur:.1f}" y="{cy - 18:.1f}" width="{cw:.1f}" height="36" rx="18" class="chip" '
                f'style="animation-delay:{i * step:.2f}s"/>')
        label(ctx, nm, cur + cw / 2, cy + size * 0.36, size, 't mono mid')
        cur += cw + gap
    cycle, hi = step * n, 100 / n
    extra = [f'.chip{{fill:var(--surface);stroke:var(--border);stroke-width:1.5;animation:hi {cycle:.1f}s ease infinite}}',
             f'@keyframes hi{{0%,{hi:.1f}%,100%{{fill:var(--surface);stroke:var(--border)}}'
             f'{hi * 0.15:.1f}%,{hi * 0.75:.1f}%{{fill:var(--accent-soft);stroke:var(--accent)}}}}']
    return svg_doc(alt, _desc(alt, ' -> '.join(names)), W, h + 2 * PAD, ctx, extra)


def graph(spec, alt):
    """Columns of nodes, left to right; curved edges with staggered pulses."""
    cols = spec['columns']
    gap, vgap = 64.0, 18.0
    nh = 58.0 if any(nd.get('note') for c in cols for nd in c) else 42.0
    colw = (CW - 2 * IN - gap * (len(cols) - 1)) / len(cols)
    rows = max(len(c) for c in cols)
    h = 2 * IN + rows * nh + (rows - 1) * vgap
    ctx, pos = Ctx(), {}
    rect(ctx, PAD, PAD, CW, h, 'card')
    for ci, col in enumerate(cols):
        x = PAD + IN + ci * (colw + gap)
        top = PAD + IN + (rows - len(col)) * (nh + vgap) / 2
        for ri, nd in enumerate(col):
            pos[nd['id']] = (x, top + ri * (nh + vgap), ci)
    for i, (a, b) in enumerate(spec.get('edges') or []):
        ax, ay, _ = pos[a]
        bx, by, _ = pos[b]
        edge(ctx, ax + colw, ay + nh / 2, bx - 2, by + nh / 2, delay=i * 0.6,
             tone='teal' if i % 2 else 'accent')
    for ci, col in enumerate(cols):
        for ri, nd in enumerate(col):
            x, y, _ = pos[nd['id']]
            node(ctx, x, y, colw, nh, nd['label'], nd.get('note', ''), _tone(nd, ci))
    labels = [nd['label'] for c in cols for nd in c]
    return svg_doc(alt, _desc(alt, *labels), W, h + 2 * PAD, ctx)


def bars(spec, alt):
    """Horizontal bars that grow on load. Values must come from a cited source."""
    items, unit = spec['items'], spec.get('unit', '')
    top = spec.get('max') or max(it['value'] for it in items) or 1
    lw, vw, bh, rg = 210.0, 90.0, 22.0, 16.0
    h = 2 * IN + len(items) * bh + (len(items) - 1) * rg
    ctx = Ctx()
    rect(ctx, PAD, PAD, CW, h, 'card')
    tx = PAD + IN + lw
    tw = CW - 2 * IN - lw - vw
    for i, it in enumerate(items):
        y = PAD + IN + i * (bh + rg)
        size = fit(it['label'], lw - 16, 13)
        label(ctx, it['label'], PAD + IN, y + bh / 2 + size * 0.36, size, 't b')
        bar(ctx, tx, y, tw, bh, it['value'] / top, _tone(it, i, ('accent', 'teal')))
        label(ctx, f'{it["value"]:g}{unit}', PAD + CW - IN, y + bh / 2 + 4.5, 12.5, 't m mono end')
    vals = [f'{it["label"]} {it["value"]:g}{unit}' for it in items]
    return svg_doc(alt, _desc(alt, *vals), W, h + 2 * PAD, ctx)


def loop(spec, alt):
    """States on an ellipse joined clockwise; optional center caption."""
    items = spec['items']
    n = len(items)
    nw, nh, rx, ry = 168.0, 44.0, 290.0, 92.0
    h = 2 * IN + 2 * ry + nh
    cx, cy = W / 2, PAD + h / 2
    ctx = Ctx()
    rect(ctx, PAD, PAD, CW, h, 'card')
    ang = [-math.pi / 2 + 2 * math.pi * i / n for i in range(n)]
    pt = [(cx + rx * math.cos(a), cy + ry * math.sin(a)) for a in ang]
    d = 2 * math.pi / n * 0.3
    for i in range(n):
        a0, a1 = ang[i] + d, ang[i] + 2 * math.pi / n - d
        x0, y0 = cx + rx * math.cos(a0), cy + ry * math.sin(a0)
        x1, y1 = cx + rx * math.cos(a1), cy + ry * math.sin(a1)
        path = f'M{x0:.1f} {y0:.1f} A{rx:.1f} {ry:.1f} 0 0 1 {x1:.1f} {y1:.1f}'
        ctx.add(f'<path d="{path}" class="wire"/>')
        ctx.add(f'<path d="{path}" pathLength="100" class="sig s-{"teal" if i % 2 else "accent"}" '
                f'style="animation-delay:{i * 3.6 / n:.2f}s"/>')
        arrow_head(ctx, x1, y1, -rx * math.sin(a1), ry * math.cos(a1))
    for i, (it, (x, y)) in enumerate(zip(items, pt)):
        node(ctx, x - nw / 2, y - nh / 2, nw, nh, it['label'], it.get('note', ''), _tone(it, i))
    if spec.get('center'):
        size = fit(spec['center'], 2 * rx - nw - 40, 13, '')
        label(ctx, spec['center'], cx, cy + 4.5, size, 't m mid', '')
    return svg_doc(alt, _desc(alt, *[it['label'] for it in items], spec.get('center')), W, h + 2 * PAD, ctx)


def layers(spec, alt):
    """Stacked bands, top layer first: label left, note right."""
    items = spec['items']
    bh, g = 48.0, 8.0
    h = len(items) * bh + (len(items) - 1) * g
    ctx = Ctx()
    for i, it in enumerate(items):
        y = PAD + i * (bh + g)
        rect(ctx, PAD, y, CW, bh, f'n-{_tone(it, i)}', rx=10)
        size = fit(it['label'], 200, 14)
        label(ctx, it['label'], PAD + IN, y + bh / 2 + size * 0.36, size, 't b')
        if it.get('note'):
            ns = fit(it['note'], CW - 260, 13, '')
            label(ctx, it['note'], PAD + 240, y + bh / 2 + ns * 0.36, ns, 't m', '')
    return svg_doc(alt, _desc(alt, *[it['label'] for it in items]), W, h + 2 * PAD, ctx)


def compare(spec, alt):
    """Two panels, before -> after, each a title and short bullet lines."""
    gap, p = 72.0, 18.0
    pw = (CW - gap) / 2
    sides = [(spec['before'], 'amber'), (spec['after'], 'teal')]

    def panel(ctx, side, tone, x, h, emit):
        cur = PAD + p + 6
        if emit:
            rect(ctx, x, PAD, pw, h, 'card')
            accent_edge(ctx, x, PAD, pw, h, tone)
            label(ctx, side['title'], x + p, cur + 12, 15, f't b pt-{tone}')
        cur += 26
        for it in side['items']:
            if emit:
                ctx.add(f'<circle cx="{x + p + 3:.1f}" cy="{cur + 9:.1f}" r="3" class="f-{tone}"/>')
            cur += para(ctx, it, x + p + 14, cur, pw - 2 * p - 14, 13.5, 't m', lh=1.45, emit=emit) + 6
        return cur - PAD + p - 6

    h = max(panel(None, s, t, 0, 0, False) for s, t in sides)
    ctx = Ctx()
    for i, (s, t) in enumerate(sides):
        panel(ctx, s, t, PAD + i * (pw + gap), h, True)
    ax, ay = PAD + pw + 14, PAD + h / 2
    edge(ctx, ax, ay, ax + gap - 28, ay, curve=False)
    words = [s['title'] for s, _ in sides] + spec['before']['items'] + spec['after']['items']
    return svg_doc(alt, _desc(alt, *words), W, h + 2 * PAD, ctx)


RECIPES = {'flow': flow, 'graph': graph, 'bars': bars, 'loop': loop, 'layers': layers, 'compare': compare}
