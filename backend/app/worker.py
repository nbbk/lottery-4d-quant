import logging
import signal
import time

from app.core.config import settings
from app.core.logging import configure_logging
from app.db.session import get_session_factory
from app.services.backtest import claim_next_backtest_job, process_backtest_job
from app.services.collector import claim_next_collector_job, process_collector_job
from app.services.stale_jobs import reclaim_stale_running_jobs

configure_logging()
logger = logging.getLogger(__name__)
running = True


def stop(*_: object) -> None:
    global running
    running = False


def main(*, handle_signals: bool = True) -> None:
    """单线程串行 Worker：每轮先回收僵尸任务，再按类型顺序认领执行。

    串行问题（评估结论，见 docs/OPERATIONS.md“Worker 与僵尸任务”一节）：
    一个采集任务因官方接口拖延（重试可达数分钟、全量同步可达十几分钟）
    会饿死后面排队的回测任务——单线程内无法避免，靠“多起 Worker 分工”
    解决：WORKER_JOB_TYPES 环境变量控制本进程认领哪些类型，例如起两个
    Worker 容器分别配 WORKER_JOB_TYPES=collector / backtest，两个进程
    各自串行、互不阻塞；认领与回收都用 FOR UPDATE SKIP LOCKED，不会
    重复抢同一个任务、不会重复回收同一行。刻意不改成进程内多线程：
    会引入线程间 session/信号处理与优雅停机的复杂度，收益与“多起
    一个容器”（compose 已支持 --scale worker=2）相同，风险更高。
    """
    if handle_signals:
        signal.signal(signal.SIGTERM, stop)
        signal.signal(signal.SIGINT, stop)
    factory = get_session_factory()
    job_types = settings.worker_job_types_list
    logger.info("worker started (job_types=%s)", ",".join(job_types) or "none")
    while running:
        handled = False
        with factory() as session:
            # 每轮 claim 之前顺带回收一次僵尸任务：RUNNING 超时即视为
            # Worker 已死，翻为 FAILED，界面重跑按钮即可接住。
            reclaimed = reclaim_stale_running_jobs(session)
            if reclaimed["collector"] or reclaimed["backtest"]:
                logger.info("reclaimed stale jobs: %s", reclaimed)
            if "collector" in job_types:
                collector_id = claim_next_collector_job(session)
                if collector_id is not None:
                    # Worker 先 claim（置 RUNNING）再执行，须显式放行 RUNNING 状态；
                    # run-now 路由不传该参数，RUNNING 的任务不会被抢跑。
                    process_collector_job(session, collector_id, allow_running=True)
                    handled = True
        if not handled and "backtest" in job_types:
            with factory() as session:
                backtest_id = claim_next_backtest_job(session)
                if backtest_id is not None:
                    # 与采集侧一致：Worker 先 claim 再执行，显式放行 RUNNING。
                    process_backtest_job(session, backtest_id, allow_running=True)
                    handled = True
        if not handled:
            time.sleep(settings.worker_poll_seconds)
    logger.info("worker stopped")


if __name__ == "__main__":
    main()
