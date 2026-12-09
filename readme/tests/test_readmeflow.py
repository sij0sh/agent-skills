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
import svgcards  # noqa: E402

TAIL = """
## Install

```bash
ln -s "$PWD" ~/.agents/skills/readme
```

## Getting started

```bash
python3 ~/.agents/skills/readme/scripts/readmeflow.py start
```

```text
STEP: INSPECT
```

## Uninstall

```bash
rm ~/.agents/skills/readme
```
"""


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
        self.state = self.run_dir / 'workflow.json'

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

    def phase(self):
        return json.loads(self.state.read_text())['phase']

    def brief(self):
        return json.loads(self.brief_path.read_text())

    def update(self, **fields):
        b = self.brief()
        b.update(fields)
        self.brief_path.write_text(json.dumps(b))

    def fill_inspect(self):
        self.update(sources=['SKILL.md'],
                    install={'command': 'ln -s "$PWD" ~/.agents/skills/readme', 'na': ''},
                    first_use={'command': 'python3 ~/.agents/skills/readme/scripts/readmeflow.py start',
                               'expected': 'STEP: INSPECT'},
                    removal={'command': 'rm ~/.agents/skills/readme', 'na': ''})

    def fill_outline(self):
        self.update(explainer=json.loads(FIXTURE.read_text()))

    def readme(self):
        return self.body.read_text() + TAIL

    def to(self, step):
        self.ok('start')
        if step == 'inspect':
            return
        self.fill_inspect()
        self.ok('done')
        if step == 'outline':
            return
        self.fill_outline()
        self.ok('done')
        if step == 'render':
            return
        self.ok('render', script=SVGCARDS)
        self.ok('done')
        if step == 'draft':
            return
        (self.root / 'README.md').write_text(self.readme())
        self.ok('done')

    # --- flow ---

    def test_start_writes_state_and_skeleton(self):
        out = self.ok('start')
        self.assertIn('STEP: INSPECT', out)
        self.assertEqual(self.brief()['target'], 'README.md')
        self.assertIn('explainer', self.brief())
        self.assertEqual(self.phase(), 'inspect')

    def test_status_requires_run(self):
        self.refused('status', contains='No workflow')

    def test_status_shows_step(self):
        self.ok('start')
        self.assertIn('STEP: INSPECT', self.ok('status'))

    def test_full_run(self):
        self.to('verify')
        out = self.ok('done')
        self.assertIn('DONE', out)
        self.assertFalse(self.run_dir.exists())
        self.assertFalse((self.root / '.agents').exists())
        self.assertTrue((self.root / 'docs/assets/readme/hero.svg').is_file())

    def test_render_prompt_names_command(self):
        self.to('render')
        self.assertIn('svgcards.py', self.ok('status'))

    # --- refusals ---

    def test_inspect_refuses_empty(self):
        self.ok('start')
        self.refused('done', contains='sources')

    def test_inspect_refuses_both_command_and_na(self):
        self.ok('start')
        self.fill_inspect()
        self.update(install={'command': 'x', 'na': 'y'})
        self.refused('done', contains='exactly one')

    def test_outline_refuses_skeleton(self):
        self.to('outline')
        self.refused('done', contains='explainer.title is empty')

    def test_outline_refuses_missing_part_file(self):
        self.to('outline')
        self.fill_outline()
        (self.root / 'scripts' / 'svgcards.py').unlink()
        self.refused('done', contains='file not found: scripts/svgcards.py')

    def test_outline_refuses_over_cap(self):
        self.to('outline')
        ex = json.loads(FIXTURE.read_text())
        ex['how']['steps'][0]['name'] = 'x' * 40
        self.update(explainer=ex)
        self.refused('done', contains='chars > 16')

    def test_non_ascii_brief_refused(self):
        self.to('outline')
        ex = json.loads(FIXTURE.read_text())
        ex['title'] = 'readme — 101'
        self.update(explainer=ex)
        self.refused('done', contains='non-ASCII')

    def test_render_refuses_missing_and_stale(self):
        self.to('render')
        self.refused('done', contains='stale')
        self.ok('render', script=SVGCARDS)
        ex = self.brief()['explainer']
        ex['title'] = 'Changed title'
        self.update(explainer=ex)
        self.refused('done', contains='hero.svg')

    def test_render_removes_old_parts(self):
        self.to('render')
        self.ok('render', script=SVGCARDS)
        ex = self.brief()['explainer']
        ex['parts']['items'] = ex['parts']['items'][:1]
        self.update(explainer=ex)
        self.ok('render', script=SVGCARDS)
        self.assertFalse((self.root / 'docs/assets/readme/part-2.svg').exists())
        self.ok('done')

    def test_draft_requires_readme(self):
        self.to('draft')
        self.refused('done', contains='README not found')

    def test_verify_lints(self):
        self.to('verify')
        readme = self.root / 'README.md'
        good = self.readme()
        cases = {
            'non-ASCII': good + '\nby hand —\n',
            'placeholder': good + '\n{TODO}\n',
            'missing link': good + '\n[x](docs/gone.md)\n',
            'verbatim': good.replace('rm ~/.agents/skills/readme', 'rm ~/.agents/skills/other'),
            'Uninstall': good.replace('## Uninstall', '## Bye'),
            'Getting started': good.replace('## Getting started', '## Try'),
            'body.md': good.replace('## Key terms', '## Terms'),
        }
        for needle, text in cases.items():
            with self.subTest(needle):
                readme.write_text(text)
                self.refused('done', contains=needle)

    def test_na_skips_heading(self):
        self.to('verify')
        b = self.brief()
        b['removal'] = {'command': '', 'na': 'Hosted service.'}
        self.brief_path.write_text(json.dumps(b))
        self.ok('render', script=SVGCARDS)
        text = self.body.read_text() + TAIL.split('## Uninstall')[0]
        (self.root / 'README.md').write_text(text)
        self.ok('done')

    def test_code_braces_not_placeholders(self):
        self.to('verify')
        (self.root / 'README.md').write_text(self.readme() + '\n```json\n{"a": 1}\n```\n\nSet `{name}` in config.\n')
        self.ok('done')


if __name__ == '__main__':
    unittest.main()
