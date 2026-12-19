"""Command line: prepare the data, run the studies, and score once."""

import argparse
import json
from datetime import date, timedelta
from pathlib import Path

from nz_battery import (
    audit,
    backtest,
    emi,
    forecasts,
    nodes,
    prices,
    ranking,
    scoring,
    sensitivity,
    shared,
    spread,
    study,
    timing,
)

# Forecast files start on 2018-10-20, so delivery days start on the day after.
FIRST_DAY = date(2018, 10, 21)
LAST_DAY = date(2026, 11, 30)


def main() -> None:
    parser = argparse.ArgumentParser(prog="nz-battery")
    parser.add_argument(
        "command",
        choices=[
            "download",
            "build",
            "audit",
            "baselines",
            "models",
            "score",
            "rank",
            "spread",
            "sensitivity",
            "nodes",
            "timing",
            "shared",
        ],
    )
    parser.add_argument(
        "--workers",
        type=int,
        default=3,
        help="rank, spread, sensitivity: processes side by side",
    )
    parser.add_argument(
        "--held-out",
        action="store_true",
        help="score: the one real run on the held-out days (otherwise a rehearsal)",
    )
    parser.add_argument("--data-dir", type=Path, default=Path("data"))
    parser.add_argument("--node", default="OTA2201")
    parser.add_argument("--first", type=date.fromisoformat, default=FIRST_DAY)
    parser.add_argument("--last", type=date.fromisoformat, default=LAST_DAY)
    args = parser.parse_args()

    records_path = args.data_dir / "processed" / "day_ahead_records.json"
    if args.command == "download":
        emi.download(args.data_dir, args.first - timedelta(days=1), args.last)
    elif args.command == "build":
        print(f"{prices.build_prices(args.data_dir)} price months built")
        records = forecasts.build_day_ahead(args.data_dir, args.first, args.last)
        records_path.write_text(
            json.dumps([record.__dict__ for record in records]), encoding="ascii"
        )
    elif args.command == "baselines":
        backtest.development_baselines(
            args.data_dir, args.node, Path("results") / "baselines_development.json"
        )
    elif args.command == "rank":
        print(f"written to {ranking.run_ranking(args.data_dir, args.workers)}")
    elif args.command == "spread":
        print(f"written to {spread.run_spread(args.data_dir, args.workers)}")
    elif args.command == "sensitivity":
        out = sensitivity.run_sensitivity(args.data_dir, args.node, args.workers)
        print(f"written to {out}")
    elif args.command == "nodes":
        print(f"written to {nodes.run_nodes(args.data_dir, args.first, args.last)}")
    elif args.command == "timing":
        print(f"written to {timing.run_timing(args.data_dir, args.node)}")
    elif args.command == "shared":
        print(f"written to {shared.run_shared(args.data_dir, args.workers)}")
    elif args.command == "score":
        run_it = scoring.run_holdout if args.held_out else scoring.rehearse
        print(f"written to {run_it(args.data_dir, args.node)}")
    elif args.command == "models":
        study.development_models(
            args.data_dir, args.node, Path("results") / "models_development.json"
        )
    else:
        saved = json.loads(records_path.read_text(encoding="ascii"))
        records = [forecasts.DayRecord(**item) for item in saved]
        result = audit.run_audit(
            args.data_dir,
            records,
            args.first,
            args.last,
            Path("results") / "data_audit.json",
        )
        print(json.dumps(result, indent=1)[:4000])


if __name__ == "__main__":
    main()
