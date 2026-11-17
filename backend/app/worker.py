import logging
import signal
import time

from app.core.config import settings
from app.core.logging import configure_logging
from app.db.session import get_session_factory
from app.services.backtest import claim_next_backtest_job, process_backtest_job
from app.services.collector import claim_next_collector_job, process_collector_job

configure_logging()
logger = logging.getLogger(__name__)
running = True


def stop(*_: object) -> None:
    global running
    running = False


def main() -> None:
    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    factory = get_session_factory()
    logger.info("worker started")
    while running:
        handled = False
        with factory() as session:
            collector_id = claim_next_collector_job(session)
            if collector_id is not None:
                # Worker 先 claim（置 RUNNING）再执行，须显式放行 RUNNING 状态；
                # run-now 路由不传该参数，RUNNING 的任务不会被抢跑。
                process_collector_job(session, collector_id, allow_running=True)
                handled = True
        if not handled:
            with factory() as session:
                backtest_id = claim_next_backtest_job(session)
                if backtest_id is not None:
                    process_backtest_job(session, backtest_id)
                    handled = True
        if not handled:
            time.sleep(settings.worker_poll_seconds)
    logger.info("worker stopped")


if __name__ == "__main__":
    main()
