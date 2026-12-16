#!/usr/bin/env python3
"""Inspector CLI: scan, prep-commit, append, render, rollup, verify.
Ephemeral state lives in an OS temp dir keyed by repo root; durable state lives
under docs/report-data/ (map.json, files.json, ledger.jsonl) and renders to
docs/report.html.
"""
from __future__ import annotations
import argparse
import hashlib
import json
import shutil
import sys
import tempfile
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import commit_delta  # noqa: E402
import render_html  # noqa: E402
import scan_facts  # noqa: E402
import validate  # noqa: E402
from remember_bridge import RememberBridge  # noqa: E402
COVERAGE_RANK = {"fallback_regex": 2, "remember_partial": 1, "remember_full": 0}
def run_dir(root):
    resolved = str(Path(root).resolve())
    key = hashlib.sha256(resolved.encode("utf-8")).hexdigest()[:12]
    return Path(tempfile.gettempdir()) / f"inspector-skill-{key}"
def data_dir(root):
    return Path(root).resolve() / "docs" / "report-data"
def load_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))
def write_json(path, obj):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(obj, indent=2) + "\n", encoding="utf-8")
    tmp.replace(path)
def load_map(root, required=True):
    path = data_dir(root) / "map.json"
    if not path.is_file():
        if required:
            raise ValueError(f"missing {path}; write map.json before rendering")
        return None
    return load_json(path)
def load_files(root, required=True):
    path = data_dir(root) / "files.json"
    if not path.is_file():
        if required:
            raise ValueError(f"missing {path}; write files.json before rendering")
        return None
    return load_json(path)
def load_ledger(root):
    path = data_dir(root) / "ledger.jsonl"
    if not path.is_file():
        return []
    entries = []
    for lineno, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        try:
            entries.append(json.loads(line))
        except ValueError as exc:
            raise ValueError(f"{path}:{lineno}: invalid JSON: {exc}") from exc
    return entries
def write_ledger(root, entries):
    path = data_dir(root) / "ledger.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    text = "".join(
        json.dumps(e, ensure_ascii=True, separators=(",", ":")) + "\n" for e in entries
    )
    tmp = path.with_suffix(".jsonl.tmp")
    tmp.write_text(text, encoding="utf-8")
    tmp.replace(path)
def append_ledger(root, entry):
    path = data_dir(root) / "ledger.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(entry, ensure_ascii=True, separators=(",", ":")) + "\n")
def save_facts(root, facts):
    rd = run_dir(root)
    rd.mkdir(parents=True, exist_ok=True)
    path = rd / "facts.json"
    path.write_text(json.dumps(scan_facts.strip_internal(facts), indent=2) + "\n",
                    encoding="utf-8")
    return path
def cmd_scan(args):
    root = Path(args.root).resolve()
    bridge = RememberBridge(root, remember_bin=args.remember_bin)
    facts = scan_facts.strip_internal(
        scan_facts.scan_repo(root, days=args.days, bridge=bridge)
    )
    out = Path(args.out) if args.out else save_facts(root, facts)
    if args.out:
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(facts, indent=2) + "\n", encoding="utf-8")
    files_data = load_files(root, required=False)
    stale = commit_delta.find_stale_blurbs(facts, files_data)
    prov = facts["provenance"]
    print(f"facts: {out}")
    print(f"provider: {prov['provider']} ({prov['status']})")
    print(
        f"product_files: {len(facts['files'])}, reference_files: "
        f"{len(facts['referenceFiles'])}, stale_blurbs: {len(stale)}"
    )
    return 0
def cmd_prep_commit(args):
    root = Path(args.root).resolve()
    bridge = RememberBridge(root, remember_bin=args.remember_bin)
    facts = scan_facts.strip_internal(
        scan_facts.scan_repo(root, days=args.days, bridge=bridge)
    )
    save_facts(root, facts)
    map_data = load_map(root, required=False)
    files_data = load_files(root, required=False)
    packet = commit_delta.build_commit_packet(
        root, args.rev, facts, map_data, files_data, bridge=bridge
    )
    errors = validate.validate_schema(
        packet, validate.load_schema("commit-packet.v1.schema.json")
    )
    if errors:
        raise ValueError("commit packet failed schema validation:\n- " + "\n- ".join(errors))
    packet_path = run_dir(root) / "commit-packet.json"
    write_json(packet_path, packet)
    if args.skip_trivial and packet["trivial"]:
        print(f"trivial commit {packet['rev'][:7]}: receipt skipped (--skip-trivial)")
        return 0
    metrics = packet["metrics"]
    flags = ", ".join(metrics["flags"]) or "none"
    print(f"prepared {packet['rev'][:7]} {packet['subject']}")
    print(
        f"coverage={packet['coverage']} flags={flags} "
        f"reversibility={metrics['reversibility']} trivial={'yes' if packet['trivial'] else 'no'}"
    )
    print(f"stale_blurbs: {len(packet.get('staleBlurbs', []))} | "
          f"unassigned_files: {len(packet['mapSync']['unassignedFiles'])}")
    print(f"packet: {packet_path}")
    return 0
