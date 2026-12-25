#!/usr/bin/env python3
"""
schemify — turn messy CSV/JSON into clean, typed schemas.

Usage:
    python schemify.py infer INPUT [options]

Examples:
    python schemify.py infer data.csv
    python schemify.py infer data.json --format pydantic --schema-out schema.py
    python schemify.py infer data.csv --format all --clean-out clean.json
"""

import argparse
import csv
import json
import keyword
import math
import re
import sys
from collections import Counter, OrderedDict
from datetime import datetime
from pathlib import Path

NULL_TOKENS = {"", "na", "n/a", "null", "none", "nan", "nil", "-", "--", "?", "unknown", "undefined"}
BOOL_TRUE = {"true", "yes", "y", "t"}
BOOL_FALSE = {"false", "no", "n", "f"}

DATE_FORMATS = [
    ("%Y-%m-%dT%H:%M:%S", "datetime"),
    ("%Y-%m-%d %H:%M:%S", "datetime"),
    ("%Y-%m-%d", "date"),
    ("%Y/%m/%d", "date"),
    ("%m/%d/%Y", "date"),
    ("%d/%m/%Y", "date"),
    ("%m-%d-%Y", "date"),
]

# Excel and many Windows tools start UTF-8 files with a byte order mark; this drops it
# (otherwise the first column is called "\ufeffid") and reads files without one as usual.
READ_ENCODING = "utf-8-sig"

INT_RE = re.compile(r"^[+-]?\d+$")
FLOAT_RE = re.compile(r"^[+-]?(\d+\.\d*|\.\d+|\d+)([eE][+-]?\d+)?$")


# "01234" is a ZIP code, an account or a phone number: as a number it would lose its zeros
LEADING_ZERO_RE = re.compile(r"^[+-]?0\d")


def is_null_token(value):
    if value is None:
        return True
    return str(value).strip().lower() in NULL_TOKENS


def parse_date(s, day_first=False):
    """Return (type_name, ISO text) if `s` is a date or a date and time, else None."""
    formats = DATE_FORMATS
    if day_first:
        # 25/12/2024 before 12/25/2024
        formats = sorted(DATE_FORMATS, key=lambda f: f[0] != "%d/%m/%Y")
    for fmt, kind in formats:
        try:
            dt = datetime.strptime(s, fmt)
        except ValueError:
            continue
        return kind, dt.date().isoformat() if kind == "date" else dt.isoformat()
    return None


SLASH_DATE_RE = re.compile(r"^(\d{1,2})/(\d{1,2})/\d{4}$")


def is_day_first(raws):
    """Whether a column writes 1 February as 01/02: only if some value can't be read
    the other way (25/12/2024), and none says the opposite."""
    pairs = [SLASH_DATE_RE.match(raw.strip()) for raw in raws if isinstance(raw, str)]
    pairs = [(int(m[1]), int(m[2])) for m in pairs if m]
    return any(a > 12 for a, _ in pairs) and not any(b > 12 for _, b in pairs)


def classify_scalar(raw, day_first=False):
    """Return (type_name, cleaned_value) for a single raw value."""
    if isinstance(raw, list):
        return "array", raw
    if isinstance(raw, dict):
        return "object", raw
    if is_null_token(raw):
        return "null", None
    if isinstance(raw, bool):
        return "bool", raw
    if isinstance(raw, int):
        return "int", raw
    if isinstance(raw, float):
        return "float", raw
    s = str(raw).strip()
    low = s.lower()

    if low in BOOL_TRUE:
        return "bool", True
    if low in BOOL_FALSE:
        return "bool", False

    if LEADING_ZERO_RE.match(s) and (INT_RE.match(s) or FLOAT_RE.match(s)):
        return "string", s

    # past the range of a float: "1e999" would be read as infinity, which JSON can't write
    if FLOAT_RE.match(s) and math.isinf(float(s)):
        return "string", s

    if INT_RE.match(s):
        try:
            return "int", int(s)
        except ValueError:
            pass

    if FLOAT_RE.match(s):
        try:
            return "float", float(s)
        except ValueError:
            pass

    return parse_date(s, day_first) or ("string", s)


def clean_value(raw, column_type, day_first=False):
    """The cleaned value, in the type its whole column turned out to have."""
    t, cleaned = classify_scalar(raw, day_first)
    if t == "null" or t == column_type:
        return cleaned
    if column_type == "float":
        return float(cleaned)
    if column_type == "datetime":
        return f"{cleaned}T00:00:00"  # a date in a column of dates with times
    # a mixed column is text: keep each value as it was written ("no", not False)
    return raw.strip() if isinstance(raw, str) else json.dumps(raw, ensure_ascii=False)


