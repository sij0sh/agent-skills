import json
import re
import sys
import unittest
from pathlib import Path

SKILL = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(SKILL / 'scripts'))
import svgkit  # noqa: E402
import svgrecipes  # noqa: E402
from svglint import fatal, lint_svg  # noqa: E402

FIX = Path(__file__).resolve().parent / 'fixtures'
EXAMPLES = SKILL / 'references' / 'examples'


def good(body='<rect x="0" y="0" width="10" height="10" class="card"/>', extra=''):
    ctx = svgkit.Ctx()
    ctx.add(body)
    return svgkit.svg_doc('T', 'D', 100, 20, ctx).replace('</style>', extra + '</style>')


def all_recipes():
    ex = json.loads((FIX / 'explainer.json').read_text())
    out = {'hero': svgrecipes.hero(ex), 'divider': svgrecipes.divider()}
    for v in json.loads((FIX / 'visuals.json').read_text()):
        out[v['name']] = svgrecipes.RECIPES[v['kind']](v['spec'], v['alt'])
    return out


class SvglintTest(unittest.TestCase):
    def test_kit_doc_is_clean(self):
        self.assertEqual(lint_svg(good()), [])

    def test_rules_trigger(self):
        g = good()
        cases = {
            'not valid XML': g.replace('</svg>', ''),
            'non-ASCII': g.replace('<title id="t">T', '<title id="t">T—'),
            'width="100%"': g.replace('width="100%"', 'width="880"', 1),
            'role="img"': g.replace('role="img"', ''),
            'missing <title>': g.replace('<title id="t">T</title>', ''),
            'var()': g.replace('</style>', '.x{fill:var(--a)}</style>'),
            '<clipPath> must sit inside <defs>': g.replace('</svg>', '<clipPath id="c"><rect/></clipPath></svg>'),
            '<script> not allowed': g.replace('</svg>', '<script>x</script></svg>'),
            '<foreignObject> not allowed': g.replace('</svg>', '<foreignObject/></svg>'),
            'event attribute': g.replace('class="card"', 'class="card" onclick="x"'),
            'external reference': g.replace('</svg>', '<use href="https://e.com/a.svg#x"/></svg>'),
            'reduced-motion': g.replace('@media (prefers-reduced-motion', '@media (x'),
            'prefers-color-scheme': g.replace('prefers-color-scheme: dark', 'x'),
            'words of <text>': g.replace('</svg>', '<text>' + 'word ' * 90 + '</text></svg>'),
            'bytes': g.replace('</svg>', '<!--' + 'x' * 41000 + '--></svg>'),
        }
        for needle, text in cases.items():
            with self.subTest(needle):
                self.assertIn(needle, '\n'.join(fatal(lint_svg(text))))

    def test_overflow_is_warning(self):
        text = good('<text x="90" y="10" font-size="14">far too long for the box</text>')
        problems = lint_svg(text)
        self.assertTrue(any(p.startswith('warning:') and 'overflow' in p for p in problems))
        self.assertEqual(fatal(problems), [])

    def test_recipes_are_clean(self):
        for name, svg in all_recipes().items():
            with self.subTest(name):
                self.assertEqual(lint_svg(svg, name), [])

    def test_qt_safe_dark_overrides_colors_only(self):
        # Dark @media repeats only color declarations: a repeated font-family would
        # override .mono in dark mode; var() would paint black in Qt SVG.
        for name, svg in all_recipes().items():
            dark = svg.split('@media (prefers-color-scheme: dark){', 1)[1].split('\n}', 1)[0]
            with self.subTest(name):
                self.assertNotIn('font-family', dark)
                self.assertNotIn('var(', svg)
                self.assertIn(svgkit.LIGHT['surface'], svg)
                self.assertIn(svgkit.DARK['surface'], dark)

    def test_static_render_shows_final_state(self):
        # Bars must not hold at scaleX(0) when animation never runs (Qt, thumbnails).
        css = svgkit.stylesheet()
        self.assertNotRegex(css, r'animation:grow[^;}]*\bboth\b')

    def test_examples_lint_clean(self):
        files = sorted(EXAMPLES.glob('*.svg'))
        self.assertGreaterEqual(len(files), 5)
        for path in files:
            with self.subTest(path.name):
                self.assertEqual(fatal(lint_svg(path)), [])

    def test_hero_has_no_lead(self):
        ex = json.loads((FIX / 'explainer.json').read_text())
        svg = svgrecipes.hero(ex)
        self.assertIn(ex['tagline'], svg)
        self.assertNotIn(re.sub(r'[*`]', '', ex['lead'][1])[:30], svg)


if __name__ == '__main__':
    unittest.main()
