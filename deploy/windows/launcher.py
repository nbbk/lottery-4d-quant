"""Run the research app from its unpacked Windows release."""

import argparse
import hashlib
import msvcrt
import os
import random
import secrets
import socket
import sqlite3
import threading
import time
import webbrowser
from datetime import date, datetime, timedelta
from pathlib import Path


def run() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--data-dir", type=Path)
    parser.add_argument("--no-browser", action="store_true")
    parser.add_argument("--port", type=int, default=0)
    parser.add_argument("--backup", action="store_true")
    parser.add_argument("--demo", action="store_true")
    args = parser.parse_args()
    bundle = Path(__file__).resolve().parent
    data = (args.data_dir or bundle / "data").resolve()
    if args.demo:
        data = data / "demo"
    data.mkdir(parents=True, exist_ok=True)
    database = data / "research.sqlite3"

    with (data / "instance.lock").open("a+b") as lock:
        lock.seek(0)
        try:
            msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError as exc:
            raise SystemExit(f"The app is already using {data}.") from exc
        if args.backup:
            if not database.is_file():
                raise SystemExit(f"No database to back up in {data}.")
            print(backup_database(database))
            return
        serve(bundle, data, database, args.port, args.no_browser, args.demo)


def backup_database(database: Path) -> Path:
    backups = database.parent / "backups"
    backups.mkdir(exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    backup = backups / f"research-{stamp}.sqlite3"
    with sqlite3.connect(database) as source, sqlite3.connect(backup) as target:
        source.backup(target)
    return backup


def seed_demo(session) -> None:
    from sqlalchemy import select

    from app.models import Draw

    if session.scalar(select(Draw.id).limit(1)) is not None:
        return
    rng = random.Random(4321)
    for count in range(650):
        draw_date = date(2023, 1, 1) + timedelta(days=count)
        for game, size in (("p5", 5), ("qxc", 7)):
            digits = [rng.randrange(10) for _ in range(size)]
            result = " ".join(map(str, digits))
            issue = f"{draw_date:%Y%m%d}"
            session.add(
                Draw(
                    game=game, issue=issue, draw_date=draw_date, full_result=result,
                    p1=digits[0], p2=digits[1], p3=digits[2], p4=digits[3],
                    rule_version="synthetic-demo", source_url="urn:lottery4d:synthetic-demo",
                    source_hash=hashlib.sha256(f"{game}|{issue}|{result}".encode()).hexdigest(),
                    source_payload={"synthetic": True}, verified=False,
                )
            )


def serve(bundle: Path, data: Path, database: Path, port: int, no_browser: bool, demo: bool) -> None:
    from sqlalchemy import URL

    with socket.socket() as listener:
        listener.bind(("127.0.0.1", port))
        origin = f"http://127.0.0.1:{listener.getsockname()[1]}"
        session_key = secrets.token_urlsafe(32)
        bootstrap_key = secrets.token_urlsafe(32)
        os.chdir(data)
        os.environ.update(
            DATABASE_URL=URL.create("sqlite", database=database.as_posix()).render_as_string(),
            APP_ENV="portable",
            APP_VERSION=(bundle / "VERSION").read_text(encoding="utf-8").strip(),
            PORTABLE_MODE="true",
            DEMO_MODE=str(demo).lower(),
            ADMIN_API_KEY=session_key,
            ALLOWED_ORIGINS=origin,
        )

        from alembic import command
        from alembic.config import Config
        from alembic.runtime.migration import MigrationContext
        from alembic.script import ScriptDirectory
        from fastapi import HTTPException
        from fastapi.responses import FileResponse, RedirectResponse
        from fastapi.staticfiles import StaticFiles
        from sqlalchemy import update
        from starlette.middleware.trustedhost import TrustedHostMiddleware
        from uvicorn import Config as ServerConfig
        from uvicorn import Server

        from app.db.session import engine, get_session_factory
        from app.main import app
        from app.models import BacktestJob, CollectorRun
        from app.worker import main as run_worker

        migrations = Config(str(bundle / "alembic.ini"))
        migrations.set_main_option("script_location", str(bundle / "alembic"))
        if database.exists():
            with engine.connect() as connection:
                installed = MigrationContext.configure(connection).get_current_heads()
            available = ScriptDirectory.from_config(migrations).get_heads()
            if set(installed) != set(available):
                print(f"Backup before migration: {backup_database(database)}")
        command.upgrade(migrations, "head")
        with get_session_factory().begin() as session:
            if demo:
                seed_demo(session)
            for table in (CollectorRun, BacktestJob):
                session.execute(
                    update(table)
                    .where(table.status == "running")
                    .values(status="failed", error_message="上次运行中断，请重试。")
                )

        app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1"])
        web = bundle / "web"

        @app.get("/_open", include_in_schema=False)
        def open_session(key: str) -> RedirectResponse:
            if not secrets.compare_digest(key.encode(), bootstrap_key.encode()):
                raise HTTPException(status_code=403)
            response = RedirectResponse("/")
            response.headers["Cache-Control"] = "no-store"
            response.headers["Referrer-Policy"] = "no-referrer"
            response.set_cookie("lottery4d_local", session_key, httponly=True, samesite="strict")
            return response

        def index() -> FileResponse:
            return FileResponse(web / "index.html")

        app.router.routes[:] = [
            route for route in app.router.routes if getattr(route, "path", None) != "/"
        ]
        for route in ("/", "/data", "/backtests", "/replay", "/methodology", "/settings", "/login", "/probabilities", "/exclude"):
            app.add_api_route(route, index, include_in_schema=False)
        app.mount("/assets", StaticFiles(directory=web / "assets"), name="frontend")
        server = Server(
            ServerConfig(app, access_log=False, proxy_headers=False, loop="asyncio", http="h11", ws="none")
        )
        threading.Thread(target=lambda: run_worker(handle_signals=False), daemon=True).start()

        def open_browser() -> None:
            while not server.started and not server.should_exit:
                time.sleep(0.1)
            if server.started:
                webbrowser.open(f"{origin}/_open?key={bootstrap_key}")

        print(f"Data: {data}\nOpen in a browser: {origin}\nKeep this window open while using the app.")
        if not no_browser:
            threading.Thread(target=open_browser, daemon=True).start()
        server.run(sockets=[listener])


if __name__ == "__main__":
    run()
