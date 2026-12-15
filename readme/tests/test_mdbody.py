import json
import re
import struct
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'scripts'))
import mdbody  # noqa: E402
import schema  # noqa: E402

FIX = Path(__file__).resolve().parent / 'fixtures' / 'brief.json'


def load_brief(**overrides):
    data = json.loads(FIX.read_text(encoding='utf-8'))
    data.update(overrides)
    return data


def make_png(w, h, pad=0):
    return b'\x89PNG\r\n\x1a\n' + struct.pack('>I', 13) + b'IHDR' + struct.pack('>II', w, h) + b'\x00' * pad


def make_gif(w, h):
    return b'GIF89a' + struct.pack('<HH', w, h) + b'\x00' * 4


def make_webp(w, h):
    return b'RIFF\x16\x00\x00\x00WEBPVP8X' + b'\x00' * 8 + (w - 1).to_bytes(3, 'little') + (h - 1).to_bytes(3, 'little')


def make_jpeg(w, h):
    return b'\xff\xd8\xff\xc0\x00\x0b\x08' + struct.pack('>HH', h, w) + b'\x00\x00'


class MdbodyTest(unittest.TestCase):
    def test_fixture_valid(self):
        self.assertEqual(schema.validate_brief(load_brief()), [])

    def test_validate_caps_ascii_and_positioning(self):
        b = load_brief()
        b['pitch'] = 'café'
        b['prior'] = {'pitch': 'old', 'why': 'old why'}
        b['positioning']['prior_decision'] = ''
        b['positioning']['trade_offs'] = []
        b['positioning']['alternatives'] = []
        b['badges'] = [{'label': f'b{i}', 'img': 'https://example.com/b.svg'} for i in range(5)]
        b['start']['install'] = {'command': 'x', 'na': 'y', 'lang': 'bash', 'note': ''}
        errors = '\n'.join(schema.validate_brief(b))
        self.assertIn('non-ASCII', errors)
        self.assertIn('positioning.prior_decision is empty', errors)
        self.assertIn('positioning.trade_offs needs 1-3', errors)
        self.assertIn('positioning.alternatives needs 1-3', errors)
        self.assertIn('brief.badges needs 0-4', errors)
        self.assertIn('start.install needs exactly one', errors)

    def test_raster_info_and_proof_validation(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / 'SKILL.md').write_text('x', encoding='utf-8')
            (root / 'scripts').mkdir()
            (root / 'scripts' / 'readmeflow.py').write_text('x', encoding='utf-8')
            assets = root / 'docs' / 'assets' / 'readme'
            assets.mkdir(parents=True)

            samples = {
                'ok.png': (make_png(1200, 720), ('png', 1200, 720)),
                'ok.gif': (make_gif(640, 360), ('gif', 640, 360)),
                'ok.webp': (make_webp(800, 500), ('webp', 800, 500)),
                'ok.jpg': (make_jpeg(900, 600), ('jpeg', 900, 600)),
            }
            for fname, (raw, expected) in samples.items():
                p = assets / fname
                p.write_bytes(raw)
                self.assertEqual(schema.raster_info(p), expected)
                b = load_brief(proof={'kind': 'image', 'file': f'docs/assets/readme/{fname}', 'alt': 'Live run'})
                self.assertEqual(schema.validate_brief(b, root), [], fname)

            (assets / 'narrow.png').write_bytes(make_png(320, 200))
            (assets / 'huge.png').write_bytes(make_png(800, 600, pad=510_000))
            (assets / 'corrupt.png').write_bytes(b'not an image')

            bad_cases = [
                ('docs/assets/readme/missing.png', 'image not found'),
                ('docs/assets/readme/narrow.png', 'width 320px < 400px'),
                ('docs/assets/readme/huge.png', 'bytes > 500000'),
                ('docs/assets/readme/corrupt.png', 'corrupt raster image'),
            ]
            for rel, needle in bad_cases:
                with self.subTest(needle):
                    b = load_brief(proof={'kind': 'image', 'file': rel, 'alt': 'Shot'})
                    self.assertIn(needle, '\n'.join(schema.validate_brief(b, root)))

    def test_seven_dimensions_layout(self):
        b = load_brief()
        body = mdbody.body(b)
        self.assertTrue(body.startswith('<picture><img src="docs/assets/readme/hero.svg" alt="readme" width="100%"></picture>'))
        self.assertIn('[![Python 3.9+](https://img.shields.io/badge/python-3.9%2B-blue)](https://www.python.org/)', body)
        self.assertIn(b['pitch'], body)
        self.assertIn('$ python3 scripts/readmeflow.py verify\n\nPASS: README.md', body)
        self.assertLess(body.index('$ python3 scripts/readmeflow.py verify'), body.index('## Why readme'))
        self.assertIn('**Trade-offs**', body)
        self.assertIn('**Alternatives**', body)
        self.assertIn('- **Sphinx / MkDocs** - Choose when you need multi-page API documentation', body)
        self.assertIn('**Requires:** Python 3.9+ (standard library only)', body)
        self.assertIn('### Install', body)
        self.assertIn('### First run', body)
        self.assertIn('<summary>Uninstall</summary>', body)
        self.assertIn('## Reference', body)
        self.assertIn('### Commands', body)
        self.assertIn('<summary>Run against another directory</summary>', body)
        self.assertIn('## Troubleshooting', body)
        self.assertIn('- **verify fails with non-ASCII:**', body)
        self.assertIn('## Status & docs', body)
        self.assertIn('<sub>Derived from SKILL.md and scripts/.</sub>', body)

    def test_image_proof_light_and_dark_picture(self):
        single = load_brief(proof={
            'kind': 'image',
            'file': 'docs/assets/readme/proof.png',
            'alt': 'Live output',
            'caption': 'Captured via Playwright.',
        })
        body_single = mdbody.body(single)
        self.assertIn('<picture><img src="docs/assets/readme/proof.png" alt="Live output" width="100%"></picture>', body_single)
        self.assertIn('*Captured via Playwright.*', body_single)

        paired = load_brief(proof={
            'kind': 'image',
            'file': 'docs/assets/readme/proof.png',
            'dark_file': 'docs/assets/readme/proof-dark.png',
            'alt': 'Theme-aware capture',
        })
        body_paired = mdbody.body(paired)
        self.assertIn('<source media="(prefers-color-scheme: dark)" srcset="docs/assets/readme/proof-dark.png">', body_paired)
        self.assertIn('<img src="docs/assets/readme/proof.png" alt="Theme-aware capture" width="100%">', body_paired)

    def test_unverified_alerts(self):
        b = load_brief(unverified=['proof', 'install', 'removal'])
        body = mdbody.body(b)
        self.assertIn('Untested: this output was not captured from a live run', body)
        self.assertEqual(body.count('> [!WARNING]'), 3)
        self.assertNotIn('[!WARNING]', mdbody.body(load_brief(unverified=[])))

    def test_optional_sections_omitted(self):
        b = load_brief(
            badges=[],
            proof=None,
            reference=None,
            more=None,
            troubleshooting=None,
            status='',
            links=None,
            footer='',
        )
        b['start']['prereq'] = ''
        b['start']['install'] = {'command': '', 'na': 'No install needed.', 'lang': 'bash', 'note': ''}
        b['start']['removal'] = {'command': '', 'na': 'Stateless.', 'lang': 'bash', 'note': ''}
        self.assertEqual(schema.validate_brief(b), [])
        body = mdbody.body(b)
        self.assertEqual(re.findall(r'^## (.+)$', body, re.M), ['Why readme', 'Quick start'])
        self.assertNotIn('### Install', body)
        self.assertNotIn('Uninstall', body)
        self.assertNotIn('<sub>', body)

    def test_fence_avoids_backticks(self):
        self.assertTrue(mdbody.fence('a ``` b', 'md').startswith('````md'))

    def test_only_hero_svg_is_generated(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            files = mdbody.expected(root, load_brief())
            svgs = [p.name for p in files if p.suffix == '.svg']
            self.assertEqual(svgs, ['hero.svg'])


if __name__ == '__main__':
    unittest.main()
