

#!/usr/bin/env python3

import argparse
import json
import sys
from pathlib import Path
from datetime import datetime, timezone


def main():
    parser = argparse.ArgumentParser()

    parser.add_argument("--column", required=True)
    parser.add_argument(
        "--state", default="data/column-state.json"
    )

    args = parser.parse_args()

    state_file = Path(args.state)

    if not state_file.exists():
        raise FileNotFoundError(state_file)

    with open(state_file, "r", encoding="utf-8") as f:
        state = json.load(f)

    state["last_completed_column"] = args.column
    state["last_completed_at"] = (
        datetime.now(timezone.utc).isoformat()
    )
    state["last_run_id"] = (
        __import__("os").getenv("GITHUB_RUN_ID", "local")
    )

    state_file.parent.mkdir(parents=True, exist_ok=True)

    temporary_file = state_file.with_suffix(".tmp")

    with open(temporary_file, "w", encoding="utf-8") as f:
        json.dump(state, f, indent=2)
        f.write("\n")

    temporary_file.replace(state_file)

    print("------------------------------------")
    print("COLUMN EXECUTION COMPLETED")
    print("------------------------------------")
    print(f"Completed column: {args.column}")
    print(f"Completed at: {state['last_completed_at']}")
    print(f"Run ID: {state['last_run_id']}")
    print("------------------------------------")

    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        sys.exit(1)
