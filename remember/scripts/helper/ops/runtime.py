"""Single entrypoint runtime: deterministic plans, lazy providers and evidence expansion.

The common query path is SQLite, including graph, Git, recordings and custom
inputs.
"""
import json
import sys
from pathlib import Path

from . import audit, audit_presets, context, graph_cli, investigate, slices
from ..query import catalog
from ..facts import plugins
from ..core import continuations, delivery
from ..query.bindings import parse_params, parse_types, types_for
from ..core.budget import Deadline, POLICIES
from ..query.engine import Input, SQLiteQuery, IDENTIFIER, infer_type
from ..core.envelope import SCHEMA_VERSION, load_rows
from ..core.graph_output import compact_row, render_table
from ..git.resolve import GitResolver
from ..graph.resolve import resolve_provider
from ..core.util import digest
from .operations import COMMON, OPERATIONS, derive, graph_parser
from ..query.providers import Providers
from .runtime_inspect import (  # noqa: F401
    CANDIDATE_CHOICES,
    EXTRA_PREVIEW_LINES,
    EXTRA_SOURCES,
    HARNESS_ENV,
    PREVIEW_LINES,
    RuntimeInspectMixin,
)
from .runtime_ops import Request, Result, RuntimeOpsMixin, _counts  # noqa: F401


def parser():
    return graph_parser()


def normalize_prefix(argv):
    """Move recognized leading global flags after the verb, respecting option values."""
    p = parser()
    index = 0
    while index < len(argv):
        token = argv[index]
        if not token.startswith('-'):
            break
        name = token.split('=', 1)[0]
        option = p._option_string_actions.get(name)
        if option is None or name in ('--help', '-h'):
            break
        index += 1
        if '=' not in token and option.nargs != 0:
            index += 1
    if index and index < len(argv) and argv[index] in OPERATIONS:
        return [argv[index], *argv[:index], *argv[index + 1:]]
    return argv


def normalize(args, argv):
    args = derive(args)
    if args.action in ("query", "inspect", "show", "activity", "signals", "trace", "investigate", "context", "slices",
                       "audit"):
        policy = POLICIES[args.budget]
        if args.action in ("investigate", "context", "slices"):
            # Old work is the point of prior_work: always read the deep commit window (cheap).
            policy = {**policy, "max_commits": POLICIES["deep"]["max_commits"]}
        for key, value in policy.items():
            flag = '--' + key.replace('_', '-')
            if not any(token == flag or token.startswith(flag + '=') for token in argv):
                setattr(args, key, value)
        # Continuations always carry an absolute scope, independent of the next cwd.
        args.repo = str(Path(args.repo).expanduser().resolve())
    if args.action == "query" and not args.sql_text and not getattr(args, "preset", None):
        raise ValueError("Supply query SQL; describe TABLE lists columns")
    return args


def custom_inputs(args):
    result, remaining = {}, 16 * 1024 * 1024
    declared = parse_types(args.type)
    for definition in args.input:
        name, sep, path = definition.partition('=')
        if not sep or not IDENTIFIER.fullmatch(name) or not path:
            raise ValueError("Use --input NAME=FILE (JSON, JSONL or -)")
        if name.lower() in {n.lower() for n in (*catalog.CATALOG, *result)}:
            raise ValueError(f"Reserved or duplicate input table: {name}")
        if path == '-':
            raw = sys.stdin.buffer.read(remaining + 1)
        else:
            with open(Path(path).expanduser(), 'rb') as stream:
                raw = stream.read(remaining + 1)
        remaining -= len(raw)
        if remaining < 0:
            raise ValueError("Custom inputs exceed the combined 16 MiB limit")
        rows, upstream = load_rows(raw.decode('utf-8'))
        if len(rows) > args.max_query_rows or any(not isinstance(row, dict) for row in rows):
            raise ValueError("Custom inputs require object rows within the row budget")
        overrides = types_for(declared, name)
        names = sorted({key for row in rows for key in row} | set(overrides))
        if not names:
            raise ValueError(f"Empty table {name} needs --type {name}.COLUMN=TYPE")
        if len(names) > 200:
            raise ValueError("Custom tables allow at most 200 columns")
        types = {column: overrides.get(column) or {"str": "TEXT", "int": "INTEGER", "float": "REAL", "bool": "BOOLEAN"}[
                    infer_type([row.get(column) for row in rows])] for column in names}
        result[name] = Input(name, rows, upstream, names, types, "one supplied row")
    unknown = {view for view, _, _ in declared} - set(result)
    if unknown:
        raise ValueError(f"--type applies to supplied tables only: {', '.join(sorted(unknown))}")
    if sum(len(item.rows) for item in result.values()) > args.max_query_rows:
        raise ValueError("Custom inputs exceed the combined row budget")
    return result