def widen(t1, t2):
    """Combine two inferred types into the loosest common type that fits both."""
    if t1 == t2:
        return t1
    types = {t1, t2}
    if "null" in types:
        other = types - {"null"}
        return other.pop() if other else "null"
    if types == {"int", "float"}:
        return "float"
    if types == {"date", "datetime"}:
        return "datetime"
    if types == {"array"} or types == {"object"}:
        return types.pop()
    return "string"


def flatten(obj, prefix=""):
    """Flatten nested dicts using dot notation. Lists/arrays are kept as-is, and so are
    empty dicts, which have no fields to stand in for them."""
    items = {}
    if isinstance(obj, dict):
        for k, v in obj.items():
            key = f"{prefix}.{k}" if prefix else str(k)
            if isinstance(v, dict) and v:
                items.update(flatten(v, key))
            else:
                items[key] = v
    else:
        items[prefix or "value"] = obj
    return items


def dedupe_fieldnames(names):
    """Rename duplicate CSV header names (id, id -> id, id__2) so no column is
    silently overwritten/lost."""
    taken = set(names)
    seen = {}
    result = []
    for n in names:
        if n not in seen:
            seen[n] = 1
            result.append(n)
        else:
            seen[n] += 1
            # the file may already have a column called id__2
            while f"{n}__{seen[n]}" in taken:
                seen[n] += 1
            taken.add(f"{n}__{seen[n]}")
            result.append(f"{n}__{seen[n]}")
    return result


def load_delimited(p, delim):
    with open(p, "r", encoding=READ_ENCODING, newline="") as f:
        raw_reader = csv.reader(f, delimiter=delim)
        # blank lines above the header are skipped, as they are everywhere else
        header = next((row for row in raw_reader if row), None)
        if header is None:
            return []
        fieldnames = dedupe_fieldnames(header)
        if fieldnames != header:
            print(f"warning: {p.name} has duplicate column headers; duplicates were "
                  f"renamed ({', '.join(f'{a} -> {b}' for a, b in zip(header, fieldnames) if a != b)})",
                  file=sys.stderr)

    with open(p, "r", encoding=READ_ENCODING, newline="") as f:
        reader = csv.DictReader(f, fieldnames=fieldnames, delimiter=delim, restkey="_overflow")
        next(reader)  # skip the header line itself, already captured above
        rows = []
        saw_overflow = False
        for row in reader:
            if "_overflow" in row:
                saw_overflow = True
            rows.append(dict(row))
        if saw_overflow:
            print(f"warning: some rows in {p.name} have more columns than the header; "
                  f"extra values were collected into an '_overflow' field", file=sys.stderr)
        return rows


def load_records(path):
    p = Path(path)
    suffix = p.suffix.lower()

    if suffix == ".json":
        with open(p, "r", encoding=READ_ENCODING) as f:
            data = json.load(f)
        if isinstance(data, dict):
            data = [data]
        return [flatten(rec) if isinstance(rec, dict) else {"value": rec} for rec in data]

    if suffix in (".csv", ".tsv"):
        delim = "\t" if suffix == ".tsv" else ","
        return load_delimited(p, delim)

    # Fall back: sniff content
    with open(p, "r", encoding=READ_ENCODING) as f:
        head = f.read(2048)
    if head.strip().startswith("{") or head.strip().startswith("["):
        with open(p, "r", encoding=READ_ENCODING) as f:
            data = json.load(f)
        if isinstance(data, dict):
            data = [data]
        return [flatten(rec) if isinstance(rec, dict) else {"value": rec} for rec in data]

    raise ValueError(f"Unrecognized file type '{suffix}'. Use .csv, .tsv, or .json")


class FieldStats:
    def __init__(self, name):
        self.name = name
        self.inferred_type = None
        self.n_total = 0
        self.n_null = 0
        self.samples = []
        self.uniques = set()

    def observe(self, cleaned):
        self.n_total += 1
        if cleaned is None:
            self.n_null += 1
        else:
            if len(self.samples) < 3:
                self.samples.append(cleaned)
            key = json.dumps(cleaned, default=str) if isinstance(cleaned, (list, dict)) else cleaned
            self.uniques.add(key)

    @property
    def nullable(self):
        return self.n_null > 0

    @property
    def pct_missing(self):
        return 100.0 * self.n_null / self.n_total if self.n_total else 0.0


