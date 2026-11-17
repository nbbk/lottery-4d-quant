from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path
from typing import Any

from app.core.enums import DEFAULT_K_VALUES, CollectorMode, Game
from app.db.session import get_session_factory
from app.models import Draw
from app.services.backtest import create_backtest_job, process_backtest_job
from app.services.collector import (
    _shared_http_client,
    build_source_chain,
    create_collector_job,
    process_collector_job,
    verify_unverified_history,
)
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

    verify = subparsers.add_parser(
        "verify",
        help="re-check unverified draws of the last N days against a second source",
    )
    verify.add_argument("--game", choices=["p5", "qxc", "all"], default="all")

    export = subparsers.add_parser(
        "export-draws",
        help="export all stored draws to CSV (monthly backup alongside db dumps)",
    )
    export.add_argument("--out", required=True, help="output CSV path")
    export.add_argument("--game", choices=["p5", "qxc", "all"], default="all")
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


def cmd_verify(args: argparse.Namespace) -> int:
    """历史补核对（手动跑一次；采集成功后也会顺带跑，见 collector.py）。"""

    games = list(Game) if args.game == "all" else [Game(args.game)]
    factory = get_session_factory()
    total = {"checked": 0, "verified": 0, "mismatched": []}
    for game in games:
        with factory() as session:
            chain = build_source_chain(session)
            with _shared_http_client() as http:
                summary = verify_unverified_history(session, game, chain, http)
            for adapter in chain:
                adapter.close()
        total["checked"] += summary["checked"]
        total["verified"] += summary["verified"]
        total["mismatched"].extend(summary["mismatched"])
        print(
            json.dumps({"game": game.value, **summary}, ensure_ascii=False),
            file=sys.stderr,
        )
    print(json.dumps(total, ensure_ascii=False, indent=2))
    return 0


def cmd_export_draws(args: argparse.Namespace) -> int:
    """把库里 draws 全量导出 CSV（期号、日期、号码、是否已核验、来源）。

    每月跑一次，和数据库备份放一起——即使所有第三方源同一天全挂，
    历史数据也不会丢。这是最硬的“长期维护”。
    """
    from sqlalchemy import select

    factory = get_session_factory()
    out_path = Path(args.out)
    with factory() as session:
        query = select(Draw).order_by(Draw.game, Draw.draw_date, Draw.issue)
        if args.game != "all":
            query = query.where(Draw.game == args.game)
        rows = list(session.scalars(query))
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with out_path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(
            ["game", "issue", "draw_date", "full_result", "verified", "source_url"]
        )
        for row in rows:
            writer.writerow(
                [
                    row.game,
                    row.issue,
                    row.draw_date.isoformat(),
                    row.full_result,
                    int(row.verified),
                    row.source_url,
                ]
            )
    print(json.dumps({"out": str(out_path), "rows": len(rows)}, ensure_ascii=False))
    return 0


def main() -> None:
    args = build_parser().parse_args()
    handlers = {
        "collect": cmd_collect,
        "replay": cmd_replay,
        "backtest": cmd_backtest,
        "verify": cmd_verify,
        "export-draws": cmd_export_draws,
    }
    try:
        raise SystemExit(handlers[args.command](args))
    except KeyboardInterrupt:
        raise SystemExit(130) from None
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        raise SystemExit(1) from exc


if __name__ == "__main__":
    main()
