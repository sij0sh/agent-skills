#!/usr/bin/env python3
"""Stateless CLI entrypoint for the vibe-git skill (Python 3.11+ stdlib only)."""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import shutil
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from git_ops import GitClient, GitError  # noqa: E402
from savepoints import create_savepoint, drop_savepoint, list_savepoints, rewind_to  # noqa: E402
from scan_tree import budgeted_diffs, scan_working_tree, secret_paths, worktree_blobs  # noqa: E402
from validate_plan import commit_message, validate_commit_plan  # noqa: E402

PREVIEW = 8


def run_dir(root: Path) -> Path:
    key = hashlib.sha256(str(Path(root).resolve()).encode("utf-8")).hexdigest()[:12]
    return Path(tempfile.gettempdir()) / f"vibe-git-{key}"


def write_json(path: Path, obj: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(obj, indent=2, ensure_ascii=True) + "\n", encoding="utf-8")
    tmp.replace(path)


def emit_error(payload: dict) -> int:
    print(json.dumps({"ok": False, **payload}, indent=2, ensure_ascii=True), file=sys.stderr)
    return 1


def load_baseline(root: Path) -> dict[str, str | None]:
    path = run_dir(root) / "session-baseline.json"
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    paths = data.get("paths") if isinstance(data, dict) else None
    return {str(k): v for k, v in paths.items()} if isinstance(paths, dict) else {}


def _preview(paths: list[str]) -> str:
    extra = len(paths) - PREVIEW
    return ", ".join(paths[:PREVIEW]) + (f" (+{extra} more)" if extra > 0 else "")


def cmd_baseline(client: GitClient, _args: argparse.Namespace) -> int:
    paths = [e.path for e in client.status()]
    out = run_dir(client.root) / "session-baseline.json"
    write_json(out, {"createdAt": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
                     "snapshotId": client.snapshot_id(), "paths": worktree_blobs(client, paths)})
    print(f"baseline: {len(paths)} preexisting dirty path(s) recorded -> {out}")
    return 0


def cmd_status(client: GitClient, args: argparse.Namespace) -> int:
    entries = client.status()
    baseline = load_baseline(client.root)
    session = sum(1 for e in entries if e.path not in baseline)
    info = {"dirty": bool(entries), "total": len(entries), "session": session, "preexisting": len(entries) - session,
            "branch": client.branch(), "snapshotId": client.snapshot_id()}
    if args.json:
        print(json.dumps(info))
    else:
        print(f"dirty={'yes' if entries else 'no'} total={len(entries)} session={session} "
              f"preexisting={info['preexisting']} branch={info['branch'] or 'detached'} snapshot={info['snapshotId']}")
    return 0


def cmd_scan(client: GitClient, _args: argparse.Namespace) -> int:
    packet = scan_working_tree(client, load_baseline(client.root))
    out = run_dir(client.root) / "scan-packet.json"
    write_json(out, packet)
    changes = packet["changes"]
    pre = sum(1 for c in changes if c["preexisting"])
    mixed = sum(1 for c in changes if c["mixedStaged"])
    flags = ", ".join(f"{f['flag']} ({f['severity']})" for f in packet["flags"]) or "none"
    print(f"packet: {out}")
    print(f"snapshot: {packet['snapshotId']}")
    print(f"branch: {packet['branch'] or 'detached'} | changed: {len(changes)} ({len(changes) - pre} session, "
          f"{pre} preexisting{'' if packet['baselineRecorded'] else ', no baseline'}) | mixed_staged: {mixed}")
    print(f"pre_commit_flags: {flags}")
    print(f"reversibility: {packet['reversibility']} | inspector_detected: "
          f"{'yes' if packet['inspectorDetected'] else 'no'}")
    if packet["unsafeOperation"]:
        print(f"next: STOP, {packet['unsafeOperation']} is active; ask the user to finish or abort it")
    elif not changes:
        print("next: working tree clean; nothing to commit")
    elif any(f["flag"] == "SECRET_RISK" for f in packet["flags"]):
        print("next: put SECRET_RISK paths in deferred[] unless the user confirms; then `gitflow.py commit --plan -`")
    else:
        print("next: `gitflow.py diff --paths ...` for unfamiliar files, then `gitflow.py commit --plan -`")
    return 0


def cmd_diff(client: GitClient, args: argparse.Namespace) -> int:
    print(json.dumps({"diffs": budgeted_diffs(client, args.paths, max_total_bytes=args.max_bytes)},
                     indent=2, ensure_ascii=True))
    return 0


def cmd_savepoint(client: GitClient, args: argparse.Namespace) -> int:
    if args.list:
        print(json.dumps({"savepoints": list_savepoints(client, args.limit)}, indent=2, ensure_ascii=True))
        return 0
    if args.drop:
        print(f"dropped: {drop_savepoint(client, args.drop)}")
        return 0
    sp = create_savepoint(client, args.label)
    print(f"savepoint: {sp['name']} ({sp['sha'][:12]})")
    print(f"next: rewind with `gitflow.py rewind --to {sp['name']} [--paths ...]`")
    return 0


