"""Strict deterministic validator and capability aggregator (stdlib only).
Enforces ASCII-only prose, character caps, simple terms jargon/digit firewalls,
100% file partition in map.json, real edge backing on flows, 100% hash-matched
blurbs in files.json, real symbols, and 1:1 Watch-Out coverage in ledger.jsonl.
"""
from __future__ import annotations
import json
import re
from collections import deque
from datetime import datetime
from pathlib import Path
from scan_facts import git_out
SCHEMA_DIR = Path(__file__).resolve().parent.parent / "schemas"
LAYERS = ("entry", "core", "integration", "foundation")
CATEGORIES = ("core", "safety", "integration", "foundation")
FLAGS = ("COUPLING_JUMP", "UNVERIFIED_CHANGE", "TEST_WEAKENED", "BLOAT_CEILING", "NEW_DEPENDENCY", "SESSION_THRASH", "DESIGN_REVERSAL")
FLAG_ORDER = list(FLAGS)
JARGON_RE = re.compile(r"(`[^`]+`|\b[\w./-]+\.(?:ts|tsx|js|jsx|mjs|cjs|py|rs|go|json|jsonl|md|html|css|scss|toml|yml|yaml|sh)\b)")
DIGIT_RE = re.compile(r"\b\d+(?:\.\d+)?%?")
SLUG_RE = re.compile(r"^[a-z][a-z0-9_]{1,39}$")
LIMITS = {"title": 90, "summary": 420, "cap_name": 48, "job": 220, "trigger": 180, "handoff": 180, "if_it_fails": 220, "flow_label": 48, "takeaway": 220, "term": 40, "term_plain": 180, "role": 48, "blurb": 220, "why_exists": 180, "careless": 180, "piece_label": 48, "piece_text": 160, "headline": 90, "rec_summary": 260, "what_changed": 160, "strength": 180, "watch_plain": 220, "pushback": 220}
def load_schema(filename):
    return json.loads((SCHEMA_DIR / filename).read_text(encoding="utf-8"))
def _is_type(value, kind):
    checks = {"object": lambda: isinstance(value, dict), "array": lambda: isinstance(value, list), "string": lambda: isinstance(value, str), "integer": lambda: isinstance(value, int) and not isinstance(value, bool), "number": lambda: isinstance(value, (int, float)) and not isinstance(value, bool), "boolean": lambda: isinstance(value, bool), "null": lambda: value is None}
    return checks[kind]() if kind in checks else True
def _check_datetime(value):
    text = value.replace("Z", "+00:00") if value.endswith("Z") else value
    try:
        datetime.fromisoformat(text)
        return True
    except ValueError:
        return False
def validate_schema(value, schema, where="$", errors=None):
    errors = [] if errors is None else errors
    if not isinstance(schema, dict):
        return errors
    if "const" in schema and value != schema["const"]: errors.append(f"{where}: must equal {schema['const']!r}")
    if "enum" in schema and value not in schema["enum"]: errors.append(f"{where}: {value!r} not in enum {schema['enum']}")
    kinds = schema.get("type")
    if kinds:
        allowed = kinds if isinstance(kinds, list) else [kinds]
        if not any(_is_type(value, k) for k in allowed):
            errors.append(f"{where}: expected {'|'.join(allowed)}"); return errors
    if isinstance(value, dict):
        for key in schema.get("required", []):
            if key not in value:
                errors.append(f"{where}: missing required property {key!r}")
        props = schema.get("properties", {})
        extra = schema.get("additionalProperties", True)
        for key, val in value.items():
            child = f"{where}.{key}"
            if key in props: validate_schema(val, props[key], child, errors)
            elif extra is False: errors.append(f"{where}: unexpected property {key!r}")
            elif isinstance(extra, dict): validate_schema(val, extra, child, errors)
    if isinstance(value, list):
        if "minItems" in schema and len(value) < schema["minItems"]: errors.append(f"{where}: has {len(value)} items, need >= {schema['minItems']}")
        if "maxItems" in schema and len(value) > schema["maxItems"]: errors.append(f"{where}: has {len(value)} items, need <= {schema['maxItems']}")
        if schema.get("uniqueItems"):
            seen = set()
            for item in value:
                key = json.dumps(item, sort_keys=True)
                if key in seen: errors.append(f"{where}: duplicate item {item!r}")
                seen.add(key)
        if isinstance(schema.get("items"), dict):
            for i, item in enumerate(value):
                validate_schema(item, schema["items"], f"{where}[{i}]", errors)
    if isinstance(value, str):
        if "minLength" in schema and len(value) < schema["minLength"]: errors.append(f"{where}: {len(value)} chars < {schema['minLength']}")
        if "maxLength" in schema and len(value) > schema["maxLength"]: errors.append(f"{where}: {len(value)} chars > {schema['maxLength']}")
        if "pattern" in schema and not re.search(schema["pattern"], value):
            errors.append(f"{where}: does not match {schema['pattern']}")
        if schema.get("format") == "date-time" and not _check_datetime(value): errors.append(f"{where}: invalid date-time {value!r}")
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        if "minimum" in schema and value < schema["minimum"]: errors.append(f"{where}: {value} < minimum {schema['minimum']}")
        if "maximum" in schema and value > schema["maximum"]: errors.append(f"{where}: {value} > maximum {schema['maximum']}")
    return errors