def _cap_ids(root):
    map_data = load_map(root, required=False)
    if not map_data:
        return None
    return {c["id"] for c in map_data.get("capabilities", []) if isinstance(c, dict)}
def cmd_append(args):
    root = Path(args.root).resolve()
    packet_path = Path(args.packet) if args.packet else run_dir(root) / "commit-packet.json"
    if not packet_path.is_file():
        raise ValueError(f"missing commit packet {packet_path}; run prep-commit first")
    packet = load_json(packet_path)
    errors = validate.validate_schema(
        packet, validate.load_schema("commit-packet.v1.schema.json")
    )
    if errors:
        raise ValueError("commit packet failed schema validation:\n- " + "\n- ".join(errors))
    draft = load_json(args.draft)
    if not isinstance(draft, dict):
        raise ValueError("draft must be a JSON object with kind and narrative")
    kind = "chore" if packet["trivial"] else draft.get("kind")
    if not kind:
        raise ValueError("draft.kind is required (feature, fix, refactor, chore, revert)")
    narrative = draft.get("narrative")
    if not isinstance(narrative, dict):
        raise ValueError("draft.narrative is required")
    evidence_files = commit_delta.evidence_for_rev(root, packet["rev"])
    entry = {
        "schema": "inspector.ledger-entry/1",
        "entryType": "commit",
        "rev": packet["rev"],
        "includedRevs": [packet["rev"]],
        "date": packet["date"],
        "branch": packet["branch"],
        "sessionId": packet["sessionId"],
        "kind": kind,
        "metrics": commit_delta.entry_metrics(packet),
        "narrative": narrative,
        "evidence": {
            "files": evidence_files,
            "sessionRefs": packet["sessionContext"]["evidenceRefs"],
        },
    }
    entry_errors, entry_warnings = validate.validate_ledger_entry(
        entry, _cap_ids(root), "draft"
    )
    if entry_errors or entry_warnings:
        raise ValueError(
            "ledger entry failed validation:\n- "
            + "\n- ".join(entry_errors + [f"strict: {w}" for w in entry_warnings])
        )
    existing = load_ledger(root)
    for old in existing:
        if old.get("entryType") == "commit" and old.get("rev") == entry["rev"]:
            raise ValueError(f"commit {entry['rev'][:7]} already has a receipt")
        if old.get("entryType") == "rollup" and entry["rev"] in old.get("includedRevs", []):
            raise ValueError(f"commit {entry['rev'][:7]} is already covered by a rollup receipt")
    append_ledger(root, entry)
    print(f"appended receipt {entry['rev'][:7]} kind={kind} "
          f"flags={','.join(entry['metrics']['flags']) or 'none'}")
    print(f"ledger: {data_dir(root) / 'ledger.jsonl'}")
    return 0
def _render(root, args, strict):
    bridge = RememberBridge(root, remember_bin=args.remember_bin)
    facts = scan_facts.strip_internal(
        scan_facts.scan_repo(root, days=args.days, bridge=bridge)
    )
    save_facts(root, facts)
    map_data = load_map(root, required=True)
    files_data = load_files(root, required=True)
    ledger_rows = load_ledger(root)
    caps, warnings, squashed = validate.validate_all(
        root, facts, map_data, files_data, ledger_rows, strict=strict
    )
    for warning in warnings:
        print(f"WARN: {warning}", file=sys.stderr)
    html = render_html.render_report_html(
        facts, map_data, files_data, ledger_rows, caps, squashed
    )
    out = root / "docs" / "report.html"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(html, encoding="utf-8")
    if strict:
        shutil.rmtree(run_dir(root), ignore_errors=True)
    top = sorted(caps, key=lambda c: (c["blastPct"], c["churn90d"]), reverse=True)[:1]
    widest = f"{top[0]['name']} {top[0]['blastPct']}%" if top else "n/a"
    print(f"PASS: {out} ({len(caps)} capabilities, widest blast: {widest})")
    return 0
def cmd_render(args):
    return _render(Path(args.root).resolve(), args, strict=args.strict)
def cmd_verify(args):
    return _render(Path(args.root).resolve(), args, strict=True)
def _worst_coverage(entries):
    worst = "remember_full"
    for entry in entries:
        cov = entry.get("metrics", {}).get("coverage", "fallback_regex")
        if COVERAGE_RANK.get(cov, 2) > COVERAGE_RANK.get(worst, 0):
            worst = cov
    return worst
