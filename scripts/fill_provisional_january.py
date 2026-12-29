# How to run: uv run python -m scripts.fill_provisional_january

import argparse
import json
from datetime import date
from pathlib import Path

from src.calendar.provisional_fill import (
    CONFIRMATION_TOKEN,
    DEFAULT_FILL_PLAN_PATH,
    fill_all_januaries,
    target_year,
)
from src.calendar.refresh_service import DEFAULT_REGISTRY_PATH


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Copy last January's prayer times to the coming January."
    )
    parser.add_argument(
        "--execute", action="store_true", help="Insert the missing events."
    )
    parser.add_argument(
        "--confirm-token",
        default="",
        help=f"Required with --execute; use {CONFIRMATION_TOKEN}.",
    )
    parser.add_argument("--registry", type=Path, default=DEFAULT_REGISTRY_PATH)
    parser.add_argument("--plan", type=Path, default=DEFAULT_FILL_PLAN_PATH)
    args = parser.parse_args()

    plans = fill_all_januaries(
        registry_path=args.registry,
        plan_path=args.plan,
        year=target_year(date.today()),
        execute=args.execute,
        confirmation_token=args.confirm_token,
    )
    for plan in plans:
        summary = {key: value for key, value in plan.items() if key != "insert_uids"}
        print(json.dumps(summary, indent=2))
    print("Live fill completed." if args.execute else "Dry run only; nothing changed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
