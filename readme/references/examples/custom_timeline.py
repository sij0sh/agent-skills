#!/usr/bin/env python3
"""Freeform visual example (`kind: "file"`): a release timeline built from svgkit primitives.

Copy, change the data, and write to <assets>/<name>.svg; then `svglint.py` it.
  python3 custom_timeline.py OUT.svg
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'scripts'))
from svgkit import W, Ctx, edge, fit, label, rect, svg_doc  # noqa: E402

EVENTS = [('0.1.0', 'first cards'), ('0.1.3', 'Qt-safe colors'), ('0.1.8', 'stateless CLI'), ('0.1.9', 'hybrid README')]


def build():
    ctx, h, y = Ctx(), 104, 48
    rect(ctx, 2, 2, W - 4, h, 'card')
    x0, x1 = 80, W - 80
    step = (x1 - x0) / (len(EVENTS) - 1)
    edge(ctx, x0, y, x1, y, curve=False, head=False)
    for i, (ver, note) in enumerate(EVENTS):
        x = x0 + i * step
        tone = 'teal' if i == len(EVENTS) - 1 else 'accent'
        ctx.add(f'<circle cx="{x:.1f}" cy="{y}" r="7" class="n-{tone}"/>')
        label(ctx, ver, x, y - 16, 13, 't b mono mid', 'c')
        label(ctx, note, x, y + 30, fit(note, step - 16, 12.5, ''), 't m mid', '')
    return svg_doc('Release timeline', 'Releases from first cards to the hybrid README.', W, h + 4, ctx)


if __name__ == '__main__':
    Path(sys.argv[1] if len(sys.argv) > 1 else 'custom-timeline.svg').write_text(build(), encoding='utf-8')
