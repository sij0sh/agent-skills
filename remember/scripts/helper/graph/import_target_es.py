"""TypeScript/JavaScript import target resolution helpers."""
import json
import posixpath
import re

# TypeScript's extension order for relative specifiers; the first existing file wins.
ES_EXTENSIONS = (".ts", ".tsx", ".d.ts", ".js", ".jsx", ".mts", ".cts", ".mjs", ".cjs")
ES_SWAPS = {".js": (".ts", ".tsx"), ".jsx": (".tsx",), ".mjs": (".mts",), ".cjs": (".cts",)}
# Built-in Node modules importable without the node: prefix.
NODE_BUILTINS = frozenset((
    "assert", "async_hooks", "buffer", "child_process", "cluster", "console", "constants", "crypto", "dgram",
    "diagnostics_channel", "dns", "domain", "events", "fs", "http", "http2", "https", "inspector", "module", "net",
    "os", "path", "perf_hooks", "process", "punycode", "querystring", "readline", "repl", "stream",
    "string_decoder", "sys", "timers", "tls", "trace_events", "tty", "url", "util", "v8", "vm", "wasi",
    "worker_threads", "zlib"))
# Export conditions tried in order; types first because it usually names the declaration beside source.
ES_CONDITIONS = ("types", "import", "module", "default", "require", "node")
JSONC_COMMENT = re.compile(r'("(?:\\.|[^"\\])*")|//[^\n]*|/\*.*?\*/', re.DOTALL)
JSONC_COMMA = re.compile(r'("(?:\\.|[^"\\])*")|,(?=\s*[}\]])')


def _dir(path):
    return posixpath.dirname(path)


def _join(*parts):
    joined = posixpath.normpath(posixpath.join(*[p for p in parts if p]))
    return "" if joined == "." else joined


def _jsonc(text):
    """Parse JSON with comments and trailing commas (tsconfig); None when unreadable."""
    try:
        def keep(m):
            return m.group(1) or ""
        value = json.loads(JSONC_COMMA.sub(keep, JSONC_COMMENT.sub(keep, text or "")))
    except ValueError:
        return None
    return value if isinstance(value, dict) else None


