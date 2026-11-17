from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_name: str = "四位数开奖量化研究平台"
    app_version: str = "0.1.0"
    app_env: str = "development"
    log_level: str = "INFO"
    api_v1_prefix: str = "/api/v1"
    database_url: str = (
        "postgresql+psycopg://lottery:change-this-password@localhost:5432/lottery_quant"
    )
    allowed_origins: str = "http://localhost:5173,http://localhost:8080"
    admin_api_key: str = ""

    sporttery_history_url: str = (
        "https://webapi.sporttery.cn/gateway/lottery/getHistoryPageListV1.qry"
    )
    collector_page_size: int = Field(default=100, ge=10, le=100)
    collector_page_delay_seconds: float = Field(default=0.6, ge=0.0, le=10.0)
    collector_timeout_seconds: float = Field(default=25.0, ge=5.0, le=120.0)
    collector_max_retries: int = Field(default=4, ge=1, le=10)
    collector_hard_max_pages: int = Field(default=1000, ge=1, le=5000)

    scheduler_hour: int = Field(default=10, ge=0, le=23)
    scheduler_minute: int = Field(default=0, ge=0, le=59)
    scheduler_recent_pages: int = Field(default=3, ge=1, le=20)
    worker_poll_seconds: float = Field(default=2.0, ge=0.2, le=60.0)
    # Worker 只认领这里列出的任务类型（逗号分隔）。单 Worker 默认两种都跑；
    # 想让采集大任务不再饿死回测，可起两个 Worker 进程分别配
    # WORKER_JOB_TYPES=collector / WORKER_JOB_TYPES=backtest。
    worker_job_types: str = "collector,backtest"
    # 僵尸回收阈值：RUNNING 超过这么久未完成即视为 Worker 已死（kill -9 /
    # 机器重启），回收为 FAILED 以便 run-now 重跑。采集全量同步 500 页约
    # 15 分钟、重试可再拖数分钟，取 60 分钟留足余量；回测随目标期数增长，
    # EXACT4 大回测可跑数小时，取 4 小时。
    collector_stale_running_timeout_seconds: int = Field(
        default=3600, ge=60, le=86400
    )
    backtest_stale_running_timeout_seconds: int = Field(
        default=14400, ge=60, le=604800
    )
    backtest_commit_every: int = Field(default=20, ge=1, le=500)
    backtest_hard_max_targets: int = Field(default=20_000, ge=10, le=100_000)

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    @property
    def cors_origins(self) -> list[str]:
        return [item.strip() for item in self.allowed_origins.split(",") if item.strip()]

    @property
    def worker_job_types_list(self) -> list[str]:
        return [
            item.strip().lower()
            for item in self.worker_job_types.split(",")
            if item.strip()
        ]


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