def cmd_rewind(client: GitClient, args: argparse.Namespace) -> int:
    res = rewind_to(client, args.to, args.paths or None, dry_run=args.dry_run)
    count = len(res["restore"]) + len(res["delete"])
    prefix = "would_rewind" if args.dry_run else "rewound"
    print(f"{prefix}: {count} path(s) to {res['restored'][:12]} ({res['target']})")
    if res["restore"]:
        print(f"restore: {_preview(res['restore'])}")
    if res["delete"]:
        print(f"delete: {_preview(res['delete'])}")
    if res["safetySavepoint"]:
        print(f"safety_savepoint: {res['safetySavepoint']} (undo with `gitflow.py rewind --to` this ref)")
    elif not count:
        print("next: nothing differs; no changes made")
    return 0


def _read_plan(spec: str) -> object:
    raw = sys.stdin.read() if spec == "-" else Path(spec).read_text(encoding="utf-8")
    return json.loads(raw)


def cmd_commit(client: GitClient, args: argparse.Namespace) -> int:
    unsafe = client.unsafe_operation()
    if unsafe:
        return emit_error({"errors": [f"cannot commit while {unsafe} is active"]})
    try:
        plan = _read_plan(args.plan)
    except ValueError as exc:
        return emit_error({"errors": [f"plan is not valid JSON: {exc}"]})
    entries = client.status()
    errors, order = validate_commit_plan(plan, expected_snapshot=client.snapshot_id(), status_entries=entries,
                                         secret_paths=secret_paths(client, entries))
    if errors:
        return emit_error({"errors": errors, "mutated": False})
    if args.dry_run:
        print(json.dumps({"ok": True, "dryRun": True, "order": order}, indent=2, ensure_ascii=True))
        return 0

    safety = create_savepoint(client, "auto-before-commit")
    orig_head = client.head()
    index_bytes = client.backup_index()
    by_id = {c["id"]: c for c in plan["commits"]}
    recorded: list[dict] = []
    try:
        for cid in order:
            spec = by_id[cid]
            summary = client.record_commit(message=commit_message(spec), paths=spec["paths"], entries=client.status())
            recorded.append({"id": cid, "kind": spec["kind"], "subject": spec["subject"].strip(), **summary})
    except (GitError, OSError, ValueError) as exc:
        client.restore_head_and_index(orig_head, index_bytes)
        return emit_error({"rolledBack": True, "failedAt": order[len(recorded)] if len(recorded) < len(order) else None,
                           "undoneCommits": len(recorded), "safetySavepoint": safety["ref"], "error": str(exc),
                           "next": "fix the cause (never bypass hooks), re-run scan, and resubmit the plan"})

    remaining = client.status()
    rd = run_dir(client.root)
    (rd / "scan-packet.json").unlink(missing_ok=True)
    if not remaining:
        shutil.rmtree(rd, ignore_errors=True)
    print(f"committed: {len(recorded)} commit(s): " + ", ".join(f"{r['sha'][:10]} ({r['id']})" for r in recorded))
    print(f"remaining_changes: {len(remaining)} | safety_savepoint: {safety['name']}")
    if (client.root / "docs" / "report-data" / "map.json").is_file():
        span = f"{recorded[0]['sha'][:10]}..{recorded[-1]['sha'][:10]}" if len(recorded) > 1 else recorded[0]["sha"][:10]
        print(f"inspector_hint: {len(recorded)} commit(s) recorded ({span}); run inspector prep-commit/rollup")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="gitflow.py", description="vibe-git stateless CLI")
    parser.add_argument("--root", default=".", help="repository root or any path inside it (default: cwd)")
    sub = parser.add_subparsers(dest="cmd", required=True)

    def add(name: str, help_text: str, func) -> argparse.ArgumentParser:
        p = sub.add_parser(name, help=help_text)
        p.add_argument("--root", default=argparse.SUPPRESS, help="also accepted before the subcommand")
        p.set_defaults(func=func)
        return p

    add("baseline", "record dirty paths present before the session starts", cmd_baseline)
    st = add("status", "one-line dirty/session status", cmd_status)
    st.add_argument("--json", action="store_true")
    add("scan", "write scan-packet.json to temp and print a routing summary", cmd_scan)
    df = add("diff", "fair-budgeted diffs for specific paths", cmd_diff)
    df.add_argument("--paths", nargs="+", required=True)
    df.add_argument("--max-bytes", type=int, default=24_000)
    sp = add("savepoint", "create, list, or drop invisible savepoints", cmd_savepoint)
    mode = sp.add_mutually_exclusive_group()
    mode.add_argument("--label", default="manual")
    mode.add_argument("--list", action="store_true")
    mode.add_argument("--drop", metavar="NAME")
    sp.add_argument("--limit", type=int, default=20)
    rw = add("rewind", "restore files from a savepoint or revision (index and HEAD untouched)", cmd_rewind)
    rw.add_argument("--to", required=True, help="savepoint name, full ref, or revision")
    rw.add_argument("--paths", nargs="*")
    rw.add_argument("--dry-run", action="store_true")
    cm = add("commit", "validate and atomically execute a CommitPlan", cmd_commit)
    cm.add_argument("--plan", required=True, help="path to plan JSON, or '-' for stdin")
    cm.add_argument("--dry-run", action="store_true")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return args.func(GitClient(args.root), args)
    except (GitError, ValueError, OSError) as exc:
        return emit_error({"error": str(exc)})


if __name__ == "__main__":
    sys.exit(main())
