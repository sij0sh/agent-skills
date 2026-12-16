"""Shared fixtures and mock `remember` subprocess harness for inspector tests."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import textwrap
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = SKILL_DIR / "scripts"
REPORTFLOW = SCRIPTS_DIR / "reportflow.py"

if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))


def git(root: Path, *args: str) -> str:
    env = {
        **os.environ,
        "GIT_AUTHOR_NAME": "Test Bot",
        "GIT_AUTHOR_EMAIL": "test@example.com",
        "GIT_COMMITTER_NAME": "Test Bot",
        "GIT_COMMITTER_EMAIL": "test@example.com",
    }
    proc = subprocess.run(
        ["git", "-C", str(root), *args],
        capture_output=True, text=True, check=True, env=env,
    )
    return proc.stdout.strip()


def init_git_repo(root: Path) -> None:
    git(root, "init", "-b", "main")


def commit_all(root: Path, message: str) -> str:
    git(root, "add", "-A")
    git(root, "commit", "-m", message)
    return git(root, "rev-parse", "HEAD")


def write_file(root: Path, rel: str, content: str) -> Path:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(textwrap.dedent(content).lstrip("\n"), encoding="utf-8")
    return path


def build_multilang_repo(root: Path) -> None:
    """Create a small TS + Python + Rust + schema/config repo."""
    write_file(root, "package.json", """
        {
          "name": "polyglot-demo",
          "version": "1.0.0",
          "description": "Demo repo",
          "main": "dist/entry.js",
          "dependencies": { "zod": "^3.23.0" }
        }
    """)
    write_file(root, "package-lock.json", '{"lockfileVersion": 3}\n')
    write_file(root, "schemas/order.schema.json", '{"type": "object"}\n')
    write_file(root, "README.md", "# Polyglot Demo\n")
    write_file(root, "src/entry.ts", """
        import { scoreOrder } from "./core.js";
        export function handleRequest(id: string) {
          return scoreOrder(id);
        }
    """)
    write_file(root, "src/core.ts", """
        import { z } from "zod";
        export function scoreOrder(id: string) {
          return z.string().parse(id);
        }
    """)
    write_file(root, "tests/core.test.ts", """
        import { scoreOrder } from "../src/core.js";
        console.log(scoreOrder("ok"));
    """)
    write_file(root, "tests/_helpers.ts", """
        import { scoreOrder } from "../src/core.js";
        export const helper = scoreOrder;
    """)
    write_file(root, "py_worker/runner.py", """
        from py_worker.rules import check_limit

        def run_job(item):
            return check_limit(item)
    """)
    write_file(root, "py_worker/rules.py", """
        def check_limit(item):
            return bool(item)
    """)
    write_file(root, "tests/test_rules.py", """
        from py_worker.rules import check_limit

        def test_ok():
            assert check_limit("x")
    """)
    write_file(root, "crates/engine/Cargo.toml", """
        [package]
        name = "engine"
        version = "0.1.0"

        [dependencies]
        serde = "1.0"
    """)
    write_file(root, "crates/engine/src/lib.rs", """
        pub mod math;
        pub fn boot() -> i32 {
            math::add_one(1)
        }
    """)
    write_file(root, "crates/engine/src/math.rs", """
        pub fn add_one(n: i32) -> i32 { n + 1 }

        #[cfg(test)]
        mod tests {
            use super::*;
            #[test]
            fn works() { assert_eq!(add_one(1), 2); }
        }
    """)


def write_mock_remember(directory: Path, state: dict) -> tuple[Path, Path]:
    """Write a standalone Python script mimicking remember.py v2 JSON envelopes."""
    state_path = directory / "mock_remember_state.json"
    log_path = directory / "mock_remember_log.jsonl"
    state_path.write_text(json.dumps(state), encoding="utf-8")
    script = directory / "mock_remember.py"
    script.write_text(textwrap.dedent(f"""
        #!/usr/bin/env python3
        import json, sys
        from pathlib import Path

        state = json.loads(Path({str(state_path)!r}).read_text(encoding="utf-8"))
        with open({str(log_path)!r}, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(sys.argv[1:]) + "\\n")

        args = sys.argv[1:]
        i = 0
        while i < len(args) and args[i] in ("--repo",):
            i += 2
        op = args[i] if i < len(args) else ""
        status = "partial" if state.get("partial") else "ok"

        def emit(rows, complete=True, nxt=None, scope=None):
            doc = {{
                "schema_version": 2,
                "status": status,
                "operation": op,
                "results": rows,
                "delivery": {{"offset": 0, "returned": len(rows), "complete": complete}},
                "scope": scope or {{"snapshot": "snap_mock_01"}},
            }}
            if nxt:
                doc["next"] = nxt
            print(json.dumps(doc))
            sys.exit(0)

        if op == "describe":
            emit([{{"name": "nodes"}}, {{"name": "edges"}}, {{"name": "gaps"}}])
        if op == "show" and len(args) > i + 1 and args[i + 1] == "continue:page2":
            emit(state.get("edges_page2", []), complete=True)
        if op == "query":
            if "--preset" in args:
                name = args[args.index("--preset") + 1]
                emit(state.get("presets", {{}}).get(name, []))
            sql = args[i + 1] if len(args) > i + 1 else ""
            if "FROM edges" in sql:
                if state.get("edges_page2"):
                    emit(
                        state.get("edges_page1", []),
                        complete=False,
                        nxt=[{{"effect": "delivery", "ref": "continue:page2"}}],
                    )
                emit(state.get("edges_page1", []))
            if "FROM nodes" in sql:
                emit(state.get("symbols", []))
            if "FROM gaps" in sql:
                emit(state.get("gaps", []))
            if "session_digests" in sql:
                emit(state.get("digests", []))
            if "episode_links" in sql:
                emit(state.get("revisions", []))
            emit([])
        if op == "trace":
            emit(state.get("trace", []))
        if op == "inspect":
            emit(state.get("inspect", []))
        if op == "signals":
            emit(state.get("signals", []))
        sys.exit(2)
    """).lstrip("\n"), encoding="utf-8")
    return script, log_path


def make_valid_map(facts: dict) -> dict:
    """Build a valid simple terms map.json covering every file in facts."""
    prod = [f["path"] for f in facts["files"]]
    entry_files = [p for p in prod if p.endswith(("entry.ts", "runner.py", "lib.rs"))]
    core_files = [p for p in prod if p not in entry_files]
    caps = []
    if entry_files:
        caps.append({
            "id": "entry_gate",
            "name": "Request Gatekeeper",
            "layer": "entry",
            "category": "core",
            "job": "Receives incoming requests and routes work to the scoring rules.",
            "trigger": "A caller submits a new order or background task.",
            "handoff": "Passes validated inputs into the core rule engine.",
            "if_it_fails": "New requests stop entering while stored records remain safe.",
            "files": entry_files,
        })
    if core_files:
        caps.append({
            "id": "rule_core",
            "name": "Core Rule Engine",
            "layer": "core",
            "category": "safety",
            "job": "Scores incoming work and verifies every safety constraint.",
            "trigger": "Called by the gatekeeper whenever work arrives.",
            "handoff": "Returns a clean pass or fail verdict to the caller.",
            "if_it_fails": "Orders cannot be scored and callers receive a safe error.",
            "files": core_files,
        })
    flows = []
    if len(caps) == 2:
        flows.append({"from": "entry_gate", "to": "rule_core", "label": "runs safety checks"})
    return {
        "schema": "inspector.map/1",
        "title": "Polyglot Demo System",
        "summary": "Processes incoming orders across language workers with shared validation rules.",
        "capabilities": caps,
        "flows": flows,
        "takeaways": ["Core rules stay isolated from request handling so updates stay contained."],
        "glossary": [{"term": "Blast Radius", "plain": "Share of the rest of the software impacted if one piece breaks."}],
    }


def make_valid_files(facts: dict) -> dict:
    """Build hash-matched blurb entries for every product and reference file."""
    entries = {}
    for f in facts["files"]:
        sym = f["symbols"][0]["name"] if f["symbols"] else None
        pieces = []
        if sym:
            pieces.append({
                "symbol": sym,
                "label": "Primary Handler",
                "does": "Runs the main workflow step for this module.",
                "why": "Keeps this behavior separated from surrounding plumbing.",
            })
        entries[f["path"]] = {
            "blobSha": f["blobSha"],
            "kind": "script",
            "role": "Workflow Module",
            "blurb": "Handles one focused job inside the processing pipeline.",
            "whyItExists": "Separates business rules so edits stay predictable.",
            "ifChangedCarelessly": "Callers could receive unexpected results during processing.",
            "pieces": pieces,
        }
    for r in facts["referenceFiles"]:
        entries[r["path"]] = {
            "blobSha": r["blobSha"],
            "kind": r["kind"],
            "role": "Project Blueprint",
            "blurb": "Defines project settings or structure shared across the system.",
            "whyItExists": "Provides a single reference instead of scattering settings in code.",
            "pieces": [{
                "symbol": None,
                "label": "Core Settings Block",
                "does": "Declares shared rules and metadata read at startup.",
                "why": "Lets operators adjust structure without editing program logic.",
            }],
        }
    return {"schema": "inspector.files/1", "entries": entries}