class EsResolverMixin:
    """TypeScript and JavaScript import resolution methods for ``Resolver``."""

    def _es_file(self, base):
        """The file a TypeScript-resolved specifier base names, or None."""
        if base == ".." or base.startswith("../"):
            return None
        base = "" if base == "." else base
        stem, ext = posixpath.splitext(base)
        candidates = [base] if base else []
        candidates += [stem + swap for swap in ES_SWAPS.get(ext, ())]
        candidates += [base + e for e in ES_EXTENSIONS] + [_join(base, "index" + e) for e in ES_EXTENSIONS]
        return next((c for c in candidates if c in self.paths), None)

    def _tsconfig(self, path):
        """Merged compilerOptions of a tsconfig and its relative extends chain, with each option's directory."""
        if path in self._tsconfigs:
            return self._tsconfigs[path]
        self._tsconfigs[path] = {}  # an extends cycle ends here
        body = _jsonc(self.read(path)) if path in self.paths else None
        options = {}
        if body:
            parent = body.get("extends")
            if isinstance(parent, str) and parent.startswith("."):
                target = _join(_dir(path), parent)
                options.update(self._tsconfig(target if target.endswith(".json") else target + ".json"))
            own = body.get("compilerOptions")
            if isinstance(own, dict):
                options.update({k: (v, _dir(path)) for k, v in own.items()})
        self._tsconfigs[path] = options
        return options

    def _nearest_tsconfig(self, folder):
        while True:
            if _join(folder, "tsconfig.json") in self.paths:
                return self._tsconfig(_join(folder, "tsconfig.json"))
            if not folder:
                return {}
            folder = _dir(folder)

    def _ts_paths(self, row, spec):
        """tsconfig compilerOptions.paths from the nearest tsconfig.json: (path, state) or None."""
        options = self._nearest_tsconfig(_dir(row["path"]))
        mapping, where = options.get("paths", (None, ""))
        if not isinstance(mapping, dict):
            return None
        base_url, base_dir = options.get("baseUrl", (".", where))
        base = _join(base_dir, base_url) if isinstance(base_url, str) else where
        best = None
        for pattern, targets in mapping.items():
            prefix, star, suffix = pattern.partition("*")
            if star and spec.startswith(prefix) and spec.endswith(suffix) and len(spec) >= len(prefix) + len(suffix):
                rank, fill = len(prefix), spec[len(prefix):len(spec) - len(suffix)]
            elif not star and spec == pattern:
                rank, fill = len(pattern) + 1, ""
            else:
                continue
            if isinstance(targets, list) and (best is None or rank > best[0]):
                best = (rank, [str(t).replace("*", fill) for t in targets])
        if best is None:
            return None
        found = [hit for hit in (self._es_file(_join(base, t)) for t in best[1]) if hit]
        # Fallback targets are tried in order; the first that exists is the compiler's choice.
        return (found[0], "resolved") if found else (None, "unresolved")

    def workspace(self):
        """{package name: [package dir]}, from package.json files with a name."""
        if self._workspace is None:
            self._workspace = {}
            for manifest in sorted(p for p in self.paths if posixpath.basename(p) == "package.json"):
                body = _jsonc(self.read(manifest))
                if body and isinstance(body.get("name"), str):
                    self._workspace.setdefault(body["name"], []).append(_dir(manifest))
        return self._workspace

    def _exports(self, value, subpath):
        """Export targets for a subpath, in condition order."""
        if isinstance(value, str):
            return [value] if subpath == "." else []
        if isinstance(value, list):
            return [t for item in value for t in self._exports(item, subpath)]
        if not isinstance(value, dict):
            return []
        if not any(k.startswith(".") for k in value):  # a condition map applies to "."
            return [t for k in ES_CONDITIONS if k in value for t in self._conditions(value[k])] if subpath == "." else []
        if subpath in value:
            return self._conditions(value[subpath])
        for key in sorted((k for k in value if "*" in k), key=len, reverse=True):
            prefix, _, suffix = key.partition("*")
            if subpath.startswith(prefix) and subpath.endswith(suffix) and len(subpath) >= len(prefix) + len(suffix):
                fill = subpath[len(prefix):len(subpath) - len(suffix)]
                return [t.replace("*", fill) for t in self._conditions(value[key])]
        return []

    def _conditions(self, value):
        if isinstance(value, str):
            return [value]
        if isinstance(value, list):
            return [t for item in value for t in self._conditions(item)]
        if isinstance(value, dict):
            return [t for k in ES_CONDITIONS if k in value for t in self._conditions(value[k])]
        return []

    def _package_source(self, folder, target):
        """A package-relative build target mapped back to its source file."""
        rel = posixpath.normpath(target)
        options = self._tsconfig(_join(folder, "tsconfig.json")) if _join(folder, "tsconfig.json") in self.paths else {}
        out_dir = posixpath.normpath(str(options.get("outDir", ("dist",))[0]))
        root_dir = posixpath.normpath(str(options.get("rootDir", ("src",))[0]))
        candidates = []
        for out in dict.fromkeys((out_dir, "dist", "lib", "build")):
            if rel == out or rel.startswith(out + "/"):
                inner = rel[len(out):].lstrip("/")
                for suffix in (".d.ts", ".d.mts", ".d.cts"):
                    if inner.endswith(suffix):
                        inner = inner[:-len(suffix)] + ".js"
                candidates.append(_join(folder, root_dir, inner))
        candidates.append(_join(folder, rel))
        return next((hit for hit in map(self._es_file, candidates) if hit), None)

    def _workspace_package(self, spec):
        parts = spec.split("/")
        width = 2 if spec.startswith("@") else 1
        name, subpath = "/".join(parts[:width]), "/".join(parts[width:])
        folders = self.workspace().get(name)
        if not folders:
            return None
        if len(folders) > 1:
            return None, "ambiguous"
        folder, subpath = folders[0], "./" + subpath if subpath else "."
        body = _jsonc(self.read(_join(folder, "package.json"))) or {}
        if "exports" in body:
            targets = self._exports(body["exports"], subpath)
        elif subpath == ".":
            targets = [body[k] for k in ("types", "module", "main") if isinstance(body.get(k), str)] + ["index"]
        else:
            targets = [subpath]
        found = next((hit for hit in (self._package_source(folder, t) for t in targets) if hit), None)
        return (found, "resolved") if found else (None, "unresolved")

    def es(self, row):
        spec = row.get("module") or ""
        if spec.startswith("/"):
            return None, "unresolved", "es_absolute"
        if spec in (".", "..") or spec.startswith(("./", "../")):
            hit = self._es_file(posixpath.normpath(posixpath.join(_dir(row["path"]), spec)))
            return (hit, "resolved", "es_relative") if hit else (None, "unresolved", "es_relative")
        if spec.startswith("node:") or spec.split("/")[0] in NODE_BUILTINS:
            return None, "standard_library", "es_bare"
        found = self._ts_paths(row, spec)
        if found:
            return (*found, "es_tsconfig_paths")
        found = self._workspace_package(spec)
        if found:
            return (*found, "es_workspace")
        if spec.startswith(("@/", "~/", "#")):
            return None, "unresolved", "es_alias"  # a bundler alias or package import map, not a package
        return None, "not_in_repo", "es_bare"