def ascii_errors(value, where="$"):
    errors = []
    if isinstance(value, str):
        bad = sorted({c for c in value if ord(c) > 127})
        if bad:
            errors.append(f"{where}: non-ASCII characters {' '.join(bad)}")
    elif isinstance(value, dict):
        for k, v in value.items():
            errors.extend(ascii_errors(v, f"{where}.{k}"))
    elif isinstance(value, list):
        for i, v in enumerate(value):
            errors.extend(ascii_errors(v, f"{where}[{i}]"))
    return errors
def prose_errors(text, where):
    errors = []
    if isinstance(text, str):
        m = JARGON_RE.search(text)
        if m:
            errors.append(f"{where}: jargon or file name in prose: {m.group(0)!r}")
        if DIGIT_RE.search(text):
            errors.append(f"{where}: measured digit in prose")
    return errors
def _check_text(errors, warnings, val, where, cap, required=True, plain=True,
                allow_digits=False):
    if not isinstance(val, str) or not val.strip():
        if required:
            errors.append(f"{where} is empty")
        return
    if len(val) > cap:
        errors.append(f"{where} is {len(val)} chars > {cap}")
    bad = sorted({c for c in val if ord(c) > 127})
    if bad:
        errors.append(f"{where} has non-ASCII: {''.join(bad)}")
    if plain:
        if JARGON_RE.search(val):
            warnings.append(f"jargon in {where}: {val}")
        if not allow_digits and DIGIT_RE.search(val):
            warnings.append(f"measured number in {where}: {val}")
def validate_ledger_entry(entry, cap_ids=None, idx_label="entry"):
    errors, warnings = [], []
    errors += validate_schema(entry, load_schema("ledger-entry.v1.schema.json"))
    errors += ascii_errors(entry, idx_label)
    nar = entry.get("narrative") or {}
    met = entry.get("metrics") or {}
    _check_text(errors, warnings, nar.get("headline"), f"{idx_label}.headline", LIMITS["headline"])
    _check_text(errors, warnings, nar.get("summary"), f"{idx_label}.summary", LIMITS["rec_summary"])
    caps = nar.get("capabilities") or []
    if not isinstance(caps, list) or not caps:
        errors.append(f"{idx_label}.capabilities must list at least 1 capability")
    elif cap_ids is not None:
        for cid in caps:
            if cid not in cap_ids:
                errors.append(f"{idx_label}.capabilities references unknown id: {cid}")
    for i, item in enumerate(nar.get("what_changed") or []):
        _check_text(errors, warnings, item, f"{idx_label}.what_changed[{i}]", LIMITS["what_changed"])
    for i, item in enumerate(nar.get("strengths") or []):
        _check_text(errors, warnings, item, f"{idx_label}.strengths[{i}]", LIMITS["strength"])
    watchouts = nar.get("watchouts") or []
    seen_flags = set()
    for i, w in enumerate(watchouts):
        if not isinstance(w, dict):
            errors.append(f"{idx_label}.watchouts[{i}] must be an object")
            continue
        flg = w.get("flag")
        if flg not in (*FLAGS, "ADVISORY"):
            errors.append(f"{idx_label}.watchouts[{i}] invalid flag: {flg}")
        else:
            seen_flags.add(flg)
        _check_text(errors, warnings, w.get("plain"), f"{idx_label}.watchouts[{i}].plain",
                    LIMITS["watch_plain"])
        _check_text(errors, warnings, w.get("pushback"), f"{idx_label}.watchouts[{i}].pushback",
                    LIMITS["pushback"], plain=False)
    for req_flag in met.get("flags") or []:
        if req_flag not in seen_flags:
            errors.append(
                f"{idx_label}: triggered flag {req_flag} missing from narrative.watchouts"
            )
    return errors, warnings
