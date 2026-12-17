import struct
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parent.parent
SCRIPT = SKILL_DIR / 'scripts' / 'readmeflow.py'

sys.path.insert(0, str(SKILL_DIR / 'scripts'))
import readmeflow  # noqa: E402


def make_png(w=1200, h=720, pad=0):
    return b'\x89PNG\r\n\x1a\n' + struct.pack('>I', 13) + b'IHDR' + struct.pack('>II', w, h) + b'\x00' * pad


def make_gif(w=640, h=360):
    return b'GIF89a' + struct.pack('<HH', w, h) + b'\x00' * 4


def make_webp(w=800, h=500):
    return b'RIFF\x16\x00\x00\x00WEBPVP8X' + b'\x00' * 8 + (w - 1).to_bytes(3, 'little') + (h - 1).to_bytes(3, 'little')


def make_jpeg(w=900, h=600):
    return b'\xff\xd8\xff\xc0\x00\x0b\x08' + struct.pack('>HH', h, w) + b'\x00\x00'


SAMPLE_README = """<picture><img src="docs/assets/readme/hero.svg" alt="demo" width="100%"></picture>

**demo** keeps long sessions concise without losing decisions.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/readme/proof-dark.png">
  <img src="docs/assets/readme/proof.png" alt="Side-by-side comparison" width="100%">
</picture>

## Why demo

- **Deterministic state:** Compiles a typed ledger into a clean session.
- **Higher recall:** Keeps 68/68 facts vs 62/68 for the baseline.

| Probe | demo | Baseline |
|---|---|---|
| Total | **68/68 (100%)** | 62/68 (91.2%) |

## Quick start

```bash
gh repo clone user/demo && cd demo
npm ci && npm run build
```

See [docs](docs/guide.md).
"""


class ReadmeflowTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        (self.root / 'docs').mkdir()
        (self.root / 'docs' / 'guide.md').write_text('# Guide\n', encoding='utf-8')

    def tearDown(self):
        self._tmp.cleanup()

    def run_cli(self, *args):
        return subprocess.run(
            [sys.executable, str(SCRIPT), '--root', str(self.root), *args],
            capture_output=True, text=True,
        )

    def ok(self, *args):
        res = self.run_cli(*args)
        self.assertEqual(res.returncode, 0, res.stderr)
        return res

    def refused(self, *args, contains=''):
        res = self.run_cli(*args)
        self.assertEqual(res.returncode, 1, res.stdout)
        self.assertIn(contains, res.stderr)
        return res

    def prepare_valid(self):
        self.ok('hero', '--project', 'demo', '--tag', 'CLI', '--tagline', 'Concise session continuity.')
        assets = self.root / 'docs' / 'assets' / 'readme'
        (assets / 'proof.png').write_bytes(make_png(1200, 720))
        (assets / 'proof-dark.png').write_bytes(make_png(1200, 720))
        (self.root / 'README.md').write_text(SAMPLE_README, encoding='utf-8')

    def test_hero_renders_lints_and_cleans_legacy_svgs(self):
        assets = self.root / 'docs' / 'assets' / 'readme'
        assets.mkdir(parents=True)
        for legacy in ('divider.svg', 'flow.svg', 'part-1.svg', 'terms.svg', 'start-install.svg'):
            (assets / legacy).write_text('<svg/>', encoding='utf-8')
        (assets / 'stale.svg').write_text(f'{readmeflow.GENERATED_MARK}\n<svg/>', encoding='utf-8')
        (assets / 'custom.svg').write_text('<svg/>', encoding='utf-8')
        (assets / 'proof.png').write_bytes(make_png())

        out = self.ok('hero', '--project', 'demo', '--tag', 'TOOL', '--tagline', 'Fast and clear.').stdout
        self.assertIn('docs/assets/readme/hero.svg', out)
        names = sorted(p.name for p in assets.iterdir())
        self.assertEqual(names, ['custom.svg', 'hero.svg', 'proof.png'])

    def test_hero_rejects_non_ascii_and_over_cap(self):
        self.refused('hero', '--project', 'café', '--tagline', 'ok', contains='non-ASCII')
        self.refused('hero', '--project', 'demo', '--tagline', 'x' * 121, contains='> 120')
        self.refused('hero', '--project', 'demo', '--tag', 'x' * 33, contains='> 32')

    def test_verify_passes_valid_readme_without_tradeoffs_or_alternatives(self):
        self.prepare_valid()
        res = self.ok('verify')
        self.assertIn('PASS: README.md', res.stdout)
        self.assertIn('images=2', res.stdout)
        self.assertIn('svgs=1', res.stdout)

    def test_verify_allows_badges_but_requires_picture_for_content_images(self):
        self.prepare_valid()
        readme = self.root / 'README.md'
        text = readme.read_text(encoding='utf-8')
        badged = text.replace('**demo**', '[![CI](https://example.com/ci.svg)](https://example.com)\n\n**demo**')
        readme.write_text(badged, encoding='utf-8')
        self.ok('verify')

        readme.write_text(text + '\n![raw](docs/assets/readme/proof.png)\n', encoding='utf-8')
        self.refused('verify', contains='wrap image')

        readme.write_text(text + '\n<img src="docs/assets/readme/proof.png" alt="raw">\n', encoding='utf-8')
        self.refused('verify', contains='wrap <img> in <picture>')

    def test_verify_raster_formats_and_limits(self):
        self.prepare_valid()
        assets = self.root / 'docs' / 'assets' / 'readme'
        samples = {
            'ok.png': (make_png(1200, 720), ('png', 1200, 720)),
            'ok.gif': (make_gif(640, 360), ('gif', 640, 360)),
            'ok.webp': (make_webp(800, 500), ('webp', 800, 500)),
            'ok.jpg': (make_jpeg(900, 600), ('jpeg', 900, 600)),
        }
        for fname, (raw, expected) in samples.items():
            p = assets / fname
            p.write_bytes(raw)
            self.assertEqual(readmeflow.raster_info(p), expected)

        (assets / 'narrow.png').write_bytes(make_png(320, 200))
        (assets / 'huge.png').write_bytes(make_png(800, 600, pad=510_000))
        (assets / 'corrupt.png').write_bytes(b'not an image')

        readme = self.root / 'README.md'
        for fname, needle in (
            ('narrow.png', 'width 320px < 400px'),
            ('huge.png', 'bytes > 500000'),
            ('corrupt.png', 'corrupt raster image'),
        ):
            with self.subTest(fname):
                readme.write_text(SAMPLE_README.replace('proof.png', fname), encoding='utf-8')
                self.refused('verify', contains=needle)

    def test_verify_readme_lints(self):
        self.prepare_valid()
        readme = self.root / 'README.md'
        good = readme.read_text(encoding='utf-8')
        cases = {
            'non-ASCII': good + '\nextra — dash\n',
            'placeholder': good + '\n{TODO}\n',
            'missing local target': good + '\n[broken](docs/gone.md)\n',
            'Quick start': good.replace('## Quick start', '## Setup'),
            'Why': good.replace('## Why demo', '## Overview'),
            'leading `$ `': good.replace('gh repo clone', '$ gh repo clone'),
        }
        for needle, text in cases.items():
            with self.subTest(needle):
                readme.write_text(text, encoding='utf-8')
                self.refused('verify', contains=needle)

    def test_details_tags_must_be_balanced(self):
        self.prepare_valid()
        readme = self.root / 'README.md'
        base = readme.read_text(encoding='utf-8')

        readme.write_text(base + '\n</details>\n', encoding='utf-8')
        self.refused('verify', contains='unmatched </details>')

        readme.write_text(base + '\n<details><summary>x</summary>\n\nnote\n', encoding='utf-8')
        self.refused('verify', contains='unclosed <details>')

        readme.write_text(base + '\n<details>\n<summary>x</summary>\n\nnote\n</details>\n', encoding='utf-8')
        self.ok('verify')

    def test_root_flag_accepted_before_or_after_subcommand(self):
        self.prepare_valid()
        for args in (['--root', str(self.root), 'verify'], ['verify', '--root', str(self.root)]):
            with self.subTest(args=args):
                res = subprocess.run(
                    [sys.executable, str(SCRIPT), *args],
                    capture_output=True, text=True,
                )
                self.assertEqual(res.returncode, 0, res.stderr)
                self.assertIn('PASS: README.md', res.stdout)
        res = subprocess.run(
            [sys.executable, str(SCRIPT), 'hero', '--root', str(self.root), '--project', 'demo', '--tagline', 'ok'],
            capture_output=True, text=True,
        )
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertTrue((self.root / 'docs/assets/readme/hero.svg').is_file())

    def test_heading_order_enforced(self):
        self.prepare_valid()
        readme = self.root / 'README.md'
        text = readme.read_text(encoding='utf-8')
        why = text.index('## Why demo')
        qs = text.index('## Quick start')
        swapped = text[:why] + text[qs:] + '\n' + text[why:qs]
        readme.write_text(swapped, encoding='utf-8')
        self.refused('verify', contains='must appear before')

    def test_prose_word_budget_warn_fail_and_exclusions(self):
        self.prepare_valid()
        readme = self.root / 'README.md'
        base = readme.read_text(encoding='utf-8')

        readme.write_text(base + '\n' + ('word ' * 420) + '\n', encoding='utf-8')
        res = self.ok('verify')
        self.assertIn('warning: prose word count', res.stderr)

        readme.write_text(base + '\n' + ('word ' * 650) + '\n', encoding='utf-8')
        self.refused('verify', contains='prose word count')

        excluded = (
            '\n```text\n' + ('code ' * 700) + '\n```\n\n'
            '| Col | Val |\n|---|---|\n' + ('| a | ' + ('cell ' * 20) + '|\n') * 30 + '\n'
            '<details>\n<summary>Long notes</summary>\n\n' + ('detail ' * 700) + '\n\n</details>\n'
        )
        readme.write_text(base + excluded, encoding='utf-8')
        res_ok = self.ok('verify')
        self.assertEqual(res_ok.stderr, '')

    def test_referenced_bad_svg_is_linted(self):
        self.prepare_valid()
        bad = self.root / 'docs/assets/readme/extra.svg'
        bad.write_text('<svg xmlns="http://www.w3.org/2000/svg"><script/></svg>', encoding='utf-8')
        readme = self.root / 'README.md'
        readme.write_text(
            SAMPLE_README + '\n<picture><img src="docs/assets/readme/extra.svg" alt="x"></picture>\n',
            encoding='utf-8',
        )
        self.refused('verify', contains='<script> not allowed')


if __name__ == '__main__':
    unittest.main()
