import logging
from zoneinfo import ZoneInfo

from apscheduler.schedulers.blocking import BlockingScheduler
from sqlalchemy import func, select

from app.core.config import settings
from app.core.enums import CollectorMode, Game, RunStatus
from app.core.logging import configure_logging
from app.db.session import get_session_factory
from app.models import CollectorRun
from app.services.collector import create_collector_job

configure_logging()
logger = logging.getLogger(__name__)


def queue_recent_history_sync() -> None:
    factory = get_session_factory()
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
                max_pages=settings.scheduler_recent_pages,
            )
            logger.info("queued scheduled sync game=%s job=%s", game.value, run.id)


def main() -> None:
    scheduler = BlockingScheduler(timezone=ZoneInfo("Asia/Shanghai"))
    scheduler.add_job(
        queue_recent_history_sync,
        trigger="cron",
        hour=settings.scheduler_hour,
        minute=settings.scheduler_minute,
        id="sync-official-recent-history",
        replace_existing=True,
        max_instances=1,
        coalesce=True,
    )
    logger.info(
        "scheduler started at %02d:%02d Asia/Shanghai",
        settings.scheduler_hour,
        settings.scheduler_minute,
    )
    scheduler.start()


if __name__ == "__main__":
    main()
