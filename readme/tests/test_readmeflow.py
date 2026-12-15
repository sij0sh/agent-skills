import json
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parent.parent
SCRIPT = SKILL_DIR / 'scripts' / 'readmeflow.py'
FIXTURE = Path(__file__).resolve().parent / 'fixtures' / 'brief.json'

sys.path.insert(0, str(SKILL_DIR / 'scripts'))
import readmeflow  # noqa: E402
import schema  # noqa: E402


def make_png(w=1200, h=720):
    return b'\x89PNG\r\n\x1a\n' + struct.pack('>I', 13) + b'IHDR' + struct.pack('>II', w, h)


class ReadmeflowTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        (self.root / 'SKILL.md').write_text('# readme\n', encoding='utf-8')
        (self.root / 'scripts').mkdir()
        (self.root / 'scripts' / 'readmeflow.py').write_text('# cli\n', encoding='utf-8')
        self.run_dir = schema.run_dir(self.root)
        self.brief_path = schema.brief_path(self.root)
        self.body_path = schema.body_path(self.root)

    def tearDown(self):
        shutil.rmtree(self.run_dir, ignore_errors=True)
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

    def read_brief(self):
        return json.loads(self.brief_path.read_text(encoding='utf-8'))

    def write_brief(self, data):
        self.brief_path.write_text(json.dumps(data, indent=2), encoding='utf-8')

    def fill_brief(self, **overrides):
        data = json.loads(FIXTURE.read_text(encoding='utf-8'))
        cur = self.read_brief()
        data['prior'] = cur.get('prior')
        if data['prior'] is not None and not data['positioning'].get('prior_decision'):
            data['positioning']['prior_decision'] = 'preserved'
        data.update(overrides)
        self.write_brief(data)
        return data

    def prepare_valid(self, **overrides):
        self.ok('init')
        self.fill_brief(**overrides)
        self.ok('render')
        (self.root / 'README.md').write_text(self.body_path.read_text(encoding='utf-8'), encoding='utf-8')

    # --- stateless lifecycle & prior continuity ---

    def test_init_greenfield_and_update_extracts_prior(self):
        res = self.ok('init')
        self.assertIn(f'brief: {self.brief_path}', res.stdout)
        self.assertIn(f'body: {self.body_path}', res.stdout)
        self.assertNotIn('prior:', res.stdout)
        self.assertIsNone(self.read_brief()['prior'])

        # Render a valid README, verify, then run init again to test stateless extraction.
        b = self.fill_brief()
        self.ok('render')
        (self.root / 'README.md').write_text(self.body_path.read_text(encoding='utf-8'), encoding='utf-8')
        self.ok('verify')

        res2 = self.ok('init')
        self.assertIn('prior: extracted', res2.stdout)
        prior = self.read_brief()['prior']
        self.assertIsNotNone(prior)
        self.assertEqual(prior['pitch'], b['pitch'])
        self.assertIn(b['positioning']['problem'], prior['why'])
        self.assertIn('**Trade-offs**', prior['why'])
        self.assertIn('**Alternatives**', prior['why'])

    def test_prior_requires_prior_decision(self):
        self.prepare_valid()
        self.ok('verify')

        self.ok('init')
        data = json.loads(FIXTURE.read_text(encoding='utf-8'))
        data['prior'] = self.read_brief()['prior']
        data['positioning']['prior_decision'] = ''
        self.write_brief(data)
        self.refused('render', contains='positioning.prior_decision is empty')

        data['positioning']['prior_decision'] = 'preserved'
        self.write_brief(data)
        self.ok('render')
        (self.root / 'README.md').write_text(self.body_path.read_text(encoding='utf-8'), encoding='utf-8')
        self.ok('verify')

    def test_full_run_terminal_and_image_proof(self):
        self.prepare_valid()
        out = self.ok('verify').stdout
        self.assertIn('PASS: README.md', out)
        self.assertIn('proof=terminal', out)
        self.assertFalse(self.run_dir.exists())
        self.assertTrue((self.root / 'docs/assets/readme/hero.svg').is_file())

        assets = self.root / 'docs/assets/readme'
        (assets / 'proof.png').write_bytes(make_png(1200, 720))
        (assets / 'proof-dark.png').write_bytes(make_png(1200, 720))
        self.prepare_valid(proof={
            'kind': 'image',
            'file': 'docs/assets/readme/proof.png',
            'dark_file': 'docs/assets/readme/proof-dark.png',
            'alt': 'App screenshot in light and dark mode',
        })
        out2 = self.ok('verify').stdout
        self.assertIn('proof=image', out2)
        self.assertFalse(self.run_dir.exists())
        self.assertIn('srcset="docs/assets/readme/proof-dark.png"', (self.root / 'README.md').read_text(encoding='utf-8'))

    # --- refusals & guardrails ---

    def test_verify_requires_init_and_readme(self):
        self.refused('verify', contains='Run `init`')
        self.ok('init')
        self.fill_brief()
        self.ok('render')
        self.refused('verify', contains='README not found')

    def test_verify_refuses_missing_evidence_and_links(self):
        self.ok('init')
        data = self.fill_brief()
        data['positioning']['evidence'].append('scripts/missing.py')
        data['links'].append({'label': 'Missing doc', 'path': 'docs/nope.md'})
        self.write_brief(data)
        res = self.refused('render', contains='positioning.evidence[2] not found')
        self.assertIn('brief.links[2].path not found', res.stderr)

    def test_verify_refuses_stale_render(self):
        self.ok('init')
        data = self.fill_brief()
        self.refused('verify', contains='stale')
        self.ok('render')
        data['tagline'] = 'Updated tagline'
        self.write_brief(data)
        self.refused('verify', contains='hero.svg')

    def test_verify_readme_lints(self):
        self.prepare_valid()
        readme = self.root / 'README.md'
        good = readme.read_text(encoding='utf-8')
        cases = {
            'non-ASCII': good + '\nextra — dash\n',
            'placeholder': good + '\n{TODO}\n',
            'missing local target': good + '\n[broken](docs/gone.md)\n',
            'body.md verbatim': good.replace('## Reference', '## Ref'),
            'Quick start': good.replace('## Quick start', '## Setup'),
            'start.removal.command': good.replace('rm ~/.agents/skills/readme', 'rm ~/.agents/skills/other'),
        }
        for needle, text in cases.items():
            with self.subTest(needle):
                readme.write_text(text, encoding='utf-8')
                self.refused('verify', contains=needle)

    def test_heading_order_enforced(self):
        self.prepare_valid()
        readme = self.root / 'README.md'
        text = readme.read_text(encoding='utf-8')
        why = text.index('## Why readme')
        qs = text.index('## Quick start')
        ref = text.index('## Reference')
        swapped = text[:why] + text[qs:ref] + text[why:qs] + text[ref:]
        readme.write_text(swapped, encoding='utf-8')
        errs, _ = readmeflow.lint_readme(self.root, self.read_brief())
        self.assertIn('must appear before', '\n'.join(errs))

    def test_prose_word_budget_warn_fail_and_exclusions(self):
        # 500 prose words: warns on stderr, still passes.
        self.prepare_valid()
        readme = self.root / 'README.md'
        base = readme.read_text(encoding='utf-8')
        readme.write_text(base + '\n' + ('word ' * 320) + '\n', encoding='utf-8')
        res = self.ok('verify')
        self.assertIn('warning: prose word count', res.stderr)

        # 700+ prose words: fails hard.
        self.prepare_valid()
        readme.write_text(base + '\n' + ('word ' * 600) + '\n', encoding='utf-8')
        self.refused('verify', contains='prose word count')

        # Words inside code fences and <details> do not count toward prose budget.
        self.prepare_valid()
        excluded = (
            '\n```text\n' + ('code ' * 700) + '\n```\n\n'
            '<details>\n<summary>Long notes</summary>\n\n' + ('detail ' * 700) + '\n\n</details>\n'
        )
        readme.write_text(base + excluded, encoding='utf-8')
        res_ok = self.ok('verify')
        self.assertEqual(res_ok.stderr, '')

    def test_render_cleans_legacy_svgs_keeps_proof_and_custom(self):
        assets = self.root / 'docs/assets/readme'
        assets.mkdir(parents=True)
        for legacy in ('divider.svg', 'flow.svg', 'part-1.svg', 'terms.svg', 'start-install.svg'):
            (assets / legacy).write_text('<svg/>', encoding='utf-8')
        (assets / 'stale-generated.svg').write_text(f'{schema.GENERATED_MARK}\n<svg/>', encoding='utf-8')
        (assets / 'custom.svg').write_text('<svg/>', encoding='utf-8')
        (assets / 'proof.png').write_bytes(make_png())

        self.ok('init')
        self.fill_brief()
        self.ok('render')
        names = sorted(p.name for p in assets.iterdir())
        self.assertEqual(names, ['custom.svg', 'hero.svg', 'proof.png'])

    def test_unreferenced_bad_svg_in_readme_is_linted(self):
        self.prepare_valid()
        bad = self.root / 'docs/assets/readme/extra.svg'
        bad.write_text('<svg xmlns="http://www.w3.org/2000/svg"><script/></svg>', encoding='utf-8')
        readme = self.root / 'README.md'
        readme.write_text(
            readme.read_text(encoding='utf-8') + '\n<picture><img src="docs/assets/readme/extra.svg" alt="x"></picture>\n',
            encoding='utf-8',
        )
        self.refused('verify', contains='<script> not allowed')


if __name__ == '__main__':
    unittest.main()
