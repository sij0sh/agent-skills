"""Text measurement, inline markdown wrapping, and text/box primitives."""
import re
from xml.sax.saxutils import escape

NARROW = set("il.,:;'|!`")
SEMI = set('fjrt()[]-/ ')
WIDE = set('mwMW@')
INLINE = re.compile(r'(\*\*[^*]+\*\*|`[^`]+`)')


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
        ctx.add(f'<text x="{x + 10:.1f}" y="{y + size + 3.5:.1f}" class="t pt-{tone}{fam}{ls}" '
                f'font-size="{size}">{escape(label)}</text>')
    return w, h