def _validate_map(map_data, file_map, errors, warnings):
    errors += validate_schema(map_data, load_schema("map.v1.schema.json"))
    errors += ascii_errors(map_data, "map")
    _check_text(errors, warnings, map_data.get("title"), "map.title", LIMITS["title"], plain=False)
    _check_text(errors, warnings, map_data.get("summary"), "map.summary", LIMITS["summary"])
    file_to_cap, cap_ids = {}, set()
    raw_caps = map_data.get("capabilities") or []
    if not (1 <= len(raw_caps) <= 8):
        errors.append(f"map.capabilities needs 1-8 items (has {len(raw_caps)})")
    for cap in raw_caps:
        if not isinstance(cap, dict):
            continue
        cid = cap.get("id")
        if not isinstance(cid, str) or not SLUG_RE.match(cid) or cid in cap_ids:
            errors.append(f"invalid or duplicate capability id: {cid}")
            continue
        cap_ids.add(cid)
        if cap.get("layer") not in LAYERS:
            errors.append(f"capability {cid}: invalid layer {cap.get('layer')}")
        if cap.get("category") not in CATEGORIES:
            warnings.append(f"capability {cid}: unknown category {cap.get('category')}")
        _check_text(errors, warnings, cap.get("name"), f"{cid}.name", LIMITS["cap_name"], plain=False)
        for fld in ("job", "trigger", "handoff", "if_it_fails"):
            _check_text(errors, warnings, cap.get(fld), f"{cid}.{fld}", LIMITS[fld])
        for fpath in cap.get("files") or []:
            if fpath not in file_map:
                errors.append(f"capability {cid} cites unknown product file: {fpath}")
            elif fpath in file_to_cap:
                errors.append(f"file {fpath} assigned twice: {file_to_cap[fpath]}, {cid}")
            else:
                file_to_cap[fpath] = cid
    for fpath in file_map:
        if fpath not in file_to_cap:
            errors.append(f"unassigned product file in map.json: {fpath}")
    cap_fwd = {cid: set() for cid in cap_ids}
    return file_to_cap, cap_ids
def _validate_flows(map_data, facts, file_to_cap, cap_ids, errors, warnings):
    cap_fwd = {cid: set() for cid in cap_ids}
    for e in facts.get("edges", ()):
        a, b = file_to_cap.get(e["from"]), file_to_cap.get(e["to"])
        if a and b and a != b:
            cap_fwd[a].add(b)
    for fl in map_data.get("flows") or []:
        if not isinstance(fl, dict):
            continue
        src, dst = fl.get("from"), fl.get("to")
        if src not in cap_ids or dst not in cap_ids:
            errors.append(f"flow references unknown capability: {src} -> {dst}")
        elif dst not in cap_fwd.get(src, set()):
            errors.append(f"unbacked flow {src} -> {dst}: no real edge in facts.json")
        _check_text(errors, warnings, fl.get("label"), f"flow {src}->{dst}",
                    LIMITS["flow_label"])
    for i, tk in enumerate(map_data.get("takeaways") or []):
        _check_text(errors, warnings, tk, f"map.takeaways[{i}]", LIMITS["takeaway"])
    for i, gl in enumerate(map_data.get("glossary") or []):
        if not isinstance(gl, dict):
            continue
        _check_text(errors, warnings, gl.get("term"), f"map.glossary[{i}].term",
                    LIMITS["term"], plain=False)
        _check_text(errors, warnings, gl.get("plain"), f"map.glossary[{i}].plain",
                    LIMITS["term_plain"])
