"""CLI entrypoint to seed Luna Line PostgreSQL database (non-destructive by default)."""

import argparse

from lunaline.db.seed import run_seed


def main() -> None:
    parser = argparse.ArgumentParser(description="Seed Luna Line PostgreSQL database.")
    parser.add_argument(
        "--reset",
        action="store_true",
        help="Truncate existing tables and re-seed from scratch (destructive).",
    )
    args = parser.parse_args()
    summary = run_seed(reset=args.reset)
    print(
        f"Seed verified -> customers={summary.customers}, "
        f"technicians={summary.technicians}, "
        f"bookings={summary.bookings}, "
        f"waiting_list_customers={summary.waiting_list_customers}"
    )


if __name__ == "__main__":
    main()