class Runtime(RuntimeInspectMixin, RuntimeOpsMixin):
    def __init__(self, request):
        self.request = request
        self.args = request.args
        self.store = resolve_provider(self.args.repo, self.args.cache, getattr(self.args, 'graph_cmd', None))
        self.plugin_leads, self.plugin_signals = [], {"paths": [], "topics": []}
        self.lead_files = {}  # investigate lead id -> recording file (context prior_recordings)

    def base_argv(self):
        argv = list(self.request.argv)
        argv = continuations.replace_option(argv, '--repo', self.store.root)
        argv = continuations.replace_option(argv, '--cache', str(self.store.path.parent))
        # Normalize both --flag VALUE and --flag=VALUE without shell parsing.
        for index, token in enumerate(argv):
            flag, equal, inline = token.partition('=')
            if flag not in ('--input', '--recordings', '--project-root'):
                continue
            at = index if equal else index + 1
            if at >= len(argv):
                continue
            value = inline if equal else argv[at]
            if flag == '--input':
                name, sep, path = value.partition('=')
                if sep and path != '-':
                    value = name + '=' + str(Path(path).expanduser().resolve())
            else:
                value = str(Path(value).expanduser().resolve())
            argv[at] = flag + '=' + value if equal else value
        return argv

    def recovery(self, argv, purpose):
        """Widen the scan boundary once: standard to deep, dropping explicit limits the deep policy replaces."""
        if self.args.budget != 'standard' or argv is None:
            return None
        for key in POLICIES['deep']:
            argv = continuations.replace_option(argv, '--' + key.replace('_', '-'), None)
        argv = continuations.replace_option(argv, '--offset', None)
        return continuations.encode(continuations.replace_option(argv, '--budget', 'deep'), None,
                                    purpose + '; changes the scan boundary to --budget deep', 'coverage')

    def query(self, deadline):
        args = self.args
        if getattr(args, "preset", None):
            if args.sql_text:
                raise ValueError("Pass either SQL or --preset, not both")
            sql_text = audit_presets.PRESETS[args.preset]
        elif args.sql_text:
            sql_text = args.sql_text
        else:
            raise ValueError("query requires SQL or --preset")
        supplied = custom_inputs(args)
        schemas = {name: item.columns for name, item in catalog.CATALOG.items()}
        schemas.update({name: item.types for name, item in supplied.items()})
        plugin_specs = plugins.configured_plugins(args)
        plugin_table_owners = {}
        providers = None
        for spec in plugin_specs:
            for tname in spec.tables:
                if tname not in schemas:
                    plugin_table_owners[tname] = spec
                    if tname in spec.table_schemas:
                        schemas[tname] = spec.table_schemas[tname]
        # Only spawn a plugin before SQLite planning if the SQL mentions a table whose columns aren't declared statically.
        mentioned = plugins.sql_mentions_plugin_tables(plugin_specs, sql_text)
        needs_probe = [spec for spec in mentioned if any(t not in schemas for t in spec.tables)]
        if needs_probe:
            providers = Providers(args, self.store, deadline)
            providers.load_plugins(needs_probe, only_matching=False)
            for tname, cols in providers.plugin_tables.items():
                if tname not in schemas:
                    schemas[tname] = cols
        with SQLiteQuery(schemas, deadline.remaining()) as engine:
            try:
                reads = engine.plan(sql_text, parse_params(args.param))
            except ValueError as error:
                raise ValueError(f"{error}; use describe TABLE for columns (SQLite dialect)") from None
            names = set(reads)
            used_plugins = plugins.plugins_for_tables(plugin_specs, names)
            planned_providers = list(catalog.providers_for(names))
            if used_plugins:
                for p in catalog.providers_for({"custom_entries"}):
                    if p not in planned_providers:
                        planned_providers.append(p)
                for spec in used_plugins:
                    planned_providers.append(f"plugin:{spec.name}")
            plan = {"tables": reads, "providers": planned_providers, "budget": args.budget,
                    "limits": {key: getattr(args, key) for key in POLICIES[args.budget]},
                    "dialect": "sqlite", "retention": "transient"}
            if args.plan:
                return Result({"operation": "query", "results": [{"table": name, "columns_read": columns,
                                "provider": (catalog.CATALOG[name].provider if name in catalog.CATALOG
                                             else f"plugin:{plugin_table_owners[name].name}" if name in plugin_table_owners
                                             else "supplied")}
                               for name, columns in reads.items()], "plan": plan}, argv=self.base_argv())
            if providers is None:
                providers = Providers(args, self.store, deadline)
            providers.load(names)
            if used_plugins:
                providers.load_plugins(used_plugins, only_matching=False)
            count = 0
            fingerprint = []
            for name in sorted(names):
                item = supplied[name] if name in supplied else providers.input(name)
                count += len(item.rows)
                if count > args.max_query_rows:
                    raise ValueError("Required inputs exceed the row budget; narrow source scope or use --budget deep")
                fingerprint.append({"name": name, "rows": digest(item.rows), "coverage": item.upstream})
                engine.load(item)
            # SQL runs against full loaded inputs. Delivery paging happens afterwards.
            cap = min(args.max_query_rows, max(1000, args.offset + args.limit))
            output = engine.evaluate(cap)
            assessment = None
            preset = getattr(args, "preset", None)
            if preset in audit_presets.DIAGNOSTICS and not output["results"]:
                # Same loaded inputs; a zero-row audit says which input was empty.
                engine.plan(audit_presets.DIAGNOSTICS[preset])
                counts = (engine.evaluate(1)["results"] or [{}])[0]
                assessment = {"empty_reason": audit_presets.empty_reason(preset, counts), **counts}
        coverage = dict(providers.coverage)
        for name in names & set(supplied):
            upstream = supplied[name].upstream
            coverage[name] = {**upstream, "complete": upstream.get("complete"),
                              "basis": "supplied rows only; external completeness is not assumed"}
        partial = any(c.get("complete") is not True for c in coverage.values())
        argv = self.base_argv()
        if providers.graph:
            argv = continuations.replace_option(argv, '--snapshot', providers.graph.snapshot)
        recover = None
        if any(c.get("complete") is False for c in providers.coverage.values()):
            recover = self.recovery(argv, "Rerun with wider provider limits")
        return Result({"operation": "query", "status": "partial" if partial else "ok", "next": [recover] if recover else [],
                       "results": output["results"], "more_rows": not output["query_complete"],
                       "coverage": coverage, "scope": {"engine": "sqlite", "retention": "transient",
                       "providers": providers.loaded, "counting_scope": "full bounded provider selections before delivery",
                       **({"assessment": assessment} if assessment else {})}},
                      digest(fingerprint), argv)

    def execute(self):
        with Deadline(getattr(self.args, 'seconds', 30)) as deadline:
            result = getattr(self, self.args.action)(deadline)
        if self.request.expected_signature and result.signature != self.request.expected_signature:
            raise ValueError("Continuation source changed; rerun the original request. Paging was not silently recomputed.")
        return result


