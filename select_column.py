#!/usr/bin/env python3
"""Pick the users.csv column for the next performance-test run.

Replaces the JSR223 (Groovy) elements that used to live in the .jmx:
  * TEST-01 uses column A, TEST-02 column B, TEST-03 column C, TEST-04 column D,
    TEST-05 column A again, ... (rotation state lives in column-state.json)
  * --column forces one column for this run; the rotation continues from it
  * reads users.csv: UTF-8 with or without BOM, ',' or ';' delimiter, quoted fields
  * writes selected_users.csv with every non-blank value of the chosen column, for a
    standard JMeter "CSV Data Set Config" (all threads, recycle on EOF)

Nothing is written unless the column loaded successfully. Use --dry-run to preview.
"""
import argparse
import csv
import io
import json
import os
import sys
import tempfile
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

HISTORY_LIMIT = 50


def fail(message):
    print(f"::error::{message}", file=sys.stderr)
    sys.exit(1)


def warn(message):
    print(f"::warning::{message}", file=sys.stderr)


def write_atomic(path, text):
    """Write the whole file or nothing (no half-written state on a crash)."""
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.")
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as fh:
            fh.write(text)
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def read_csv(csv_path):
    """Return (header_cells, data_rows). Blank lines are skipped."""
    text = csv_path.read_text(encoding="utf-8-sig")  # utf-8-sig drops a BOM if present
    first_line = next((ln for ln in text.splitlines() if ln.strip()), "")
    delimiter = ";" if ";" in first_line else ","
    reader = csv.reader(io.StringIO(text), delimiter=delimiter, skipinitialspace=True)
    rows = [row for row in reader if any(cell.strip() for cell in row)]
    if len(rows) < 2:
        fail(f"{csv_path} needs a header row and at least one data row")
    return [cell.strip() for cell in rows[0]], rows[1:]


def load_state(path):
    state = {"last_test_no": 0, "last_column_index": -1, "last_column": None, "history": []}
    if path.is_file():
        try:
            state.update(json.loads(path.read_text(encoding="utf-8")))
        except json.JSONDecodeError:
            fail(f"{path} is not valid JSON")
    if not isinstance(state.get("history"), list):
        state["history"] = []
    return state


def next_index(names, state, no_wrap):
    """Column after the one used last time. Goes by name first, so adding or
    reordering headers in users.csv does not skip or repeat a column."""
    last_name = state.get("last_column")
    if last_name in names:
        last = names.index(last_name)
    else:
        last = int(state.get("last_column_index", -1))
        if last_name:
            warn(f"Last column '{last_name}' is no longer in users.csv; continuing from index {last}")
    idx = last + 1
    if idx >= len(names):
        if no_wrap:
            fail(f"All columns {names} have been used. Reset column-state.json or drop --no-wrap")
        idx = 0
    return idx


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--dir", default="", help="folder holding the CSV (default: this script's folder)")
    p.add_argument("--csv", default="", help="test data file name (default: users.csv or Users.csv)")
    p.add_argument("--column", default="", help="use this column header (empty = next in rotation)")
    p.add_argument("--aliases", default="USERNAME,username,selectedValue",
                   help="JMeter variable names, written as the header of the output CSV")
    p.add_argument("--output", default="selected_users.csv", help="output file name")
    p.add_argument("--test-prefix", default="TEST-", help="prefix of the test id (TEST-01, TEST-02, ...)")
    p.add_argument("--min-rows", type=int, default=1,
                   help="fail if the column has fewer usable values (pass the thread count)")
    p.add_argument("--no-wrap", action="store_true", help="fail after the last column instead of wrapping")
    p.add_argument("--build", default="", help="build number, recorded in history")
    p.add_argument("--run-id", default="", help="CI run id, recorded in history")
    p.add_argument("--dry-run", action="store_true", help="print the selection and write nothing")
    args = p.parse_args()

    base = Path(args.dir).resolve() if args.dir else Path(__file__).resolve().parent
    state_path, out_path = base / "column-state.json", base / args.output
    if args.csv:
        csv_path = base / args.csv
    else:  # users.csv or Users.csv (runners are case-sensitive)
        csv_path = next((f for f in sorted(base.iterdir()) if f.name.lower() == "users.csv"), base / "users.csv")
    if not csv_path.is_file():
        fail(f"Missing {csv_path}")

    header, data_rows = read_csv(csv_path)
    columns = [(pos, name) for pos, name in enumerate(header) if name]  # (position in CSV, header)
    if not columns:
        fail(f"No header names found in {csv_path}")
    names = [name for _, name in columns]
    state = load_state(state_path)

    # --- choose the column ---------------------------------------------------
    forced = args.column.strip()
    if forced:
        idx = next((k for k, n in enumerate(names) if n == forced), None)
        if idx is None:
            idx = next((k for k, n in enumerate(names) if n.lower() == forced.lower()), None)
        if idx is None:
            fail(f"Column '{forced}' not found. Available headers: {names}")
    else:
        idx = next_index(names, state, args.no_wrap)
    csv_pos, column = columns[idx]
    test_no = int(state.get("last_test_no", 0)) + 1
    test_id = f"{args.test_prefix}{test_no:02d}"

    # --- load every value of that column ------------------------------------
    values, short_rows, blank_cells = [], 0, 0
    for cells in data_rows:
        if csv_pos >= len(cells):
            short_rows += 1
        elif cells[csv_pos].strip():
            values.append(cells[csv_pos].strip())
        else:
            blank_cells += 1
    need = max(args.min_rows, 1)
    if len(values) < need:
        fail(f"Column '{column}' has {len(values)} usable values, need at least {need} "
             f"(blank {blank_cells}, short rows {short_rows})")
    dupes = [v for v, n in Counter(values).items() if n > 1]
    if dupes:
        warn(f"Column '{column}' repeats {len(dupes)} username(s), e.g. {dupes[:3]}; "
             f"two threads may log in as the same user")

    print(f"{test_id}: column {column} (index {idx}{', forced' if forced else ''}) | headers {names} | "
          f"rows {len(values)} (blank skipped {blank_cells}, short rows {short_rows})")
    if args.dry_run:
        return

    # --- write the data file first, then the state ---------------------------
    aliases = [a.strip() for a in args.aliases.split(",") if a.strip()] or ["USERNAME"]
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\n")
    writer.writerow(aliases)
    writer.writerows([value] * len(aliases) for value in values)
    write_atomic(out_path, buf.getvalue())

    state["last_test_no"] = test_no
    state["last_column_index"] = idx
    state["last_column"] = column
    state["history"] = (state["history"] + [{
        "test": test_id,
        "column": column,
        "rows": len(values),
        "forced": bool(forced),
        "build": args.build,
        "run_id": args.run_id,
        "at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }])[-HISTORY_LIMIT:]
    write_atomic(state_path, json.dumps(state, indent=2) + "\n")

    gh_out = os.environ.get("GITHUB_OUTPUT")
    if gh_out:
        with open(gh_out, "a", encoding="utf-8") as fh:
            fh.write(f"test_id={test_id}\ncolumn={column}\nindex={idx}\nrows={len(values)}\n")


if __name__ == "__main__":
    main()

