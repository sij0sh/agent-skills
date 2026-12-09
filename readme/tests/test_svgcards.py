import json
import sys
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'scripts'))
import svgcards  # noqa: E402

FIXTURE = Path(__file__).resolve().parent / 'fixtures' / 'explainer.json'


def spec():
    return json.loads(FIXTURE.read_text())


class SvgcardsTest(unittest.TestCase):
    def test_fixture_valid(self):
        self.assertEqual(svgcards.validate(spec()), [])

    def test_validate_reports_caps_and_ascii(self):
        ex = spec()
        ex['terms'] = ex['terms'][:1]
        ex['lead'][0] = 'café'
        errors = '\n'.join(svgcards.validate(ex))
        self.assertIn('terms needs 2-8', errors)
        self.assertIn('non-ASCII', errors)

    def test_validate_table_shape(self):
        ex = spec()
        ex['output']['rows'][0] = ['only one']
        self.assertIn('needs 4 cells', '\n'.join(svgcards.validate(ex)))

    def test_optional_sections(self):
        ex = spec()
        for k in ('output', 'reference', 'principles'):
            ex[k] = None
        self.assertEqual(svgcards.validate(ex), [])
        names = [s['name'] for s in svgcards.sections(ex)]
        self.assertEqual(names, ['hero', 'terms', 'how', 'part-1', 'part-2'])

    def test_sections_are_valid_ascii_svg(self):
        for s in svgcards.sections(spec()):
            with self.subTest(s['name']):
                ET.fromstring(s['svg'])
                self.assertTrue(all(ord(c) < 128 for c in s['svg']))
                self.assertIn('prefers-color-scheme: dark', s['svg'])
                self.assertIn('<title id="t">', s['svg'])

    def test_no_css_custom_properties(self):
        # Qt SVG (KDE Dolphin/Gwenview) ignores var() and paints everything black.
        for s in svgcards.sections(spec()):
            with self.subTest(s['name']):
                self.assertNotIn('var(', s['svg'])
                light, dark = s['svg'].split('@media (prefers-color-scheme: dark)', 1)
                self.assertIn(svgcards.LIGHT['bg'], light)
                self.assertIn(svgcards.DARK['bg'], dark)

    def test_clip_paths_inside_defs(self):
        # Qt SVG paints a bare <clipPath> child as a black shape.
        for s in svgcards.sections(spec()):
            with self.subTest(s['name']):
                root = ET.fromstring(s['svg'])
                ns = '{http://www.w3.org/2000/svg}'
                self.assertEqual(root.findall(f'{ns}clipPath'), [])

    def test_flow_has_motion_guard(self):
        how = next(s for s in svgcards.sections(spec()) if s['name'] == 'how')
        self.assertIn('prefers-reduced-motion', how['svg'])
        self.assertIn('@keyframes hi', how['svg'])

    def test_escapes_xml(self):
        ex = spec()
        ex['terms'][0]['a'] = 'a < b & c > d'
        terms = next(s for s in svgcards.sections(ex) if s['name'] == 'terms')
        ET.fromstring(terms['svg'])
        self.assertIn('a &lt; b &amp; c &gt; d', terms['svg'])

    def test_height_grows_with_text(self):
        def height(ex):
            svg = next(s for s in svgcards.sections(ex) if s['name'] == 'hero')['svg']
            return float(ET.fromstring(svg).get('viewBox').split()[3])
        short, long = spec(), spec()
        short['lead'] = ['Short.']
        long['lead'] = ['word ' * 110]
        self.assertGreater(height(long), height(short))

    def test_wrap_respects_width(self):
        lines = svgcards.wrap('alpha beta gamma delta epsilon zeta eta theta', 120, 14)
        self.assertGreater(len(lines), 1)
        for line in lines:
            text = ' '.join(w for w, _, _ in line)
            self.assertLessEqual(svgcards.text_w(text, 14), 120 + 1e-6 if len(line) > 1 else 1e9)

    def test_inline_spacing(self):
        line = svgcards.wrap('runs `render`, then **5** steps', 1000, 14)[0]
        out = svgcards.tspans(line)
        self.assertIn('runs <tspan class="c">render</tspan>, then <tspan class="b">5</tspan> steps', out)

    def test_svg_desc_matches_spec(self):
        ex = spec()
        secs = {s['name']: s['svg'] for s in svgcards.sections(ex)}
        self.assertIn('inspect -&gt; outline -&gt; render -&gt; draft -&gt; verify', secs['how'])
        self.assertIn('Section', secs['output'])
        self.assertIn('SVG card renderer', secs['part-2'])

    def test_body_paths_and_nav(self):
        brief = {'target': 'docs/README.md', 'assets': 'docs/assets/readme',
                 'install': {'command': 'x'}, 'removal': {'na': 'hosted'}, 'explainer': spec()}
        out = svgcards.body(brief, svgcards.sections(spec()))
        self.assertIn('](assets/readme/hero.svg)', out)
        self.assertIn('[Install](#install)', out)
        self.assertIn('[Getting started](#getting-started)', out)
        self.assertNotIn('[Uninstall]', out)
        self.assertNotIn('<details>', out)
        self.assertNotIn('<summary>md</summary>', out)


if __name__ == '__main__':
    unittest.main()