def infer_schema(records):
    fields = OrderedDict()
    for rec in records:
        for k in rec.keys():
            if k not in fields:
                fields[k] = FieldStats(k)

    cleaned_records = [{} for _ in records]
    for k, stat in fields.items():
        raws = [rec.get(k) for rec in records]
        day_first = is_day_first(raws)
        # first settle the type of the whole column, then clean every value to fit it
        for raw in raws:
            t = classify_scalar(raw, day_first)[0]
            stat.inferred_type = t if stat.inferred_type is None else widen(stat.inferred_type, t)
        for raw, out in zip(raws, cleaned_records):
            out[k] = clean_value(raw, stat.inferred_type, day_first)
            stat.observe(out[k])

    for stat in fields.values():
        if stat.inferred_type is None:
            stat.inferred_type = "string"

    return fields, cleaned_records


PY_TYPE = {"int": "int", "float": "float", "bool": "bool", "date": "str", "datetime": "str",
           "string": "str", "array": "list", "object": "dict"}
TS_TYPE = {"int": "number", "float": "number", "bool": "boolean", "date": "string", "datetime": "string",
           "string": "string", "array": "any[]", "object": "Record<string, any>"}
JSONSCHEMA_TYPE = {"int": "integer", "float": "number", "bool": "boolean", "date": "string", "datetime": "string",
                    "string": "string", "array": "array", "object": "object"}


def to_json_schema(fields, title="Schema"):
    props, required = {}, []
    for name, stat in fields.items():
        t = JSONSCHEMA_TYPE.get(stat.inferred_type, "string")
        prop = {"type": [t, "null"] if stat.nullable else t}
        if stat.inferred_type in ("date", "datetime"):
            prop["format"] = stat.inferred_type
        props[name] = prop
        if not stat.nullable:
            required.append(name)
    schema = {
        "$schema": "http://json-schema.org/draft-07/schema#",
        "title": title,
        "type": "object",
        "properties": props,
        "required": required,
    }
    return json.dumps(schema, indent=2, ensure_ascii=False)


def sanitize_identifier(name):
    ident = re.sub(r"[^0-9a-zA-Z_]", "_", name)
    # a digit can't start a name, and Pydantic ignores fields that start with "_"
    if not ident or ident[0].isdigit() or ident[0] == "_":
        ident = f"f_{ident.lstrip('_')}"
    return f"{ident}_" if keyword.iskeyword(ident) else ident


def python_names(fields):
    """Field name -> Python attribute name. "a b" and "a-b" both become a_b, so
    later ones are numbered, like duplicate CSV headers. Names that are already
    fine are never changed."""
    result = {n: n for n in fields if sanitize_identifier(n) == n}
    taken = set(result)
    for name in fields:
        if name in result:
            continue
        base = ident = sanitize_identifier(name)
        n = 2
        while ident in taken:
            ident = f"{base}__{n}"
            n += 1
        taken.add(ident)
        result[name] = ident
    return result


def quoted(name):
    return json.dumps(name, ensure_ascii=False)


def to_pydantic(fields, class_name="Schema"):
    idents = python_names(fields)
    needs_optional = any(s.nullable for s in fields.values())
    needs_alias = any(ident != name for name, ident in idents.items())
    lines = [f"from pydantic import BaseModel{', Field' if needs_alias else ''}"]
    if needs_optional:
        lines.append("from typing import Optional")
    lines += ["", "", f"class {class_name}(BaseModel):"]
    if not fields:
        lines.append("    pass")
    for name, stat in fields.items():
        ident = idents[name]
        py_t = PY_TYPE.get(stat.inferred_type, "str")
        line = f"    {ident}: Optional[{py_t}]" if stat.nullable else f"    {ident}: {py_t}"
        if ident != name:
            # the alias lets the model read the data under its original name
            line += f" = Field({'default=None, ' if stat.nullable else ''}alias={quoted(name)})"
        elif stat.nullable:
            line += " = None"
        lines.append(line)
    return "\n".join(lines) + "\n"


def to_dataclass(fields, class_name="Schema"):
    idents = python_names(fields)
    needs_optional = any(s.nullable for s in fields.values())
    lines = ["from dataclasses import dataclass"]
    if needs_optional:
        lines.append("from typing import Optional")
    lines += ["", "", "@dataclass", f"class {class_name}:"]
    if not fields:
        lines.append("    pass")
    # required (non-nullable) fields first, then optional ones, since dataclasses
    # require defaults to come last
    for name, stat in sorted(fields.items(), key=lambda item: item[1].nullable):
        ident = idents[name]
        py_t = PY_TYPE.get(stat.inferred_type, "str")
        line = f"    {ident}: Optional[{py_t}] = None" if stat.nullable else f"    {ident}: {py_t}"
        if ident != name:
            line += f"  # original field: {quoted(name)}"
        lines.append(line)
    return "\n".join(lines) + "\n"


