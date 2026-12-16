"""Language metadata and regex import resolvers for the fallback scanner."""
from __future__ import annotations

import json
import posixpath
import re
import sys
from pathlib import Path

# ------------------------------------------------------------------ manifests

PY_STDLIB = set(getattr(sys, "stdlib_module_names", set())) | set("""
abc argparse ast asyncio base64 collections concurrent configparser contextlib copy csv ctypes
dataclasses datetime decimal difflib enum errno fnmatch functools gc glob gzip hashlib heapq hmac
html http importlib inspect io itertools json logging math mimetypes multiprocessing operator os
pathlib pickle platform pprint queue random re secrets shlex shutil signal socket sqlite3 ssl
stat statistics string struct subprocess sys tempfile textwrap threading time tomllib traceback
types typing unittest urllib uuid warnings weakref xml zipfile zlib __future__
""".split())
RUST_STD = {"std", "core", "alloc", "proc_macro", "test"}


def _ext(rel):
    return posixpath.splitext(rel)[1]


def parse_cargo_name(toml_text):
    in_pkg = False
    for raw in re.split(r"\r?\n", toml_text):
        line = re.sub(r"#.*$", "", raw).strip()
        if line.startswith("["):
            in_pkg = line == "[package]"
            continue
        if in_pkg:
            m = re.match(r"^name\s*=\s*[\"']([^\"']+)[\"']", line)
            if m:
                return m.group(1).replace("-", "_")
    return None


def detect_project_meta(root, all_files, product_set):
    root = Path(root)
    meta = {
        "name": root.name,
        "version": None,
        "description": "",
        "externalDeps": set(),
        "declaredEntries": set(),
        "rustCratesByRoot": {},
        "rustRootsByCrate": {},
        "pyRoots": {"", "src"},
    }
    pkg_path = root / "package.json"
    if pkg_path.is_file():
        try:
            pkg = json.loads(pkg_path.read_text(encoding="utf-8", errors="replace"))
            meta["name"] = pkg.get("name", meta["name"])
            meta["version"] = pkg.get("version")
            meta["description"] = pkg.get("description") or ""
            for key in ("dependencies", "peerDependencies"):
                if isinstance(pkg.get(key), dict):
                    meta["externalDeps"].update(pkg[key].keys())
            raw_entries = []
            if isinstance(pkg.get("main"), str):
                raw_entries.append(pkg["main"])
            for key in ("bin", "exports"):
                val = pkg.get(key)
                if isinstance(val, str):
                    raw_entries.append(val)
                elif isinstance(val, dict):
                    raw_entries.extend(v for v in val.values() if isinstance(v, str))
            pi = pkg.get("pi")
            if isinstance(pi, dict) and isinstance(pi.get("extensions"), list):
                raw_entries.extend(x for x in pi["extensions"] if isinstance(x, str))
            for e in raw_entries:
                cand = re.sub(r"^\./", "", e)
                cand = re.sub(r"^dist/", "src/", cand)
                cand = re.sub(r"\.js$", ".ts", cand)
                if cand in product_set:
                    meta["declaredEntries"].add(cand)
        except (OSError, ValueError):
            pass

    for rel in product_set:
        if rel.endswith(".py"):
            meta["pyRoots"].add(posixpath.dirname(rel) or "")
    for rel in all_files:
        if posixpath.basename(rel) == "Cargo.toml":
            try:
                text = (root / rel).read_text(encoding="utf-8", errors="replace")
            except OSError:
                text = ""
            in_deps = False
            for raw in re.split(r"\r?\n", text):
                line = re.sub(r"#.*$", "", raw).strip()
                if line.startswith("["):
                    in_deps = line in ("[dependencies]", "[workspace.dependencies]")
                elif in_deps and "=" in line:
                    dep = line.split("=", 1)[0].strip().strip('"').strip("'")
                    if dep:
                        meta["externalDeps"].add(dep)
            crate_name = parse_cargo_name(text)
            directory = posixpath.dirname(rel)
            src_root = "src" if directory == "." else f"{directory}/src"
            if crate_name:
                meta["rustCratesByRoot"][src_root] = crate_name
                meta["rustRootsByCrate"][crate_name] = src_root
                if rel == "Cargo.toml" and not pkg_path.is_file():
                    meta["name"] = crate_name
            for entry in (f"{src_root}/main.rs", f"{src_root}/lib.rs"):
                if entry in product_set:
                    meta["declaredEntries"].add(entry)
        elif rel == "pyproject.toml":
            try:
                text = (root / rel).read_text(encoding="utf-8", errors="replace")
            except OSError:
                text = ""
            dep_section = False
            for raw in re.split(r"\r?\n", text):
                line = re.sub(r"#.*$", "", raw).strip()
                if line.startswith("["):
                    dep_section = "dependencies" in line
                    continue
                if dep_section:
                    mdep = re.match(r"^[\"\']?([A-Za-z0-9_.-]+)", line)
                    if mdep and "=" in line:
                        meta["externalDeps"].add(mdep.group(1))
            m = re.search(r'^\s*name\s*=\s*["\']([^"\']+)["\']', text, re.M)
            if m and not pkg_path.is_file():
                meta["name"] = m.group(1)
        elif rel.endswith("/__init__.py"):
            parent = posixpath.dirname(posixpath.dirname(rel))
            meta["pyRoots"].add("" if parent == "." else parent)
        elif rel.endswith("/__main__.py") and rel in product_set:
            meta["declaredEntries"].add(rel)
    return meta


