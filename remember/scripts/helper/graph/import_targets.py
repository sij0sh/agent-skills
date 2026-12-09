"""Import targets mapped to worktree files by stated per-language rules, beside ``module``.

``module`` stays the literal source text. Each import row gains ``target_path``
(a worktree-relative file, or a package directory for Go), ``target_state`` and
``target_rule``. Nothing is executed, installed packages and toolchains are not
consulted, and build configuration beyond ``Cargo.toml`` package names,
``go.mod`` module lines, ``package.json`` names/exports/main and tsconfig
``paths``/``baseUrl``/``outDir``/``rootDir`` and Python roots declared statically
(``python_roots``: pytest ``pythonpath``, setuptools package dirs, literal ``sys.path``
edits in test files; rule ``python_declared_root``, tried after the conventional roots)
is not read (no ``#[path]``, ``PYTHONPATH``, ``replace`` directives or bundler aliases). States:

- ``resolved``: exactly one worktree target under the rule.
- ``ambiguous``: several targets match and the rule cannot choose.
- ``standard_library``: not in the worktree and named by the language's standard
  library (Python ``sys.stdlib_module_names``; Rust std/core/alloc/proc_macro/test;
  Go paths whose first element has no dot).
- ``not_in_repo``: an absolute module, crate or package found nowhere in the
  worktree; whether it is installed is not checked.
- ``unresolved``: the target should be local (relative, ``crate::``, inside a
  ``go.mod`` module, a workspace package or tsconfig path) but no file matched,
  or the rule cannot apply (shell paths resolved against the runtime directory).
"""
import posixpath
import re
import sys

from .classify import is_test
from .import_target_es import (  # noqa: F401
    ES_CONDITIONS,
    ES_EXTENSIONS,
    ES_SWAPS,
    EsResolverMixin,
    JSONC_COMMA,
    JSONC_COMMENT,
    NODE_BUILTINS,
    _dir,
    _join,
    _jsonc,
)

PY_STDLIB = frozenset(getattr(sys, "stdlib_module_names", ())) | frozenset(sys.builtin_module_names)
RUST_STD = frozenset(("std", "core", "alloc", "proc_macro", "test"))
MAX_MANIFEST = 256 * 1024


def _choose(found, rule):
    found = list(dict.fromkeys(found))
    if len(found) == 1:
        return found[0], "resolved", rule
    return None, ("ambiguous" if found else None), rule