def cmd_rollup(args):
    root = Path(args.root).resolve()
    full_rev = commit_delta.resolve_commit(root, args.rev)
    if not full_rev:
        raise ValueError(f"cannot resolve revision: {args.rev}")
    rev_out = commit_delta._git(root, "rev-list", "--reverse", f"{args.since}..{full_rev}")
    range_revs = [line.strip() for line in (rev_out or "").splitlines() if line.strip()]
    if not range_revs:
        raise ValueError(f"no commits in {args.since}..{args.rev}")
    range_set = set(range_revs)
    existing = load_ledger(root)
    members = [
        e for e in existing
        if e.get("entryType") == "commit" and e.get("rev") in range_set
    ]
    if not members:
        raise ValueError("no ledger commit receipts found in range")
    draft = load_json(args.draft)
    kind = draft.get("kind")
    narrative = draft.get("narrative")
    if not kind or not isinstance(narrative, dict):
        raise ValueError("rollup draft needs kind and narrative")
    flags = []
    for firm in validate.FLAG_ORDER:
        if any(firm in e.get("metrics", {}).get("flags", []) for e in members):
            flags.append(firm)
    reversibilities = {e.get("metrics", {}).get("reversibility") for e in members}
    reversibility = "hard" if "hard" in reversibilities else (
        "moderate" if "moderate" in reversibilities else "easy"
    )
    new_deps = sorted({d for e in members for d in e.get("metrics", {}).get("newDeps", [])})
    files, refs = [], []
    for e in members:
        for f in e.get("evidence", {}).get("files", []):
            if f not in files:
                files.append(f)
        for r in e.get("evidence", {}).get("sessionRefs", []):
            if r not in refs:
                refs.append(r)
    latest = max(members, key=lambda e: e.get("date", ""))
    entry = {
        "schema": "inspector.ledger-entry/1",
        "entryType": "rollup",
        "rev": full_rev,
        "includedRevs": range_revs,
        "date": latest.get("date") or commit_delta._git(
            root, "show", "-s", "--format=%cI", full_rev
        ).strip(),
        "branch": latest.get("branch"),
        "sessionId": latest.get("sessionId"),
        "kind": kind,
        "metrics": {
            "locDelta": sum(int(e.get("metrics", {}).get("locDelta", 0)) for e in members),
            "filesChanged": sum(int(e.get("metrics", {}).get("filesChanged", 0)) for e in members),
            "blastDeltaPct": sum(int(e.get("metrics", {}).get("blastDeltaPct", 0)) for e in members),
            "newDeps": new_deps,
            "reversibility": reversibility,
            "flags": flags,
            "coverage": _worst_coverage(members),
        },
        "narrative": narrative,
        "evidence": {"files": sorted(files), "sessionRefs": refs[:16]},
    }
    errors, warnings = validate.validate_ledger_entry(entry, _cap_ids(root), "rollup")
    if errors or warnings:
        raise ValueError(
            "rollup entry failed validation:\n- "
            + "\n- ".join(errors + [f"strict: {w}" for w in warnings])
        )
    included_key = tuple(range_revs)
    for old in existing:
        if old.get("entryType") == "rollup" and tuple(old.get("includedRevs", [])) == included_key:
            raise ValueError("rollup for this commit range already exists")
    append_ledger(root, entry)
    print(f"appended rollup {full_rev[:7]} covering {len(range_revs)} commits "
          f"({len(members)} receipts)")
    return 0
def build_parser():
    parser = argparse.ArgumentParser(description="Inspector workflow")
    parser.add_argument("--root", default=".")
    sub = parser.add_subparsers(dest="command", required=True)
    scan = sub.add_parser("scan", help="scan repo into facts/2 JSON")
    scan.add_argument("--root", default=argparse.SUPPRESS)
    scan.add_argument("--out")
    scan.add_argument("--days", type=int, default=90)
    scan.add_argument("--remember-bin")
    scan.set_defaults(func=cmd_scan)
    prep = sub.add_parser("prep-commit", help="prepare deterministic commit packet")
    prep.add_argument("--root", default=argparse.SUPPRESS)
    prep.add_argument("--rev", default="HEAD")
    prep.add_argument("--days", type=int, default=90)
    prep.add_argument("--skip-trivial", action="store_true")
    prep.add_argument("--remember-bin")
    prep.set_defaults(func=cmd_prep_commit)
    append = sub.add_parser("append", help="append receipt from agent draft")
    append.add_argument("--root", default=argparse.SUPPRESS)
    append.add_argument("--draft", required=True)
    append.add_argument("--packet")
    append.set_defaults(func=cmd_append)
    render = sub.add_parser("render", help="validate and render docs/report.html")
    render.add_argument("--root", default=argparse.SUPPRESS)
    render.add_argument("--days", type=int, default=90)
    render.add_argument("--strict", action="store_true")
    render.add_argument("--remember-bin")
    render.set_defaults(func=cmd_render)
    verify = sub.add_parser("verify", help="verify and render report against fresh scan")
    verify.add_argument("--root", default=argparse.SUPPRESS)
    verify.add_argument("--days", type=int, default=90)
    verify.add_argument("--remember-bin")
    verify.set_defaults(func=cmd_verify)
    rollup = sub.add_parser("rollup", help="collapse a commit range into a milestone receipt")
    rollup.add_argument("--root", default=argparse.SUPPRESS)
    rollup.add_argument("--since", required=True)
    rollup.add_argument("--rev", default="HEAD")
    rollup.add_argument("--draft", required=True)
    rollup.set_defaults(func=cmd_rollup)
    return parser
def main(argv=None):
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except (ValueError, OSError, json.JSONDecodeError, KeyError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
if __name__ == "__main__":
    sys.exit(main())
