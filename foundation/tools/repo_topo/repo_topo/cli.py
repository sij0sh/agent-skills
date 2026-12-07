"""CLI entrypoint for `repo-topo`."""
import argparse
import json
import sys
from pathlib import Path

from . import __version__
from .commands.build_maps import run_build_maps
from .commands.migration_next import run_migration_next
from .commands.mri import run_mri
from .commands.scope_pack import run_scope_pack
from .extractors.scanner import scan_repository
from .store.sqlite_cache import FactCache


def _build_parser():
    parser = argparse.ArgumentParser(prog='repo-topo', description='Stateless cellular topology engine.')
    parser.add_argument('--version', action='store_true', help='Print version and exit 0')
    sub = parser.add_subparsers(dest='command')

    def add_common_args(argument_parser):
        argument_parser.add_argument('--root', default='.', help='Repository root')
        argument_parser.add_argument('--no-cache', action='store_true', help='Bypass SQLite WAL cache')

    parser_maps = sub.add_parser('build-maps', help='Compile or verify B-Tree routing maps')
    add_common_args(parser_maps)
    mode = parser_maps.add_mutually_exclusive_group()
    mode.add_argument('--check', action='store_true', help='Read-only staleness & budget check')
    mode.add_argument('--write', action='store_true', help='Write updated maps atomically')

    parser_scope = sub.add_parser('scope-pack', help='Pack airlocked context and autonomy bounds')
    add_common_args(parser_scope)
    parser_scope.add_argument('--target', action='append', required=True, help='Target cell ID')
    parser_scope.add_argument('--intent', default='intra-cell', choices=('intra-cell', 'cross-boundary'))
    parser_scope.add_argument('--max-tokens', type=int, default=60000)

    parser_mri = sub.add_parser('mri', help='Structural and git co-change cluster report (mri)')
    add_common_args(parser_mri)
    parser_mri.add_argument('--window-commits', type=int, default=300)
    parser_mri.add_argument('--cochange-threshold', type=float, default=0.25)

    parser_mig = sub.add_parser('migration', help='Brownfield migration ledger commands')
    mig_sub = parser_mig.add_subparsers(dest='mig_command')
    parser_next = mig_sub.add_parser('next', help='Emit next atomic work packet')
    add_common_args(parser_next)
    parser_next.add_argument('--max-edges', type=int, default=3)
    parser_next.add_argument('--verify-advance', action='store_true')

    return parser


def main(argv=None):
    parser = _build_parser()
    args = parser.parse_args(argv)
    if args.version:
        print(__version__)
        return 0
    if not args.command or (args.command == 'migration' and args.mig_command != 'next'):
        parser.print_help(sys.stderr)
        return 2

    root = Path(args.root).resolve()
    if not root.is_dir():
        print(json.dumps({'status': 'blocked', 'reason': f'missing-root: {root}', 'exit_code': 2, 'violations': []}))
        return 2

    cache = None if args.no_cache else FactCache(root)
    try:
        facts = scan_repository(root, cache=cache)
    finally:
        if cache is not None:
            cache.close()

    if args.command == 'build-maps':
        code, payload = run_build_maps(root, facts, should_write=args.write)
    elif args.command == 'scope-pack':
        code, payload = run_scope_pack(root, facts, targets=args.target, intent=args.intent, max_tokens=args.max_tokens)
    elif args.command == 'mri':
        code, payload = run_mri(root, facts, window_commits=args.window_commits,
                               cochange_threshold=args.cochange_threshold)
    elif args.command == 'migration' and args.mig_command == 'next':
        code, payload = run_migration_next(root, facts, max_edges=args.max_edges, verify_advance=args.verify_advance)
    else:
        return 2

    print(json.dumps(payload, indent=2))
    return code


if __name__ == '__main__':
    sys.exit(main())