class Resolver(EsResolverMixin):
    def __init__(self, paths, read):
        self.paths = set(paths)
        self.dirs = {}
        for path in self.paths:
            self.dirs.setdefault(_dir(path), []).append(path)
        self.read = read
        self._crates = self._go = self._workspace = self._declared = None
        self._tsconfigs = {}
        self.packages = {_dir(p) for p in self.paths if posixpath.basename(p) in ("__init__.py", "__init__.pyi")}

    # --- Python ---------------------------------------------------------------

    def _py_module(self, base, dotted):
        stem = _join(base, *dotted.split(".")) if dotted else base
        names = ([stem + ".py", stem + ".pyi"] if dotted else []) + [_join(stem, "__init__.py"),
                                                                    _join(stem, "__init__.pyi")]
        hits = [n for n in names if n in self.paths]
        return [h for h in hits if not h.endswith(".pyi")][:1] or hits[:1]  # a stub stands in only alone

    def _py_roots(self, path):
        top = _dir(path)
        while top and top in self.packages:
            top = _dir(top)
        return list(dict.fromkeys(["", "src", top, _dir(path)]))

    def _declared_roots(self, path):
        """Roots the project declares (pytest/setuptools config, literal sys.path edits) that cover ``path``."""
        if self._declared is None:
            from .python_roots import declared
            self._declared = declared(self.paths, self.read, is_test)
        return list(dict.fromkeys(root for scope, root, _ in self._declared
                                  if not scope or path == scope or path.startswith(scope + "/")))

    def python(self, row):
        module, qualname = row.get("module") or "", row.get("qualname") or ""
        if module.startswith("."):
            level = len(module) - len(module.lstrip("."))
            base = _dir(row["path"])
            for _ in range(level - 1):
                if not base:
                    return None, "unresolved", "python_relative"
                base = _dir(base)
            for target in (qualname, module):  # `from . import x` may name submodule x
                found = self._py_module(base, target.lstrip("."))
                if found:
                    return found[0], "resolved", "python_relative"
            return None, "unresolved", "python_relative"
        targets = [qualname, module] if qualname != module else [module]
        for target in targets:
            found = [hit for root in self._py_roots(row["path"]) for hit in self._py_module(root, target)]
            path, state, rule = _choose(found, "python_module")
            if state:
                return path, state, rule
        # Only after the conventional roots: a declared root never overrides a module they already find.
        declared = self._declared_roots(row["path"])
        for target in targets if declared else ():
            found = [hit for root in declared for hit in self._py_module(root, target)]
            path, state, rule = _choose(found, "python_declared_root")
            if state:
                return path, state, rule
        top = module.split(".")[0]
        return None, ("standard_library" if top in PY_STDLIB else "not_in_repo"), "python_module"

    # --- Rust -----------------------------------------------------------------

    def crates(self):
        """{crate dir: (package name with '_', root file or None)}, from Cargo.toml files."""
        if self._crates is None:
            self._crates = {}
            for manifest in sorted(p for p in self.paths if posixpath.basename(p) == "Cargo.toml"):
                text = self.read(manifest) or ""
                section = re.search(r"(?ms)^\[package\]\s*$(.*?)(?=^\[|\Z)", text)
                name = re.search(r'(?m)^\s*name\s*=\s*"([^"]+)"', section.group(1)) if section else None
                folder = _dir(manifest)
                root = next((r for r in (_join(folder, "src/lib.rs"), _join(folder, "src/main.rs"))
                             if r in self.paths), None)
                self._crates[folder] = (name.group(1).replace("-", "_") if name else None, root)
        return self._crates

    def _crate_of(self, path):
        folder = _dir(path)
        while True:
            if folder in self.crates():
                return folder
            if not folder:
                return None
            folder = _dir(folder)

    def _rust_root(self, crate, path):
        """The crate root file whose module tree holds this file, or None when unknown.

        Binaries, integration tests, examples and benches are separate crates: a file
        directly in their directory is its own root; a subdirectory's root is its
        main.rs, or the sibling ``<dir>.rs`` that declares it as a module.
        """
        rel = posixpath.relpath(path, crate) if crate else path
        parts = rel.split("/")
        for target in (("src", "bin"), ("tests",), ("examples",), ("benches",)):
            if tuple(parts[:len(target)]) == target and len(parts) > len(target):
                inner = parts[len(target):]
                if len(inner) == 1:
                    return path
                # tests/x/main.rs is its own crate; tests/x/y.rs is a module of crate tests/x.rs.
                found = [r for r in (_join(crate, *target, inner[0], "main.rs"), _join(crate, *target, inner[0] + ".rs"))
                         if r in self.paths]
                return found[0] if len(found) == 1 else None
        if path == _join(crate, "src/main.rs"):
            return path
        return self.crates()[crate][1]

    def _module_dir(self, file, roots):
        """Directory holding a module's child module files."""
        if file in roots or posixpath.basename(file) == "mod.rs":
            return _dir(file)
        return file[:-3]

    def _child(self, folder, name):
        found = [c for c in (_join(folder, name + ".rs"), _join(folder, name, "mod.rs")) if c in self.paths]
        return found

    def _parent_module(self, file, roots):
        folder = self._module_dir(file, roots)
        if file in roots:
            return None
        up = _dir(folder)
        root = next((r for r in roots if _dir(r) == up), None)
        if root:
            return root
        found = self._child(_dir(up), posixpath.basename(up))
        return found[0] if len(found) == 1 else None

    def _walk(self, file, segments, roots):
        """(file of the longest module prefix, ambiguous?) walking child modules."""
        for segment in segments:
            found = self._child(self._module_dir(file, roots), segment)
            if len(found) > 1:
                return None, True
            if not found:
                break
            file = found[0]
        return file, False

    def rust(self, row):
        path = row["path"]
        if row.get("node_kind") == "extern_crate_declaration":
            segments, rule = [row.get("module") or ""], "rust_extern_crate"
        else:
            segments, rule = (row.get("qualname") or "").split("::"), "rust_use"
        segments = [s for s in segments if s and s != "*"]
        absolute = (row.get("qualname") or "").startswith("::")
        crate = self._crate_of(path)
        root = self._rust_root(crate, path) if crate is not None else None
        roots = {r for _, r in self.crates().values() if r} | ({root} if root else set())
        if not segments:
            return None, "unresolved", rule
        head, rest = segments[0], segments[1:]
        if head in ("crate", "self", "super") and rule == "rust_use":
            if root is None:
                return None, "unresolved", rule
            current = root if head == "crate" else path
            ups = 1 if head == "super" else 0
            while rest and rest[0] == "super":
                ups, rest = ups + 1, rest[1:]
            if head != "crate":
                inline = row.get("inline_depth", 0)  # `mod x { ... }` blocks enclosing the use
                if ups < inline:
                    return path, "resolved", rule  # the path stays inside this file's inline modules
                ups -= inline
            for _ in range(ups):
                current = self._parent_module(current, roots)
                if current is None:
                    return None, "unresolved", rule
            found, ambiguous = self._walk(current, rest, roots)
            return (None, "ambiguous", rule) if ambiguous else (found, "resolved", rule)
        if not absolute and rule == "rust_use" and root is not None and self._child(self._module_dir(path, roots), head):
            found, ambiguous = self._walk(path, segments, roots)  # 2018 paths may start at a child module
            return (None, "ambiguous", rule) if ambiguous else (found, "resolved", rule)
        named = [(folder, r) for folder, (name, r) in self.crates().items() if name == head and r]
        if len(named) > 1:
            return None, "ambiguous", rule
        if named:
            found, ambiguous = self._walk(named[0][1], rest, roots)
            return (None, "ambiguous", rule) if ambiguous else (found, "resolved", rule)
        return None, ("standard_library" if head in RUST_STD else "not_in_repo"), rule

    # --- Go -------------------------------------------------------------------

    def go_modules(self):
        if self._go is None:
            self._go = []
            for manifest in sorted(p for p in self.paths if posixpath.basename(p) == "go.mod"):
                found = re.search(r'(?m)^\s*module\s+"?([^\s"]+)"?', self.read(manifest) or "")
                if found:
                    self._go.append((found.group(1), _dir(manifest)))
        return self._go

    def go(self, row):
        target = row.get("module") or ""
        matches = [(m, d) for m, d in self.go_modules() if target == m or target.startswith(m + "/")]
        if matches:
            longest = max(len(m) for m, _ in matches)
            dirs = {_join(d, target[len(m) + 1:]) for m, d in matches if len(m) == longest}
            hits = [d for d in dirs if any(p.endswith(".go") for p in self.dirs.get(d, ()))]
            path, state, _ = _choose(hits, "go_module")
            return path, state or "unresolved", "go_module"
        first = target.split("/")[0]
        return None, ("not_in_repo" if "." in first else "standard_library"), "go_module"

    # --- Shell ----------------------------------------------------------------

    def shell(self, row, worktree):
        target = row.get("module") or ""
        if worktree and target.startswith(worktree.rstrip("/") + "/"):
            rel = target[len(worktree.rstrip("/")) + 1:]
            return (rel, "resolved", "shell_absolute") if rel in self.paths else (None, "unresolved", "shell_absolute")
        if target.startswith("/"):
            return None, "not_in_repo", "shell_absolute"
        return None, "unresolved", "shell_runtime_directory"  # bash resolves against $PWD, then $PATH

    def resolve(self, row, worktree=None):
        language = row.get("language")
        if language == "python":
            return self.python(row)
        if language in ("typescript", "javascript"):
            return self.es(row)
        if language == "rust":
            return self.rust(row)
        if language == "go":
            return self.go(row)
        if language == "shell":
            return self.shell(row, worktree)
        return None, "unresolved", None


def annotate(items, paths, read, worktree=None):
    """Add target columns to import rows in place; {state: count} for coverage."""
    resolver, counts = Resolver(paths, read), {}
    modules = {(r["path"], r["qualname"]) for r in items if r.get("language") == "rust" and r.get("kind") == "module"}
    for row in items:
        if row.get("kind") != "import":
            row.update(target_path=None, target_state=None, target_rule=None)
            continue
        view = row
        if row.get("language") == "rust" and row.get("parent"):
            # A use can only sit inside an inline module, never a `mod x;` declaration.
            parts = row["parent"].split("::")
            depth = sum(1 for i in range(1, len(parts) + 1) if (row["path"], "::".join(parts[:i])) in modules)
            view = {**row, "inline_depth": depth}
        path, state, rule = resolver.resolve(view, worktree)
        row.update(target_path=path, target_state=state, target_rule=rule)
        counts[state] = counts.get(state, 0) + 1
    return counts
