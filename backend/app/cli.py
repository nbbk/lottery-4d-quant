from __future__ import annotations

import argparse
import json
import sys
from typing import Any

from app.core.enums import DEFAULT_K_VALUES, CollectorMode, Game
from app.db.session import get_session_factory
from app.services.backtest import create_backtest_job, process_backtest_job
from app.services.collector import create_collector_job, process_collector_job
from app.services.replay import run_historical_replay


def parse_json_object(raw: str) -> dict[str, Any]:
    value = json.loads(raw)
    if not isinstance(value, dict):
        raise argparse.ArgumentTypeError("parameters must be a JSON object")
    return value


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="lottery-quant",
        description="Official historical data research and rolling backtest CLI",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    collect = subparsers.add_parser("collect", help="sync official historical draws")
    collect.add_argument("--game", choices=["p5", "qxc", "all"], default="all")
    collect.add_argument("--mode", choices=["full", "recent"], default="recent")
    collect.add_argument("--pages", type=int, default=3)

    replay = subparsers.add_parser("replay", help="replay an already-drawn issue")
    replay.add_argument("--game", choices=["p5", "qxc"], required=True)
    replay.add_argument("--issue", required=True)
    replay.add_argument("--model", default="bayesian_position")
    replay.add_argument("--parameters", type=parse_json_object, default={})
    replay.add_argument("--min-train-size", type=int, default=500)

    backtest = subparsers.add_parser("backtest", help="run a walk-forward backtest")
    backtest.add_argument("--game", choices=["p5", "qxc"], required=True)
    backtest.add_argument("--model", default="bayesian_position")
    backtest.add_argument("--parameters", type=parse_json_object, default={})
    backtest.add_argument("--min-train-size", type=int, default=500)
    backtest.add_argument("--max-targets", type=int, default=500)
    return parser


def cmd_collect(args: argparse.Namespace) -> int:
    games = list(Game) if args.game == "all" else [Game(args.game)]
    factory = get_session_factory()
    exit_code = 0
    for game in games:
        with factory() as session:
            run = create_collector_job(
                session,
                game=game,
                mode=CollectorMode(args.mode),
                max_pages=args.pages,
            )
            run = process_collector_job(session, run.id)
            print(
                json.dumps(
                    {
                        "id": str(run.id),
                        "game": run.game,
                        "status": run.status,
                        "pages": run.pages_fetched,
                        "received": run.rows_received,
                        "inserted": run.rows_inserted,
                        "updated": run.rows_updated,
                        "error": run.error_message,
                    },
                    ensure_ascii=False,
                )
            )
            if run.status != "succeeded":
                exit_code = 1
    return exit_code


def cmd_replay(args: argparse.Namespace) -> int:
    factory = get_session_factory()
    with factory() as session:
        result = run_historical_replay(
            session,
            game=Game(args.game),
            target_issue=args.issue,
            model_name=args.model,
            parameters=args.parameters,
            min_train_size=args.min_train_size,
            k_values=DEFAULT_K_VALUES,
        )
    print(json.dumps(result, ensure_ascii=False, default=str, indent=2))
    return 0


def cmd_backtest(args: argparse.Namespace) -> int:
    factory = get_session_factory()
    with factory() as session:
        job = create_backtest_job(
            session,
            game=Game(args.game),
            model_name=args.model,
            parameters=args.parameters,
            min_train_size=args.min_train_size,
            max_targets=args.max_targets,
            k_values=DEFAULT_K_VALUES,
        )
        job = process_backtest_job(session, job.id)
        print(
            json.dumps(
                job.summary or {"error": job.error_message},
                ensure_ascii=False,
                indent=2,
            )
        )
        return 0 if job.status == "succeeded" else 1


def main() -> None:
    args = build_parser().parse_args()
    handlers = {"collect": cmd_collect, "replay": cmd_replay, "backtest": cmd_backtest}
    try:
        raise SystemExit(handlers[args.command](args))
    except KeyboardInterrupt:
        raise SystemExit(130) from None
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        raise SystemExit(1) from exc


if __name__ == "__main__":
    main()