def _validate_files(files_data, file_map, ref_map, errors, warnings):
    if not isinstance(files_data, dict):
        errors.append("files.json: must be an object")
        return
    errors += validate_schema(files_data, load_schema("files.v1.schema.json"))
    errors += ascii_errors(files_data, "files")
    if files_data.get("schema") != "inspector.files/1":
        errors.append("files.json: schema must be inspector.files/1")
    entries = files_data.get("entries") or {}
    expected = set(file_map) | set(ref_map)
    for p in sorted(expected - set(entries)):
        errors.append(f"files.json missing blurb for: {p}")
    for p in sorted(set(entries) - expected):
        errors.append(f"files.json has orphan blurb for deleted/excluded file: {p}")
    for p in sorted(expected & set(entries)):
        rec = entries[p]
        if not isinstance(rec, dict):
            errors.append(f"files.json[{p}]: entry must be an object")
            continue
        is_script = p in file_map
        live_sha = file_map[p]["blobSha"] if is_script else ref_map[p]["blobSha"]
        if rec.get("blobSha") != live_sha:
            warnings.append(f"stale blurb in files.json for {p} (blobSha mismatch)")
        if is_script and rec.get("kind") != "script":
            errors.append(f"files.json[{p}]: product file must have kind='script'")
        if not is_script and rec.get("kind") == "script":
            errors.append(f"files.json[{p}]: reference file cannot have kind='script'")
        _check_text(errors, warnings, rec.get("role"), f"files[{p}].role", LIMITS["role"])
        _check_text(errors, warnings, rec.get("blurb"), f"files[{p}].blurb", LIMITS["blurb"])
        _check_text(errors, warnings, rec.get("whyItExists"), f"files[{p}].whyItExists",
                    LIMITS["why_exists"])
        if rec.get("ifChangedCarelessly"):
            _check_text(errors, warnings, rec.get("ifChangedCarelessly"),
                        f"files[{p}].ifChangedCarelessly", LIMITS["careless"], required=False)
        known_syms = {s["name"] for s in file_map[p]["symbols"]} if is_script else set()
        pieces = rec.get("pieces") or []
        if not isinstance(pieces, list):
            continue
        for i, pc in enumerate(pieces):
            if not isinstance(pc, dict):
                continue
            sym = pc.get("symbol")
            if is_script:
                if sym is not None and sym not in known_syms:
                    errors.append(f"files[{p}].pieces[{i}]: unknown symbol {sym!r}")
            elif sym is not None:
                errors.append(f"files[{p}].pieces[{i}]: non-script piece must set symbol=null")
            _check_text(errors, warnings, pc.get("label"), f"files[{p}].pieces[{i}].label",
                        LIMITS["piece_label"])
            _check_text(errors, warnings, pc.get("does"), f"files[{p}].pieces[{i}].does",
                        LIMITS["piece_text"])
            _check_text(errors, warnings, pc.get("why"), f"files[{p}].pieces[{i}].why",
                        LIMITS["piece_text"])
def validate_map(map_data, facts=None):
    errors, warnings = [], []
    file_map = {f["path"]: f for f in (facts or {}).get("files", [])}
    file_to_cap, cap_ids = _validate_map(map_data, file_map, errors, warnings)
    if facts is not None:
        _validate_flows(map_data, facts, file_to_cap, cap_ids, errors, warnings)
    return errors + warnings
def validate_all(root, facts, map_data, files_data, ledger_rows, strict=True):
    errors, warnings = [], []
    errors += validate_schema(facts, load_schema("facts.v2.schema.json"))
    errors += ascii_errors(facts, "facts")
    file_map = {f["path"]: f for f in facts.get("files", ())}
    ref_map = {r["path"]: r for r in facts.get("referenceFiles", ())}
    file_to_cap, cap_ids = _validate_map(map_data, file_map, errors, warnings)
    _validate_flows(map_data, facts, file_to_cap, cap_ids, errors, warnings)
    _validate_files(files_data, file_map, ref_map, errors, warnings)
    squashed = set()
    seen_rollups = set()
    for i, row in enumerate(ledger_rows):
        le, lw = validate_ledger_entry(row, cap_ids, f"ledger[{i}]")
        errors.extend(le)
        warnings.extend(lw)
        if row.get("entryType") == "rollup":
            key = tuple(row.get("includedRevs", []))
            if key in seen_rollups:
                errors.append(f"ledger[{i}]: duplicate rollup for included commits")
            seen_rollups.add(key)
        rev = row.get("rev")
        if rev and git_out(root, "cat-file", "-e", rev) is None:
            squashed.add(rev)
    if strict and warnings:
        errors.extend(f"strict: {w}" for w in warnings)
        warnings = []
    if errors:
        raise ValueError("Validation failed:\n- " + "\n- ".join(errors))
    capabilities, _ = aggregate_capabilities(facts, map_data)
    return capabilities, warnings, squashed
