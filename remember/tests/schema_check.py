"""Stdlib validator for the JSON Schema subset used by remember's own output schemas (tests/schemas/).

Driven by the schema files themselves, so tests track the schema rather than a hand-copied mirror.
"""
import json
import re
from pathlib import Path

SCHEMAS = Path(__file__).resolve().parent / "schemas"
SCHEMA_PATH = SCHEMAS / "context-packet.v1.json"
TYPES = {"object": dict, "array": list, "string": str, "boolean": bool, "number": (int, float)}


def validate(doc, schema=None, at="$", root=None):
    """List of error strings; empty means valid. Supports type/const/enum/required/properties/
    additionalProperties:false/items/$ref/oneOf/minLength/minItems/pattern/minimum."""
    root = root or schema or json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    schema = schema or root
    if "$ref" in schema:
        schema = root["$defs"][schema["$ref"].rsplit("/", 1)[-1]]
    if "oneOf" in schema:
        ok = sum(not validate(doc, branch, at, root) for branch in schema["oneOf"])
        return [] if ok == 1 else [f"{at}: matches {ok} of {len(schema['oneOf'])} oneOf branches"]
    kind = schema.get("type")
    if kind == "integer":
        if isinstance(doc, bool) or not isinstance(doc, int):
            return [f"{at}: expected integer"]
    elif kind and (not isinstance(doc, TYPES[kind]) or (kind != "boolean" and isinstance(doc, bool))):
        return [f"{at}: expected {kind}"]
    errs = []
    if "const" in schema and doc != schema["const"]:
        errs.append(f"{at}: expected {schema['const']!r}")
    if "enum" in schema and doc not in schema["enum"]:
        errs.append(f"{at}: expected one of {schema['enum']}")
    if isinstance(doc, str):
        if len(doc) < schema.get("minLength", 0):
            errs.append(f"{at}: too short")
        if "pattern" in schema and not re.search(schema["pattern"], doc):
            errs.append(f"{at}: does not match {schema['pattern']}")
    if isinstance(doc, int) and "minimum" in schema and doc < schema["minimum"]:
        errs.append(f"{at}: below {schema['minimum']}")
    if isinstance(doc, dict):
        props = schema.get("properties", {})
        errs += [f"{at}.{k}: required" for k in schema.get("required", ()) if k not in doc]
        if schema.get("additionalProperties") is False:
            errs += [f"{at}.{k}: unknown field" for k in doc if k not in props]
        for key, value in doc.items():
            if key in props:
                errs += validate(value, props[key], f"{at}.{key}", root)
    if isinstance(doc, list) and len(doc) < schema.get("minItems", 0):
        errs.append(f"{at}: too few items")
    if isinstance(doc, list) and "items" in schema:
        for i, item in enumerate(doc):
            errs += validate(item, schema["items"], f"{at}[{i}]", root)
    return errs