def resume(p, args, argv, incoming):
    """Replace a continue: token with its saved request; presentation may change, evidence scope may not."""
    saved = continuations.decode(args.ref)
    argv = saved['argv']
    for flag in ('--max-bytes', '--format', '--fields', '--limit'):
        for index, token in enumerate(incoming):
            if token == flag and index + 1 < len(incoming):
                argv = continuations.replace_option(argv, flag, incoming[index + 1])
            elif token.startswith(flag + '='):
                argv = continuations.replace_option(argv, flag, token.split('=', 1)[1])
    if continuations.stdin_tables(argv) and sys.stdin.isatty():
        # Never block waiting on a terminal; the signature rejects different piped rows.
        raise ValueError("This continuation replays stdin: pipe the same input again")
    return normalize(p.parse_args(argv), argv), argv, saved.get('signature')



def run_describe(args, argv, expected):
    rows = catalog.describe(args.table, plugin_specs=plugins.configured_plugins(args))
    scope = {"common_commands": COMMON, "dialect": "sqlite"}
    if args.table is None:
        rows = [{"kind": "command", "name": name, "description": description}
                for name, description in COMMON.items()] + [{"kind": "table", **r} for r in rows]
    doc = {"operation": "describe", "results": rows, "snapshots": [], "scope": {**scope, "retention": "transient"}}
    signature = digest(rows)
    if expected and signature != expected:
        raise ValueError("Continuation source changed; rerun the original request. Paging was not silently recomputed.")
    base = list(argv) if argv and argv[0] == "describe" else ["describe", *argv]

    def next_page(offset, empty, need=None):
        following = continuations.replace_option(base, '--offset', offset)
        if empty:
            following = continuations.replace_option(following, '--max-bytes', max(args.max_bytes * 2, need or 0))
        return continuations.encode(following, signature, 'Read the next page')
    delivery.deliver(doc, args, continuation=next_page)
    return 0


