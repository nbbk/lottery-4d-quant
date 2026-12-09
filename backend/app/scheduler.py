import logging
from datetime import datetime
from zoneinfo import ZoneInfo

from apscheduler.schedulers.blocking import BlockingScheduler
from sqlalchemy import func, select

from app.core.enums import CollectorMode, Game, RunStatus
from app.core.logging import configure_logging
from app.db.session import get_session_factory
from app.models import CollectorRun
from app.services.collector import create_collector_job
from app.services.preferences import effective_settings

configure_logging()
logger = logging.getLogger(__name__)


def queue_recent_history_sync() -> None:
    factory = get_session_factory()
    with factory() as session:
        config = effective_settings(session)
    now = datetime.now(ZoneInfo("Asia/Shanghai"))
    if not config.scheduler_enabled or (now.hour, now.minute) != (
        config.scheduler_hour, config.scheduler_minute
    ):
        return
    for game in Game:
        with factory() as session:
            active = int(
                session.scalar(
                    select(func.count(CollectorRun.id)).where(
                        CollectorRun.game == game.value,
                        CollectorRun.status.in_(
                            [RunStatus.QUEUED.value, RunStatus.RUNNING.value]
                        ),
                    )
                )
                or 0
            )
            if active:
                logger.info("skip scheduled sync game=%s: active job exists", game.value)
                continue
            run = create_collector_job(
                session,
                game=game,
                mode=CollectorMode.RECENT,
                max_pages=config.scheduler_recent_pages,
            )
            logger.info("queued scheduled sync game=%s job=%s", game.value, run.id)


def main() -> None:
    scheduler = BlockingScheduler(timezone=ZoneInfo("Asia/Shanghai"))
    scheduler.add_job(
        queue_recent_history_sync,
        trigger="cron",
        minute="*",
        second=0,
        id="sync-official-recent-history",
        replace_existing=True,
        max_instances=1,
        coalesce=True,
    )
    logger.info("scheduler reads the current Asia/Shanghai schedule every minute")
    scheduler.start()


if __name__ == "__main__":
    main()
