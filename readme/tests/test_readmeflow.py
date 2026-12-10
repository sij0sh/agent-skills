import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parent.parent
SCRIPT = SKILL_DIR / 'scripts' / 'readmeflow.py'
FIXTURE = Path(__file__).resolve().parent / 'fixtures' / 'explainer.json'

sys.path.insert(0, str(SKILL_DIR / 'scripts'))
import readmeflow  # noqa: E402
import mdbody  # noqa: E402

TAIL = '\n<sub>Derived from the repo.</sub>\n'
EXAMPLE = SKILL_DIR / 'references' / 'examples' / 'custom-timeline.svg'
VISUALS = json.loads((FIXTURE.parent / 'visuals.json').read_text())


class ReadmeflowTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        (self.root / 'scripts').mkdir()
        for f in ('readmeflow.py', 'mdbody.py'):
            (self.root / 'scripts' / f).write_text('')
        self.run_dir = mdbody.run_dir(self.root)
        self.brief_path = mdbody.brief_path(self.root)
        self.body = mdbody.body_path(self.root)

    def tearDown(self):
        shutil.rmtree(self.run_dir, ignore_errors=True)
        self._tmp.cleanup()

    def run_cmd(self, script, *args):
        return subprocess.run([sys.executable, str(script), '--root', str(self.root), *args],
                              capture_output=True, text=True)

    def ok(self, *args):
        result = self.run_cmd(SCRIPT, *args)
        self.assertEqual(result.returncode, 0, result.stderr)
        return result.stdout

    def refused(self, *args, contains=''):
        result = self.run_cmd(SCRIPT, *args)
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertIn(contains, result.stderr)

    def brief(self):
        return json.loads(self.brief_path.read_text())

    def update(self, **fields):
        b = self.brief()
        b.update(fields)
        self.brief_path.write_text(json.dumps(b))

    def fill_brief(self):
        self.update(sources=['SKILL.md'],
                    install={'command': 'ln -s "$PWD" ~/.agents/skills/readme', 'na': ''},
                    first_use={'command': 'python3 ~/.agents/skills/readme/scripts/readmeflow.py init',
                               'expected': 'brief:'},
                    removal={'command': 'rm ~/.agents/skills/readme', 'na': ''},
                    explainer=json.loads(FIXTURE.read_text()))

    def readme(self):
        return self.body.read_text() + TAIL

    def prepare_valid(self):
        self.ok('init')
        self.fill_brief()
        self.ok('render')
        (self.root / 'README.md').write_text(self.readme())

    # --- flow ---

    def test_init_writes_skeleton_and_prints_paths(self):
        out = self.ok('init')
        self.assertIn(f'brief: {self.brief_path}', out)
        self.assertIn(f'body: {self.body}', out)
        self.assertEqual(self.brief()['target'], 'README.md')
        self.assertIn('explainer', self.brief())

    def test_verify_requires_init(self):
        self.refused('verify', contains='Run `init`')

    def test_full_run(self):
        self.prepare_valid()
        out = self.ok('verify')
        self.assertIn('PASS:', out)
        self.assertFalse(self.run_dir.exists())
        self.assertFalse((self.root / '.agents').exists())
        self.assertTrue((self.root / 'docs/assets/readme/hero.svg').is_file())

    # --- refusals ---

    def test_verify_refuses_empty(self):
        self.ok('init')
        self.refused('verify', contains='sources')

    def test_verify_refuses_both_command_and_na(self):
        self.ok('init')
        self.fill_brief()
        self.update(install={'command': 'x', 'na': 'y'})
        self.refused('verify', contains='exactly one')

    def test_verify_refuses_skeleton_explainer(self):
        self.ok('init')
        self.update(sources=['SKILL.md'],
                    install={'command': 'x', 'na': ''},
                    first_use={'command': 'y', 'expected': 'z'},
                    removal={'command': 'w', 'na': ''})
        self.refused('verify', contains='explainer.title is empty')

    def test_verify_refuses_missing_part_file(self):
        self.ok('init')
        self.fill_brief()
        (self.root / 'scripts' / 'mdbody.py').unlink()
        self.refused('verify', contains='file not found: scripts/mdbody.py')

    def test_verify_refuses_over_cap(self):
        self.ok('init')
        self.fill_brief()
        ex = json.loads(FIXTURE.read_text())
        ex['how']['steps'][0]['name'] = 'x' * 40
        self.update(explainer=ex)
        self.refused('verify', contains='chars > 16')

    def test_non_ascii_brief_refused(self):
        self.ok('init')
        self.fill_brief()
        ex = json.loads(FIXTURE.read_text())
        ex['title'] = 'readme — skill'
        self.update(explainer=ex)
        self.refused('verify', contains='non-ASCII')

    def test_verify_refuses_missing_and_stale_render(self):
        self.ok('init')
        self.fill_brief()
        self.refused('verify', contains='stale')
        self.ok('render')
        ex = self.brief()['explainer']
        ex['title'] = 'Changed title'
        self.update(explainer=ex)
        self.refused('verify', contains='hero.svg')
        ex['lead'][0] = 'Changed lead.'
        self.update(explainer=ex)
        self.refused('verify', contains='body.md')

    def test_render_removes_legacy_and_dropped_visuals(self):
        assets = self.root / 'docs/assets/readme'
        assets.mkdir(parents=True)
        for old in ('part-2.svg', 'terms.svg', 'start-install.svg'):
            (assets / old).write_text('<svg/>')
        (assets / 'screenshot.svg').write_text('<svg/>')
        self.ok('init')
        self.fill_brief()
        self.update(visuals=VISUALS[:2])
        self.ok('render')
        self.assertTrue((assets / 'architecture.svg').is_file())
        self.update(visuals=VISUALS[:1])
        self.ok('render')
        names = sorted(p.name for p in assets.glob('*.svg'))
        self.assertEqual(names, ['flow.svg', 'hero.svg', 'pipeline.svg', 'screenshot.svg'])

    def test_verify_requires_readme(self):
        self.ok('init')
        self.fill_brief()
        self.ok('render')
        self.refused('verify', contains='README not found')

    def test_verify_lints(self):
        self.prepare_valid()
        readme = self.root / 'README.md'
        good = self.readme()
        cases = {
            'non-ASCII': good + '\nby hand —\n',
            'placeholder': good + '\n{TODO}\n',
            'missing link': good + '\n[x](docs/gone.md)\n',
            'verbatim': good.replace('rm ~/.agents/skills/readme', 'rm ~/.agents/skills/other'),
            'docs/gone.svg': good + '\n<picture><img src="docs/gone.svg" alt="x"></picture>\n',
            'Getting started': good.replace('## Getting started', '## Try'),
            'body.md': good.replace('## Key terms', '## Terms'),
        }
        for needle, text in cases.items():
            with self.subTest(needle):
                readme.write_text(text)
                self.refused('verify', contains=needle)

    def test_na_skips_heading(self):
        self.prepare_valid()
        b = self.brief()
        b['removal'] = {'command': '', 'na': 'Hosted service.'}
        self.brief_path.write_text(json.dumps(b))
        self.ok('render')
        self.assertNotIn('Uninstall', self.readme())
        (self.root / 'README.md').write_text(self.readme())
        self.ok('verify')

    def test_heading_order(self):
        self.prepare_valid()
        text = self.readme()
        how = text.index('## How it works')
        terms = text.index('## Key terms')
        parts = text.index('## The parts')
        swapped = text[:how] + text[terms:parts] + text[how:terms] + text[parts:]
        lint = readmeflow.lint(self.root, self.brief())
        self.assertEqual(lint, [])
        (self.root / 'README.md').write_text(swapped)
        self.assertIn('must appear before', '\n'.join(readmeflow.lint(self.root, self.brief())))

    def test_unverified_needs_rerender(self):
        self.prepare_valid()
        b = self.brief()
        b['unverified'] = ['install']
        self.brief_path.write_text(json.dumps(b))
        self.refused('verify', contains='body.md')
        self.ok('render')
        (self.root / 'README.md').write_text(self.readme())
        self.assertIn('[!WARNING]', self.readme())
        self.ok('verify')

    def test_code_braces_not_placeholders(self):
        self.prepare_valid()
        (self.root / 'README.md').write_text(self.readme() + '\n```json\n{"a": 1}\n```\n\nSet `{name}` in config.\n')
        self.ok('verify')

    def test_omitting_how_and_terms_passes(self):
        self.ok('init')
        self.fill_brief()
        ex = json.loads(FIXTURE.read_text())
        ex['how'] = None
        ex['terms'] = None
        ex['parts']['items'][0]['badge'] = 'Verifier'
        self.update(explainer=ex)
        self.ok('render')
        self.assertFalse((self.root / 'docs/assets/readme/flow.svg').exists())
        self.assertNotIn('## Key terms', self.readme())
        (self.root / 'README.md').write_text(self.readme())
        self.ok('verify')

    # --- visuals ---

    def test_full_run_with_visuals_and_dividers(self):
        self.ok('init')
        self.fill_brief()
        self.update(visuals=VISUALS, chrome={'dividers': True})
        self.ok('render')
        (self.root / 'README.md').write_text(self.readme())
        out = self.ok('verify')
        self.assertIn('PASS:', out)
        for v in VISUALS:
            self.assertTrue((self.root / f'docs/assets/readme/{v["name"]}.svg').is_file())

    def test_file_visual_must_exist_lint_and_survive(self):
        self.ok('init')
        self.fill_brief()
        self.update(visuals=[{'name': 'custom', 'after': 'how', 'kind': 'file', 'alt': 'Custom'}])
        self.refused('verify', contains='custom` (kind file) missing')
        custom = self.root / 'docs/assets/readme/custom.svg'
        custom.parent.mkdir(parents=True)
        custom.write_text(EXAMPLE.read_text().replace('<desc id="d">', '<desc>').replace('role="img"', ''))
        self.ok('render')
        self.assertTrue(custom.is_file())
        (self.root / 'README.md').write_text(self.readme())
        self.refused('verify', contains='role="img"')
        custom.write_text(EXAMPLE.read_text())
        self.ok('render')
        self.ok('verify')
        self.assertTrue(custom.is_file())

    def test_unreferenced_svg_in_readme_is_linted(self):
        self.prepare_valid()
        bad = self.root / 'docs/assets/readme/extra.svg'
        bad.write_text('<svg xmlns="http://www.w3.org/2000/svg"><script/></svg>')
        (self.root / 'README.md').write_text(self.readme() + '\n<picture><img src="docs/assets/readme/extra.svg" alt="x"></picture>\n')
        self.refused('verify', contains='<script> not allowed')


if __name__ == '__main__':
    unittest.main()