# ------------------------------------------------------------------- resolvers

JS_PATTERNS = [
    re.compile(r"""\b(?:import|export)\s+(?:type\s+)?(?:[^"'`]*?\s+from\s+)?["']([^"']+)["']"""),
    re.compile(r"""\bimport\s*\(\s*["']([^"']+)["']\s*\)"""),
    re.compile(r"""\brequire\s*\(\s*["']([^"']+)["']\s*\)"""),
]


def resolve_js(from_file, source, product_set):
    clean = re.sub(r"/\*[\s\S]*?\*/", "", source)
    clean = re.sub(r"^\s*//.*$", "", clean, flags=re.M)
    local, external = set(), set()
    for pattern in JS_PATTERNS:
        for m in pattern.finditer(clean):
            spec = m.group(1)
            if spec.startswith("."):
                base = posixpath.normpath(posixpath.join(posixpath.dirname(from_file), spec))
                cands = [
                    base,
                    re.sub(r"\.js$", ".ts", base),
                    re.sub(r"\.mjs$", ".ts", base),
                ]
                cands += [f"{base}{s}" for s in ("", ".ts", ".tsx", ".js", ".mjs", "/index.ts", "/index.js")]
                hit = next((c for c in cands if c in product_set), None)
                if hit and hit != from_file:
                    local.add(hit)
            elif not spec.startswith("node:"):
                if spec.startswith("@"):
                    external.add("/".join(spec.split("/")[:2]))
                else:
                    external.add(spec.split("/")[0])
    return {"local": sorted(local), "external": sorted(external)}


def try_py_module(parts, roots, product_set):
    rel = "/".join(p for p in parts if p)
    if not rel:
        return None
    for r in roots:
        prefix = f"{r}/{rel}" if r else rel
        if f"{prefix}.py" in product_set:
            return f"{prefix}.py"
        if f"{prefix}/__init__.py" in product_set:
            return f"{prefix}/__init__.py"
    return None


def resolve_py(from_file, source, product_set, py_roots):
    clean = re.sub(r'"""[\s\S]*?"""|\'\'\'[\s\S]*?\'\'\'', "", source)
    clean = re.sub(r"#.*$", "", clean, flags=re.M)
    local, external = set(), set()
    roots = sorted(py_roots)

    for m in re.finditer(r"^\s*import\s+([^\n;]+)", clean, re.M):
        for part in m.group(1).split(","):
            mod = re.split(r"\s+as\s+", part.strip())[0].strip()
            if not mod:
                continue
            segs = mod.split(".")
            hit = try_py_module(segs, roots, product_set) or try_py_module(segs[:-1], roots, product_set)
            if hit and hit != from_file:
                local.add(hit)
            elif segs[0] and segs[0] not in PY_STDLIB:
                external.add(segs[0])

    for m in re.finditer(r"^\s*from\s+(\.+[\w.]*|[\w.]+)\s+import\s+(\([^)]+\)|[^\n;]+)", clean, re.M):
        raw_base = m.group(1).strip()
        names = []
        for s in re.sub(r"[()]", "", m.group(2)).split(","):
            name = re.split(r"\s+as\s+", s.strip())[0].strip()
            if name and name != "*":
                names.append(name)
        if raw_base.startswith("."):
            dots = len(re.match(r"^\.+", raw_base).group(0))
            directory = posixpath.dirname(from_file)
            for _ in range(1, dots):
                directory = posixpath.dirname(directory)
            base_segs = [s for s in raw_base[dots:].split(".") if s]
            rel_root = [""] if directory == "." else [directory]
            matched = False
            for name in names:
                sub = try_py_module(base_segs + [name], rel_root, product_set)
                if sub and sub != from_file:
                    local.add(sub)
                    matched = True
            if not matched:
                base_hit = try_py_module(base_segs, rel_root, product_set)
                if base_hit and base_hit != from_file:
                    local.add(base_hit)
        else:
            base_segs = raw_base.split(".")
            matched = False
            for name in names:
                sub = try_py_module(base_segs + [name], roots, product_set)
                if sub and sub != from_file:
                    local.add(sub)
                    matched = True
            base_hit = try_py_module(base_segs, roots, product_set)
            if base_hit and base_hit != from_file:
                local.add(base_hit)
                matched = True
            if not matched and base_segs[0] not in PY_STDLIB:
                external.add(base_segs[0])
    return {"local": sorted(local), "external": sorted(external)}