def run_runtime(args, argv, expected):
    result = Runtime(Request(args, tuple(argv), expected)).execute()

    def next_page(offset, empty, need=None):
        following = continuations.replace_option(result.argv, '--offset', offset)
        effect = 'delivery'
        if args.action == 'query' and offset >= args.max_query_rows:
            following = continuations.replace_option(following, '--max-query-rows', args.max_query_rows * 2)
            effect = 'coverage'
        if empty:
            following = continuations.replace_option(following, '--max-bytes', max(args.max_bytes * 2, need or 0))
        return continuations.mark_stdin(continuations.encode(following, result.signature,
            'Increase output budget to read the next row' if empty else 'Read the next page', effect))
    for item in result.document.get('next') or []:
        continuations.mark_stdin(item)
    delivery.deliver(result.document, args, continuation=next_page if result.argv else None)
    return 0


def run_graph(args, argv, expected):
    store = resolve_provider(args.repo, args.cache, getattr(args, 'graph_cmd', None))
    doc = graph_cli.show(store, args) if args.action == "show" else graph_cli.locate(args, store)
    if 'text' in doc:
        sys.stdout.write(doc['text'])
        return 0
    limited = doc.pop('incomplete')
    # Presentation (--fields, --verbose) may change on replay; the evidence rows may not.
    signature = digest(doc['results'])
    rows = doc['results']
    if not args.verbose and not args.fields:
        rows = [compact_row(r) for r in rows]
    if expected and signature != expected:
        raise ValueError("Continuation source changed; rerun the original request. Paging was not silently recomputed.")
    status = ('unknown' if doc['scope'].get('assessment') == 'unknown' else 'partial' if limited else 'ok')
    out = {"operation": doc['operation'], "status": status, "snapshots": doc['snapshots'],
           "scope": {**doc['scope'], "retention": "transient"}, "coverage": doc['coverage'], "results": rows,
           "gaps": {"count": len(doc['gaps']), "incomplete": len(limited), "query": "SELECT * FROM gaps"}}
    if 'primer' in doc:
        primer = doc['primer']
        if args.format == 'table' and isinstance(primer, dict):
            from .orientation import render as render_primer
            primer = render_primer(primer, args.primer_bytes)
        out['primer'] = primer
        # A requested primer that would crowd out every row says so instead of vanishing.
        if (isinstance(primer, (dict, list))
                and len(delivery.render({**out, "results": rows[:1]}, args, args.fields)) + delivery.NEXT_MARGIN > args.max_bytes):
            out['primer'] = f"omitted: byte cap; raise --max-bytes above {args.max_bytes}"
    # Later pages pin this capture; a newer capture supersedes it and the replay fails explicitly.
    base = list(argv) if argv and argv[0] == args.action else [args.action, *argv]
    base = continuations.replace_option(base, '--repo', store.root)
    base = continuations.replace_option(base, '--cache', str(store.path.parent))
    base = continuations.replace_option(base, '--snapshot', doc['snapshots'][0])

    def next_page(offset, empty, need=None):
        following = continuations.replace_option(base, '--offset', offset)
        if empty:
            following = continuations.replace_option(following, '--max-bytes', max(args.max_bytes * 2, need or 0))
        return continuations.encode(following, signature,
                                    'Increase output budget to read the next row' if empty else 'Read the next page')
    delivery.deliver(out, args, continuation=next_page)
    return 0


