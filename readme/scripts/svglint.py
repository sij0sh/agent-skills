"""Invariant lint for README SVGs (generated chrome, recipes, and agent-authored files).

  python3 svglint.py FILE.svg [...]   exit 1 on any error; warnings print but pass

Errors: XML, ASCII, root attrs, title/desc, var(), clipPath outside defs, unsafe
content, motion without a reduced-motion guard, no dark palette, prose budget, size.
Warnings (prefix `warning:`): estimated text overflow past the viewBox.
"""
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

from hero_svg import text_w

NS = '{http://www.w3.org/2000/svg}'
MAX_WORDS = 80
MAX_BYTES = 40_000
BANNED = ('script', 'foreignObject', 'image', 'iframe', 'object', 'embed')
EXTERNAL = re.compile(r'^\s*(https?:|//|data:|javascript:)', re.IGNORECASE)
VIEWBOX = re.compile(r'^0 0 (\d+(?:\.\d+)?) (\d+(?:\.\d+)?)$')


def _local(tag):
    return tag.split('}', 1)[-1]


def _overflow(root, vw, name):
    out = []
    for el in root.iter(f'{NS}text'):
        text = ''.join(el.itertext()).strip()
        if not text or el.get('x') is None:
            continue
        try:
            x, size = float(el.get('x')), float(el.get('font-size') or 14)
        except ValueError:
            continue
        cls = el.get('class') or ''
        tw = text_w(text, size, 'c' if 'mono' in cls else ('b' if ' b' in f' {cls}' else ''))
        left = x - tw / 2 if 'mid' in cls else (x - tw if 'end' in cls else x)
        if left < -1 or left + tw > vw + 1:
            out.append(f'warning: {name}: text may overflow viewBox: {text[:40]!r}')
    return out


def lint_svg(src, name='svg'):
    """src: SVG text or a Path. Returns a list of problems; `warning:` items are non-fatal."""
    if isinstance(src, Path):
        name, src = src.name, src.read_text(encoding='utf-8')
    errs = []
    if len(src.encode('utf-8')) > MAX_BYTES:
        errs.append(f'{name}: {len(src)} bytes > {MAX_BYTES}')
    bad = sorted({c for c in src if ord(c) > 127})
    if bad:
        errs.append(f'{name}: non-ASCII {"".join(bad)}')
    try:
        root = ET.fromstring(src)
    except ET.ParseError as error:
        return errs + [f'{name}: not valid XML: {error}']
    if root.tag != f'{NS}svg':
        return errs + [f'{name}: root must be <svg xmlns="http://www.w3.org/2000/svg">']
    vb = VIEWBOX.match(root.get('viewBox') or '')
    if not vb:
        errs.append(f'{name}: root needs viewBox="0 0 W H"')
    if root.get('width') != '100%':
        errs.append(f'{name}: root needs width="100%"')
    if root.get('role') != 'img':
        errs.append(f'{name}: root needs role="img"')
    for tag in ('title', 'desc'):
        el = root.find(f'{NS}{tag}')
        if el is None or not ''.join(el.itertext()).strip():
            errs.append(f'{name}: missing <{tag}> as a direct child of <svg>')
    if 'var(' in src:
        errs.append(f'{name}: CSS var() renders black in Qt SVG; use literal hex')
    parents = {c: p for p in root.iter() for c in p}
    for el in root.iter():
        tag = _local(el.tag)
        if tag in BANNED:
            errs.append(f'{name}: <{tag}> not allowed')
        if tag == 'clipPath':
            p = parents.get(el)
            while p is not None and _local(p.tag) != 'defs':
                p = parents.get(p)
            if p is None:
                errs.append(f'{name}: <clipPath> must sit inside <defs> (Qt SVG paints it black)')
        for k, v in el.attrib.items():
            key = _local(k)
            if key.lower().startswith('on'):
                errs.append(f'{name}: event attribute {key} not allowed')
            if key in ('href', 'src') and EXTERNAL.match(v):
                errs.append(f'{name}: external reference {v[:40]!r} not allowed')
    css = ''.join(''.join(s.itertext()) for s in root.iter(f'{NS}style'))
    if '@import' in css or re.search(r'url\(\s*["\']?(https?:|//)', css):
        errs.append(f'{name}: external CSS not allowed')
    if ('@keyframes' in css or '<animate' in src) and 'prefers-reduced-motion' not in css:
        errs.append(f'{name}: animation needs @media (prefers-reduced-motion: reduce)')
    if 'prefers-color-scheme: dark' not in css:
        errs.append(f'{name}: needs @media (prefers-color-scheme: dark) color overrides')
    words = sum(len(''.join(t.itertext()).split()) for t in root.iter(f'{NS}text'))
    if words > MAX_WORDS:
        errs.append(f'{name}: {words} words of <text> > {MAX_WORDS}; move prose to markdown')
    if vb:
        errs += _overflow(root, float(vb.group(1)), name)
    return errs


def fatal(problems):
    return [p for p in problems if not p.startswith('warning:')]


def main(argv):
    code = 0
    for arg in argv:
        for p in lint_svg(Path(arg)):
            print(p if p.startswith('warning:') else f'ERROR: {p}', file=sys.stderr)
            code = code or (0 if p.startswith('warning:') else 1)
    return code


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
