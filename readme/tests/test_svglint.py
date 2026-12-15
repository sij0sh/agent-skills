import sys
import unittest
from pathlib import Path

SKILL = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(SKILL / 'scripts'))
import hero_svg  # noqa: E402
from svglint import fatal, lint_svg  # noqa: E402


def good(body='<rect x="0" y="0" width="10" height="10" class="card"/>', extra_css=''):
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 20" width="100%" '
        'role="img" aria-labelledby="t d">\n'
        '<title id="t">T</title>\n<desc id="d">D</desc>\n'
        '<style>\n'
        '.card{fill:#ffffff}\n'
        f'{extra_css}\n'
        '@media (prefers-color-scheme: dark){.card{fill:#161b22}}\n'
        '</style>\n'
        f'{body}\n</svg>\n'
    )


class SvglintTest(unittest.TestCase):
    def test_minimal_doc_is_clean(self):
        self.assertEqual(lint_svg(good()), [])

    def test_rules_trigger(self):
        g = good()
        cases = {
            'not valid XML': g.replace('</svg>', ''),
            'non-ASCII': g.replace('<title id="t">T', '<title id="t">T—'),
            'width="100%"': g.replace('width="100%"', 'width="880"', 1),
            'role="img"': g.replace('role="img"', ''),
            'missing <title>': g.replace('<title id="t">T</title>', ''),
            'var()': good(extra_css='.x{fill:var(--a)}'),
            '<clipPath> must sit inside <defs>': g.replace('</svg>', '<clipPath id="c"><rect/></clipPath></svg>'),
            '<script> not allowed': g.replace('</svg>', '<script>x</script></svg>'),
            '<foreignObject> not allowed': g.replace('</svg>', '<foreignObject/></svg>'),
            'event attribute': g.replace('class="card"', 'class="card" onclick="x"'),
            'external reference': g.replace('</svg>', '<use href="https://e.com/a.svg#x"/></svg>'),
            'reduced-motion': good(extra_css='@keyframes k{from{opacity:0}to{opacity:1}}'),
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

    def test_hero_variants_lint_clean_and_qt_safe(self):
        variants = [
            ('full', hero_svg.hero('envguard', 'CLI Tool', 'Validate .env files in CI before your app boots.')),
            ('no_tag', hero_svg.hero('envguard', '', 'Validate .env files in CI.')),
            ('title_only', hero_svg.hero('envguard')),
            ('wrapped', hero_svg.hero('A long project title that wraps onto a second line cleanly', 'Tool', 'Short tagline.')),
        ]
        for name, svg in variants:
            with self.subTest(name):
                self.assertEqual(lint_svg(svg, name), [])
                self.assertNotIn('var(', svg)
                self.assertIn('<defs><clipPath', svg)
                dark = svg.split('@media (prefers-color-scheme: dark){', 1)[1].split('\n}', 1)[0]
                self.assertNotIn('font-family', dark)
                self.assertIn(hero_svg.LIGHT['surface'], svg)
                self.assertIn(hero_svg.DARK['surface'], dark)


if __name__ == '__main__':
    unittest.main()
