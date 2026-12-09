"""SVG card block renderers; each returns height and emits only when emit=True."""
from xml.sax.saxutils import escape

from svgtext import Ctx, left_bar, para, pill, rect, text_w, words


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
    badge = (part.get('badge') or '').strip() or part['file']
    fw, fh = pill(probe, badge, 0, 0, 12, 'teal', emit=False)
    name_w = inner - 40 - fw - 16
    nh = para(ctx, part['name'], 0, 0, name_w, 18, 't', base='b', lh=1.3, emit=False)
    head_h = max(nh, 30, fh)
    cur = y + p + head_h + 14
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
        pill(ctx, badge, x + w - p - fw, cy - fh / 2, 12, 'teal')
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
