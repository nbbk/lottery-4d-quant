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
    portable_mode: bool = False
    demo_mode: bool = False
    queue_retries: bool = False
    host_admin_enabled: bool = False

    sporttery_history_url: str = (
        "https://webapi.sporttery.cn/gateway/lottery/getHistoryPageListV1.qry"
    )
    collector_page_size: int = Field(default=100, ge=10, le=100)
    collector_page_delay_seconds: float = Field(default=0.6, ge=0.0, le=10.0)
    collector_timeout_seconds: float = Field(default=25.0, ge=5.0, le=120.0)
    collector_max_retries: int = Field(default=4, ge=1, le=10)
    collector_hard_max_pages: int = Field(default=1000, ge=1, le=5000)

    # --- 多源兜底采集（第 4 项）：官方源优先，失败后按顺序轮询第三方源 ---
    # 顺序与开关：逗号分隔，按顺序兜底；删掉一个名字 = 停用该源；
    # 调换位置 = 调优先级；改完重启 worker/scheduler 生效。
    collector_sources: str = "sporttery,17500,500com,qxtool,owlcloud,juhe,liuliu1"
    # 各源地址默认已内置，只在源换地址时才需要填。
    source_17500_pl5_url: str = "https://data.17500.cn/pl5_asc.txt"
    source_17500_qxc_url: str = "https://data.17500.cn/7xc_asc.txt"
    source_500com_base_url: str = "https://datachart.500.com"
    source_qxtool_url: str = (
        "https://www.qxtool.com/tools/frontend/lottery-results/lottery-api.php"
    )
    source_owlcloud_base_url: str = "https://caipiao.owlcloud.cn"
    source_juhe_url: str = "https://apis.juhe.cn/lottery/query"
    source_liuliu1_url: str = "https://api.liuliu1.com/apis/gateway"
    # 未验证的映射默认值（启用前必须拿 Key 实测确认，见 sources.py 注释）：
    # owlcloud 彩种 slug、juhe lottery_id、liuliu1 caipiaoid。
    source_owlcloud_pl5_slug: str = "pl5"
    source_owlcloud_qxc_slug: str = "qxc"
    source_juhe_pl5_id: str = "pl5"
    source_juhe_qxc_id: str = "qxc"
    # liuliu1 两份文档的 caipiaoid 打架（最新接口说 15=七星彩/17=排列五，
    # 历史接口说 15=排列五/16=七星彩）；这里按“最新”接口取值，启用前必验。
    source_liuliu1_pl5_id: str = "17"
    source_liuliu1_qxc_id: str = "15"
    # Key 只放 .env，不进仓库；无 Key 的源自动跳过、不报错。
    owlcloud_api_key: str = ""
    juhe_api_key: str = ""
    liuliu1_api_key: str = ""
    # 交叉核对：两个及以上独立源对同一期完全一致才置 verified=True。
    collector_verify_crosscheck: bool = True
    # 每 job 抽几期最新数据核对（0 = 关闭写入时核对）。
    collector_crosscheck_sample: int = Field(default=3, ge=0, le=20)
    # 单期查询类源（qxtool/owlcloud/juhe/liuliu1）每次核对最多发几次请求。
    collector_crosscheck_max_single_queries: int = Field(default=10, ge=0, le=50)
    # 健康与退役：一个源连续失败这么多次后自动降级冷却这么久，冷却后自动再试。
    collector_source_max_failures: int = Field(default=5, ge=1, le=100)
    collector_source_cooldown_hours: float = Field(default=24.0, ge=0.0, le=720.0)
    # 历史补核对：每次采集成功后，把最近这么多天内 verified=False 的期
    # 重新拿第二源比对一次（0 = 关闭；上限条数见下）。
    collector_verify_history_days: int = Field(default=30, ge=0, le=365)
    collector_verify_history_limit: int = Field(default=200, ge=0, le=5000)

    scheduler_enabled: bool = True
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
    def collector_sources_list(self) -> list[str]:
        """COLLECTOR_SOURCES 解析后的顺序（去重、去空白、保留原顺序）。"""
        seen: set[str] = set()
        ordered: list[str] = []
        for item in self.collector_sources.split(","):
            name = item.strip().lower()
            if name and name not in seen:
                seen.add(name)
                ordered.append(name)
        return ordered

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
