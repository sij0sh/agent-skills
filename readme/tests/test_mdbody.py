import json
import re
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'scripts'))
import mdbody  # noqa: E402
import svgvalidate  # noqa: E402
from svglint import fatal, lint_svg  # noqa: E402

FIX = Path(__file__).resolve().parent / 'fixtures'


def spec():
    return json.loads((FIX / 'explainer.json').read_text())


def brief(**extra):
    b = {'target': 'README.md', 'assets': 'docs/assets/readme', 'explainer': spec(),
         'install': {'command': 'ln -s "$PWD" ~/.agents/skills/readme', 'prereq': 'Python 3.9+',
                     'note': 'Symlink the skill.'},
         'first_use': {'command': 'python3 readmeflow.py init', 'expected': 'brief:'},
         'removal': {'command': 'rm ~/.agents/skills/readme'}, 'unverified': []}
    b.update(extra)
    return b


class MdbodyTest(unittest.TestCase):
    def test_fixture_valid(self):
        self.assertEqual(svgvalidate.validate_brief(brief()), [])

    def test_validate_reports_caps_and_ascii(self):
        ex = spec()
        ex['terms'] = ex['terms'][:1]
        ex['lead'][0] = 'café'
        errors = '\n'.join(svgvalidate.validate(ex))
        self.assertIn('terms needs 2-8', errors)
        self.assertIn('non-ASCII', errors)

    def test_prose_is_markdown_not_svg(self):
        b = brief()
        body = mdbody.body(b)
        files = mdbody.svgs(b)
        self.assertEqual(sorted(files), ['flow', 'hero'])
        ex = b['explainer']
        for text in [ex['lead'][0], ex['terms'][0]['a'], ex['parts']['items'][0]['what'],
                     ex['how']['steps'][0]['body']]:
            self.assertIn(text, body)
            self.assertFalse(any(text in svg for svg in files.values()), text)
        self.assertIn('| ', body)  # reference tables are GFM tables
        self.assertIn('### 1. ', body)
        self.assertIn(f'Source: `{ex["parts"]["items"][0]["file"]}`', body)

    def test_images_are_unlinked_pictures(self):
        body = mdbody.body(brief(chrome={'dividers': True}))
        self.assertNotIn('<a>', body)
        imgs = re.findall(r'<img [^>]+>', body)
        self.assertTrue(imgs)
        for line in body.splitlines():
            if '<img' in line:
                self.assertTrue(line.startswith('<picture><img ') and line.endswith('</picture>'), line)

    def test_alerts(self):
        body = mdbody.body(brief(unverified=['install']))
        self.assertIn('> [!TIP]\n> **The key idea:**', body)
        self.assertIn('> [!NOTE]', body)
        self.assertIn('> [!WARNING]', body)
        self.assertIn('**Requires:** Python 3.9+', body)
        self.assertNotIn('[!WARNING]', mdbody.body(brief()))

    def test_getting_started_fences_and_na(self):
        b = brief(removal={'command': '', 'na': 'Hosted.'})
        body = mdbody.body(b)
        gs = body[body.index('## Getting started'):]
        self.assertIn('### 1. Install', gs)
        self.assertIn('### 2. First run', gs)
        self.assertNotIn('Uninstall', gs)
        self.assertIn('```bash\nln -s "$PWD" ~/.agents/skills/readme\n```', gs)
        self.assertIn('```text\nbrief:\n```', gs)

    def test_fence_avoids_backticks(self):
        self.assertTrue(mdbody.fence('a ``` b', 'md').startswith('````md'))

    def test_nav_and_optional_sections(self):
        b = brief()
        for k in ('how', 'terms', 'output', 'reference', 'principles'):
            b['explainer'][k] = None
        self.assertEqual(svgvalidate.validate_brief(b), [])
        body = mdbody.body(b)
        self.assertEqual(re.findall(r'^## (.+)$', body, re.M), ['The parts', 'Getting started'])
        self.assertIn('[The parts](#the-parts) - [Getting started](#getting-started)', body)
        self.assertEqual(sorted(mdbody.svgs(b)), ['hero'])

    def test_visuals_land_in_their_slots(self):
        vis = json.loads((FIX / 'visuals.json').read_text())
        b = brief(visuals=vis)
        self.assertEqual(svgvalidate.validate_brief(b), [])
        body = mdbody.body(b)

        def at(name):
            return body.index(f'docs/assets/readme/{name}.svg')
        self.assertLess(body.index('## How it works'), at('pipeline'))
        self.assertLess(at('pipeline'), body.index('1. **inspect**'))
        self.assertLess(body.index('## The parts'), at('architecture'))
        self.assertLess(at('architecture'), body.index('### 1. '))
        self.assertLess(body.index('### 1. '), at('cycle'))
        self.assertLess(at('cycle'), body.index('**What it does.**'))
        self.assertLess(body.index('## Design principles'), at('before-after'))
        files = mdbody.svgs(b)
        for v in vis:
            self.assertIn(v['name'], files)
            self.assertEqual(fatal(lint_svg(files[v['name']], v['name'])), [])

    def test_file_visual_not_generated(self):
        vis = [{'name': 'custom', 'after': 'how', 'kind': 'file', 'alt': 'Custom diagram'}]
        b = brief(visuals=vis)
        self.assertEqual(svgvalidate.validate_brief(b), [])
        self.assertNotIn('custom', mdbody.svgs(b))
        self.assertIn('docs/assets/readme/custom.svg', mdbody.body(b))

    def test_visual_validation(self):
        bad = [
            ({'name': 'hero', 'after': 'how', 'kind': 'flow', 'alt': 'x', 'spec': {'steps': ['a', 'b']}}, 'name'),
            ({'name': 'part-1', 'after': 'how', 'kind': 'file', 'alt': 'x'}, 'old card name'),
            ({'name': 'x', 'after': 'nowhere', 'kind': 'file', 'alt': 'x'}, 'after must be'),
            ({'name': 'x', 'after': 'how', 'kind': 'pie', 'alt': 'x'}, 'kind must be'),
            ({'name': 'x', 'after': 'how', 'kind': 'bars', 'alt': 'x',
              'spec': {'items': [{'label': 'a', 'value': 1}, {'label': 'b', 'value': 2}]}}, 'source is empty'),
            ({'name': 'x', 'after': 'how', 'kind': 'graph', 'alt': 'x',
              'spec': {'columns': [[{'id': 'a', 'label': 'A'}], [{'id': 'b', 'label': 'B'}]],
                       'edges': [['b', 'a']]}}, 'left column to right'),
            ({'name': 'x', 'after': 'how', 'kind': 'flow', 'alt': 'x', 'spec': {'steps': ['a']}}, 'needs 2-6'),
        ]
        for v, needle in bad:
            with self.subTest(needle):
                self.assertIn(needle, '\n'.join(svgvalidate.validate_brief(brief(visuals=[v]))))
        ex = spec()
        ex['output'] = None
        b = brief(visuals=[{'name': 'x', 'after': 'output', 'kind': 'file', 'alt': 'x'}])
        b['explainer'] = ex
        self.assertIn('after must be', '\n'.join(svgvalidate.validate_brief(b)))

    def test_tone_lists_agree(self):
        import svgkit
        import svgrecipes
        self.assertEqual(svgvalidate.TONES, svgkit.TONES)
        self.assertEqual(set(svgvalidate.KINDS), set(svgrecipes.RECIPES))


if __name__ == '__main__':
    unittest.main()
