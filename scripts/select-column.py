
#!/usr/bin/env python3

import argparse
import csv
import json
import os
import sys
from pathlib import Path
from datetime import datetime, timezone


def detect_delimiter(file_path):
    with open(file_path, "r", encoding="utf-8-sig", newline="") as f:
        sample = f.read(8192)

    try:
        return csv.Sniffer().sniff(
            sample, delimiters=",;"
        ).delimiter
    except csv.Error:
        return ","


def read_csv(file_path):
    delimiter = detect_delimiter(file_path)

    with open(file_path, "r", encoding="utf-8-sig",
              newline="") as f:
        reader = csv.DictReader(f, delimiter=delimiter)

        headers = [
            (h or "").strip() for h in reader.fieldnames or []
        ]

        if not headers or any(not h for h in headers):
            raise ValueError("CSV contains missing or blank headers.")

        if len(headers) != len(set(headers)):
            raise ValueError("CSV contains duplicate headers.")

        rows = list(reader)

    if not rows:
        raise ValueError("CSV contains no data rows.")

    return headers, rows


def load_state(state_file):
    if not state_file.exists():
        return {"last_completed_column": None}

    with open(state_file, "r", encoding="utf-8") as f:
        state = json.load(f)

    return state


def select_next_column(headers, state):
    last = state.get("last_completed_column")

    if last is None:
        return headers[0]

    if last not in headers:
        raise ValueError(
            f"Previously completed column '{last}' "
            f"is not present in CSV: {headers}"
        )

    index = headers.index(last)
    return headers[(index + 1) % len(headers)]


def main():
    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--csv", default="data/master.csv"
    )
    parser.add_argument(
        "--state", default="data/column-state.json"
    )
    parser.add_argument(
        "--output", default="data/selected-users.csv"
    )

    args = parser.parse_args()

    csv_file = Path(args.csv)
    state_file = Path(args.state)
    output_file = Path(args.output)

    if not csv_file.exists():
        raise FileNotFoundError(csv_file)

    headers, rows = read_csv(csv_file)
    state = load_state(state_file)

    selected = select_next_column(headers, state)

    values = [
        (row.get(selected) or "").strip()
        for row in rows
    ]

    values = [v for v in values if v]

    if not values:
        raise ValueError(
            f"Selected column '{selected}' has no values."
        )

    output_file.parent.mkdir(parents=True, exist_ok=True)

    with open(output_file, "w", encoding="utf-8",
              newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["username"])

        for value in values:
            writer.writerow([value])

    print(f"Available columns: {headers}")
    print(f"Selected column: {selected}")
    print(f"Username records: {len(values)}")
    print(f"Generated file: {output_file}")

    github_output = os.getenv("GITHUB_OUTPUT")

    if github_output:
        with open(github_output, "a", encoding="utf-8") as f:
            f.write(f"selected_column={selected}\n")
            f.write(f"record_count={len(values)}\n")

    github_summary = os.getenv("GITHUB_STEP_SUMMARY")

    if github_summary:
        with open(github_summary, "a", encoding="utf-8") as f:
            f.write("### CSV Column Selection\n")
            f.write(f"- Column: **{selected}**\n")
            f.write(f"- Records: **{len(values)}**\n")

    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        sys.exit(1)