def aggregate_capabilities(facts, map_data):
    """Roll facts up to capabilities without double-counting test or product LoC."""
    file_map = {f["path"]: f for f in facts.get("files", [])}
    file_to_cap = {}
    cap_ids = []
    for cap in map_data.get("capabilities", []):
        cid = cap["id"]
        cap_ids.append(cid)
        for path in cap.get("files", []):
            if path in file_map:
                file_to_cap[path] = cid
    file_rev = {path: [] for path in file_map}
    cap_forward = {cid: set() for cid in cap_ids}
    for edge in facts.get("edges", []):
        src, dst = edge.get("from"), edge.get("to")
        if src in file_rev and dst in file_rev:
            file_rev[dst].append(src)
        a, b = file_to_cap.get(src), file_to_cap.get(dst)
        if a and b and a != b:
            cap_forward[a].add(b)
    primary_tests = {cid: [] for cid in cap_ids}
    covering_tests = {cid: set() for cid in cap_ids}
    for test in facts.get("tests", []):
        if test.get("isHelper"):
            continue
        counts = {}
        for target in test.get("targets", []):
            cid = file_to_cap.get(target)
            if not cid:
                continue
            counts[cid] = counts.get(cid, 0) + 1
            covering_tests[cid].add(test["path"])
        primary_from_target = file_to_cap.get(test.get("primaryTarget")) if test.get("primaryTarget") else None
        ranked = sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))
        primary_cap = ranked[0][0] if ranked else primary_from_target
        if primary_cap:
            primary_tests[primary_cap].append(test)
    def rate_safety(ratio, inline):
        if ratio >= 0.4 or (inline and ratio >= 0.15):
            return "Strong"
        if ratio >= 0.15 or inline:
            return "Moderate"
        if ratio > 0:
            return "Thin"
        return "None"
    total_prod_loc = max(1, sum(f.get("lines", 0) for f in file_map.values()))
    total_prod_files = max(1, len(file_map))
    capabilities = []
    for cap in map_data.get("capabilities", []):
        cid = cap["id"]
        member_paths = [p for p in cap.get("files", []) if p in file_map]
        member_files = [file_map[p] for p in member_paths]
        member_set = set(member_paths)
        lines = sum(f.get("lines", 0) for f in member_files)
        churn = sum(f.get("churn90d", 0) for f in member_files)
        impacted = set(member_set)
        queue = deque(member_set)
        while queue:
            cur = queue.popleft()
            for dep in file_rev.get(cur, ()):
                if dep not in impacted:
                    impacted.add(dep)
                    queue.append(dep)
        external = [p for p in impacted if p not in member_set]
        blast_pct = round((len(external) / max(1, total_prod_files - len(member_set))) * 100)
        reverse_caps = sorted({file_to_cap[p] for p in external if p in file_to_cap})
        p_tests = primary_tests.get(cid, [])
        test_lines = sum(t.get("lines", 0) for t in p_tests)
        inline = any(f.get("hasInlineTests") for f in member_files)
        safety = rate_safety(test_lines / max(1, lines), inline)
        out = dict(cap)
        out.update({
            "lines": lines,
            "sharePct": round((lines / total_prod_loc) * 100),
            "fileCount": len(member_files),
            "churn90d": churn,
            "blastPct": blast_pct,
            "testLines": test_lines,
            "testFiles": sorted(covering_tests.get(cid, set())),
            "safetyNet": safety,
            "deps": sorted(cap_forward.get(cid, set())),
            "impactedCaps": reverse_caps,
            "fileDetails": [
                {"path": f["path"], "lines": f["lines"], "blastPct": f["blastPct"],
                 "churn90d": f["churn90d"]}
                for f in member_files
            ],
        })
        capabilities.append(out)
    return capabilities, total_prod_loc