def run_context(args, argv, expected):
    """Raw ContextPacket v1 on stdout: no envelope, no paging."""
    for key, value in {"plan": False, "session": None, "frontier": None}.items():
        setattr(args, key, getattr(args, key, value))
    runtime = Runtime(Request(args, tuple(argv)))

    def history():
        with Deadline(30) as deadline:
            document = runtime.investigate(deadline).document
        return {"rows": document["results"], "plugin_leads": runtime.plugin_leads, "signals": runtime.plugin_signals,
                "lead_files": runtime.lead_files, "document": document}
    doc = context.build(args, runtime.store, GitResolver(), history)
    sys.stdout.write(json.dumps(doc, indent=2) + "\n")
    return 0


def run_slices(args, argv, expected):
    """Raw HistoricSliceSet on stdout (no envelope, no paging); table is a summary."""
    explicit = any(token == "--limit" or token.startswith("--limit=") for token in argv)
    args.slice_limit = args.limit if explicit else None
    runtime = Runtime(Request(args, tuple(argv)))
    paths = investigate.validate_paths(args.path)
    with Deadline(args.seconds) as deadline:
        providers = Providers(args, runtime.store, deadline)
        doc = slices.build(args, providers, deadline, paths)
    if args.format == "table":
        rows = slices.table_rows(doc)
        out = {"status": "ok", "operation": "slices", "results": rows, "delivery": {"total": len(rows)}}
        sys.stdout.write(render_table(out, args.fields or list(slices.TABLE_COLUMNS)) + "\n")
    else:
        sys.stdout.write(json.dumps(doc, indent=2) + "\n")
    return 0


def run_audit(args, argv, expected):
    """Raw audit JSON on stdout (no envelope, no paging); table is a summary. Never loads the source graph."""
    with Deadline(args.seconds) as deadline:
        doc = audit.build(args, deadline)
    if args.format == "table":
        rows = audit.table_rows(doc)
        out = {"status": "ok", "operation": "audit", "results": rows, "delivery": {"total": len(rows)}}
        sys.stdout.write(render_table(out, args.fields or list(audit.TABLE_COLUMNS)) + "\n")
    else:
        sys.stdout.write(json.dumps(doc, indent=2) + "\n")
    return 0


ROUTES = {"runtime": run_runtime, "describe": run_describe, "graph": run_graph, "context": run_context,
          "slices": run_slices, "audit": run_audit}


def main(argv=None):
    incoming = list(sys.argv[1:] if argv is None else argv)
    argv = normalize_prefix(incoming)
    p = parser()
    try:
        args = normalize(p.parse_args(argv), argv)
        expected = None
        if args.action == 'show' and args.ref.startswith(continuations.PREFIX):
            args, argv, expected = resume(p, args, argv, incoming)
        return ROUTES[OPERATIONS[args.action].route](args, argv, expected)
    except (ValueError, OSError, RecursionError) as error:
        print(json.dumps({"schema_version": SCHEMA_VERSION, "status": "error", "results": [], "error": str(error)[:4000]}))
        return 2
    except KeyboardInterrupt:
        # Cancellation is not partial evidence: nothing was delivered or retained for this request.
        print(json.dumps({"schema_version": SCHEMA_VERSION, "status": "error", "results": [], "error": "cancelled"}))
        return 130
