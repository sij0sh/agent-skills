import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parent.parent
SCRIPT = SKILL_DIR / 'scripts' / 'readmeflow.py'
SVGCARDS = SKILL_DIR / 'scripts' / 'svgcards.py'
FIXTURE = Path(__file__).resolve().parent / 'fixtures' / 'explainer.json'

sys.path.insert(0, str(SKILL_DIR / 'scripts'))
import readmeflow  # noqa: E402
import svgcards  # noqa: E402

TAIL = '\n<sub>Derived from the repo.</sub>\n'


class ReadmeflowTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        (self.root / 'scripts').mkdir()
        for f in ('readmeflow.py', 'svgcards.py'):
            (self.root / 'scripts' / f).write_text('')
        self.run_dir = svgcards.run_dir(self.root)
        self.brief_path = svgcards.brief_path(self.root)
        self.body = svgcards.body_path(self.root)

    def tearDown(self):
        shutil.rmtree(self.run_dir, ignore_errors=True)
        self._tmp.cleanup()

    def run_cmd(self, script, *args):
        return subprocess.run([sys.executable, str(script), '--root', str(self.root), *args],
                              capture_output=True, text=True)

    def ok(self, *args, script=SCRIPT):
        result = self.run_cmd(script, *args)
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
        self.ok('render', script=SVGCARDS)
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
        (self.root / 'scripts' / 'svgcards.py').unlink()
        self.refused('verify', contains='file not found: scripts/svgcards.py')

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
        self.ok('render', script=SVGCARDS)
        ex = self.brief()['explainer']
        ex['title'] = 'Changed title'
        self.update(explainer=ex)
        self.refused('verify', contains='hero.svg')

    def test_render_removes_old_parts(self):
        self.ok('init')
        self.fill_brief()
        self.ok('render', script=SVGCARDS)
        ex = self.brief()['explainer']
        ex['parts']['items'] = ex['parts']['items'][:1]
        self.update(explainer=ex)
        self.ok('render', script=SVGCARDS)
        self.assertFalse((self.root / 'docs/assets/readme/part-2.svg').exists())
        (self.root / 'README.md').write_text(self.readme())
        self.ok('verify')

    def test_verify_requires_readme(self):
        self.ok('init')
        self.fill_brief()
        self.ok('render', script=SVGCARDS)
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
            'docs/gone.svg': good + '\n<a><img src="docs/gone.svg" alt="x"></a>\n',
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
        self.ok('render', script=SVGCARDS)
        self.assertFalse((self.root / 'docs/assets/readme/start-uninstall.svg').exists())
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
        self.refused('verify', contains='start-install.svg')
        self.ok('render', script=SVGCARDS)
        (self.root / 'README.md').write_text(self.readme())
        self.assertIn('untested', (self.root / 'docs/assets/readme/start-install.svg').read_text())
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
        self.ok('render', script=SVGCARDS)
        self.assertFalse((self.root / 'docs/assets/readme/how.svg').exists())
        self.assertFalse((self.root / 'docs/assets/readme/terms.svg').exists())
        (self.root / 'README.md').write_text(self.readme())
        self.ok('verify')


if __name__ == '__main__':
    unittest.main()