def to_typescript(fields, interface_name="Schema"):
    lines = [f"interface {interface_name} {{"]
    for name, stat in fields.items():
        ts_t = TS_TYPE.get(stat.inferred_type, "string")
        opt = "?" if stat.nullable else ""
        null = " | null" if stat.nullable else ""  # the cleaned copy writes missing values as null
        key = name if re.match(r"^[A-Za-z_$][A-Za-z0-9_$]*$", name) else quoted(name)
        lines.append(f"  {key}{opt}: {ts_t}{null};")
    lines.append("}")
    return "\n".join(lines) + "\n"


def print_report(fields, n_records, path):
    name_w = max([len(n) for n in fields] + [5]) + 2
    print(f"\nschemify report — {path}")
    print(f"records: {n_records}   fields: {len(fields)}\n")
    header = f"{'field'.ljust(name_w)}{'type'.ljust(10)}{'null?'.ljust(7)}{'missing%'.ljust(10)}{'unique'.ljust(8)}sample"
    print(header)
    print("-" * len(header))
    for name, stat in fields.items():
        sample_vals = ", ".join(str(s) for s in stat.samples)
        print(
            f"{name.ljust(name_w)}{stat.inferred_type.ljust(10)}"
            f"{('yes' if stat.nullable else 'no').ljust(7)}"
            f"{f'{stat.pct_missing:.1f}'.ljust(10)}"
            f"{str(len(stat.uniques)).ljust(8)}{sample_vals}"
        )
    print()


def write_cleaned(cleaned_records, fields, out_path, fmt):
    if fmt == "json":
        with open(out_path, "w", encoding="utf-8") as f:
            json.dump(cleaned_records, f, indent=2, default=str, ensure_ascii=False)
    elif fmt == "csv":
        with open(out_path, "w", encoding="utf-8", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=list(fields.keys()))
            writer.writeheader()
            for rec in cleaned_records:
                row = {}
                for k, v in rec.items():
                    if v is None:
                        row[k] = ""
                    elif isinstance(v, (list, dict)):
                        row[k] = json.dumps(v, default=str)
                    else:
                        row[k] = v
                writer.writerow(row)
    else:
        raise ValueError(f"Unknown clean format: {fmt}")


def main():
    parser = argparse.ArgumentParser(prog="schemify", description="Turn messy CSV/JSON into clean, typed schemas.")
    sub = parser.add_subparsers(dest="command", required=True)

    p_infer = sub.add_parser("infer", help="Infer a schema from a CSV/JSON file")
    p_infer.add_argument("input", help="Path to input .csv, .tsv, or .json file")
    p_infer.add_argument("--name", default="Schema", help="Schema/class/interface name (default: Schema)")
    p_infer.add_argument(
        "--format", choices=["jsonschema", "pydantic", "dataclass", "typescript", "all"],
        default="jsonschema", help="Schema output format (default: jsonschema)",
    )
    p_infer.add_argument("--schema-out", help="Write schema to this file instead of stdout")
    p_infer.add_argument("--clean-out", help="Write cleaned records to this file")
    p_infer.add_argument("--clean-format", choices=["json", "csv"], default="json", help="Format for --clean-out")
    p_infer.add_argument("--quiet", action="store_true", help="Suppress the field report")

    args = parser.parse_args()

    try:
        records = load_records(args.input)
    except Exception as e:
        print(f"error: {e}", file=sys.stderr)
        sys.exit(1)

    if not records:
        print("error: no records found in input", file=sys.stderr)
        sys.exit(1)

    fields, cleaned_records = infer_schema(records)

    if not args.quiet:
        print_report(fields, len(records), args.input)

    generators = {
        "jsonschema": lambda: to_json_schema(fields, args.name),
        "pydantic": lambda: to_pydantic(fields, args.name),
        "dataclass": lambda: to_dataclass(fields, args.name),
        "typescript": lambda: to_typescript(fields, args.name),
    }

    if args.format == "all":
        combined = "\n\n".join(f"# ---- {k} ----\n{v()}" for k, v in generators.items())
    else:
        combined = generators[args.format]()

    if args.schema_out:
        with open(args.schema_out, "w", encoding="utf-8") as f:
            f.write(combined)
        print(f"schema written to {args.schema_out}")
    else:
        print(combined)

    if args.clean_out:
        write_cleaned(cleaned_records, fields, args.clean_out, args.clean_format)
        print(f"cleaned data written to {args.clean_out}")


if __name__ == "__main__":
    main()