def split_top_level_commas(text):
    out, depth, cur = [], 0, ""
    for ch in text:
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
        if ch == "," and depth == 0:
            out.append(cur.strip())
            cur = ""
        else:
            cur += ch
    if cur.strip():
        out.append(cur.strip())
    return out


def expand_rust_use(expr):
    s = re.sub(r"\s+", " ", expr.strip())
    brace = s.find("{")
    if brace == -1:
        return [re.split(r"\s+as\s+", s)[0].strip()]
    prefix = s[:brace].strip()
    close = s.rfind("}")
    if close <= brace:
        return []
    inner = s[brace + 1:close]
    results = []
    for item in split_top_level_commas(inner):
        for expanded in expand_rust_use(item):
            results.append(f"{prefix}{expanded}" if prefix else expanded)
    return results


def try_rs_path(base_dir, segs, product_set):
    for length in range(len(segs), 0, -1):
        sub = "/".join(segs[:length])
        prefix = f"{base_dir}/{sub}" if base_dir and base_dir != "." else sub
        if f"{prefix}.rs" in product_set:
            return f"{prefix}.rs"
        if f"{prefix}/mod.rs" in product_set:
            return f"{prefix}/mod.rs"
    lib = f"{base_dir}/lib.rs" if base_dir and base_dir != "." else "lib.rs"
    return lib if lib in product_set else None


def resolve_rs(from_file, source, product_set, meta):
    clean = re.sub(r"/\*[\s\S]*?\*/", "", source)
    clean = re.sub(r"//.*$", "", clean, flags=re.M)
    local, external = set(), set()
    directory = posixpath.dirname(from_file)
    base = posixpath.basename(from_file)
    base = base[:-3] if base.endswith(".rs") else base
    roots = list(meta["rustCratesByRoot"].keys())
    crate_src_root = next((r for r in roots if from_file.startswith(f"{r}/")), None)
    if crate_src_root is None:
        def test_root(r):
            parent = posixpath.dirname(r)
            return f"{parent}/tests/" if parent != "." else "tests/"
        crate_src_root = next((r for r in roots if from_file.startswith(test_root(r))), None)
    crate_src_root = crate_src_root or "src"
    self_crate = meta["rustCratesByRoot"].get(crate_src_root)

    for m in re.finditer(r"^\s*(?:pub(?:\([^)]*\))?\s+)?mod\s+([A-Za-z_]\w*)\s*;", clean, re.M):
        mod_name = m.group(1)
        mod_parent = directory if base in ("lib", "main", "mod") else f"{directory}/{base}"
        cands = [
            f"{mod_parent}/{mod_name}.rs", f"{mod_parent}/{mod_name}/mod.rs",
            f"{directory}/{mod_name}.rs", f"{directory}/{mod_name}/mod.rs",
        ]
        for cand in (posixpath.normpath(c) for c in cands):
            if cand in product_set and cand != from_file:
                local.add(cand)
                break

    for m in re.finditer(r"\buse\s+([^;]+);", clean):
        for full in expand_rust_use(m.group(1)):
            segs = [x.strip() for x in re.sub(r"^::", "", full).split("::") if x.strip()]
            if not segs:
                continue
            if segs[-1] == "*" or (len(segs) > 1 and segs[-1] == "self"):
                segs.pop()
            if not segs:
                continue
            head = segs[0]
            hit = None
            if head == "crate" or head == self_crate:
                hit = try_rs_path(crate_src_root, segs[1:], product_set)
            elif head in meta["rustRootsByCrate"]:
                hit = try_rs_path(meta["rustRootsByCrate"][head], segs[1:], product_set)
            elif head == "self":
                self_dir = directory if base in ("lib", "main", "mod") else f"{directory}/{base}"
                hit = try_rs_path(self_dir, segs[1:], product_set)
            elif head == "super":
                up, idx = directory, 0
                while idx < len(segs) and segs[idx] == "super":
                    up = posixpath.dirname(up)
                    idx += 1
                hit = try_rs_path(up, segs[idx:], product_set)
            elif head not in RUST_STD:
                external.add(head)
            if hit and hit != from_file:
                local.add(hit)
    return {"local": sorted(local), "external": sorted(external)}


def resolve_imports(from_file, source, product_set, meta):
    ext = _ext(from_file)
    if ext == ".py":
        return resolve_py(from_file, source, product_set, meta["pyRoots"])
    if ext == ".rs":
        return resolve_rs(from_file, source, product_set, meta)
    return resolve_js(from_file, source, product_set)


def stem_of(rel):
    base = posixpath.basename(rel)
    ext = _ext(rel)
    if ext and base.endswith(ext):
        base = base[: -len(ext)]
    base = re.sub(r"\.(test|spec|fixture)$", "", base, flags=re.I)
    base = re.sub(r"^test_", "", base, flags=re.I)
    base = re.sub(r"_test$", "", base, flags=re.I)
    return base.lower()
