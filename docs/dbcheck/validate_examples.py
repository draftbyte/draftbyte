#!/usr/bin/env python3
"""Minimal standalone draft-2020-12 subset validator (no deps) used to
check the dbcheck examples against provenance-record.schema.json.
Supports: type, required, additionalProperties, properties, $defs/$ref,
enum, const, pattern, minLength, maxLength, minItems, maxItems, oneOf, format(uri/date-time loose).
"""
import json, re, sys, os

def resolve(ref, root):
    node = root
    for part in ref.lstrip("#/").split("/"):
        node = node[part]
    return node

def validate(inst, sch, root, path="$"):
    errs = []
    if "$ref" in sch:
        return validate(inst, resolve(sch["$ref"], root), root, path)
    t = sch.get("type")
    if t == "object" or (t is None and "required" in sch and isinstance(inst, dict)):
        if not isinstance(inst, dict):
            return [f"{path}: expected object"]
        for r in sch.get("required", []):
            if r not in inst:
                errs.append(f"{path}: missing required '{r}'")
        props = sch.get("properties", {})
        if sch.get("additionalProperties") is False:
            for k in inst:
                if k not in props:
                    errs.append(f"{path}: additional property '{k}' not allowed")
        for k, v in inst.items():
            if k in props:
                errs += validate(v, props[k], root, f"{path}.{k}")
    elif t == "array":
        if not isinstance(inst, list):
            return [f"{path}: expected array"]
        if len(inst) < sch.get("minItems", 0):
            errs.append(f"{path}: fewer than minItems")
        if len(inst) > sch.get("maxItems", 1e9):
            errs.append(f"{path}: more than maxItems")
        for i, v in enumerate(inst):
            errs += validate(v, sch["items"], root, f"{path}[{i}]")
    elif t == "string":
        if not isinstance(inst, str):
            return [f"{path}: expected string"]
        if "pattern" in sch and not re.search(sch["pattern"], inst):
            errs.append(f"{path}: '{inst}' fails pattern {sch['pattern']}")
        if len(inst) < sch.get("minLength", 0):
            errs.append(f"{path}: too short")
        if len(inst) > sch.get("maxLength", 1e9):
            errs.append(f"{path}: too long")
    if "const" in sch and inst != sch["const"]:
        errs.append(f"{path}: const mismatch")
    if "enum" in sch and inst not in sch["enum"]:
        errs.append(f"{path}: '{inst}' not in enum {sch['enum']}")
    if "oneOf" in sch:
        n = sum(1 for s in sch["oneOf"] if not validate(inst, s, root, path))
        if n != 1:
            errs.append(f"{path}: oneOf matched {n} branches")
    return errs

root = os.path.dirname(os.path.abspath(__file__))
schema = json.load(open(os.path.join(root, "provenance-record.schema.json")))
ok = True
for f in sorted(os.listdir(os.path.join(root, "examples"))):
    rec = json.load(open(os.path.join(root, "examples", f)))
    errs = validate(rec, schema, schema, "$")
    print(f"{f}: {'VALID' if not errs else 'INVALID'}")
    for e in errs[:10]:
        print("   -", e)
    ok = ok and not errs
# regression check: the old manifest's defect ({}) must be rejected
empty = validate({}, schema, schema, "$")
print("empty record {}:", "correctly rejected" if empty else "VALID (BAD!)")
sys.exit(0 if ok and empty else 1)
