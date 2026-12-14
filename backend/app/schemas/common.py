from datetime import date, datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.core.enums import DEFAULT_K_VALUES, CollectorMode, Game, ModelName, ProbabilityModel


class ORMModel(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class DrawOut(ORMModel):
    id: UUID
    game: str
    issue: str
    draw_date: date
    full_result: str
    p1: int
    p2: int
    p3: int
    p4: int
    rule_version: str
    verified: bool
    created_at: datetime


class DrawList(BaseModel):
    items: list[DrawOut]
    total: int
    page: int
    page_size: int


class CollectorRunOut(ORMModel):
    id: UUID
    game: str
    mode: str
    status: str
    requested_pages: int
    pages_fetched: int
    rows_received: int
    rows_inserted: int
    rows_updated: int
    started_at: datetime | None
    finished_at: datetime | None
    error_message: str | None
    created_at: datetime


class CollectRequest(BaseModel):
    game: Game
    max_pages: int = Field(default=3, ge=1, le=1000)
    mode: CollectorMode | None = None


class SourceStatusOut(BaseModel):
    """GET /collectors/sources 的单源健康状态（第 4 项）。

    只返回“有没有配 Key”（has_key），永远不返回 Key 本身；has_key
    只对需要 Key 的源有意义，免 Key 的源恒为 False。
    enabled=False 的源是配置里被跳过的（未填 Key / 正在冷却期 /
    未知名字），原因写在 status_detail 里。
    """

    name: str
    group: str
    history_mode: str
    needs_key: bool
    has_key: bool
    enabled: bool
    status_detail: str
    consecutive_failures: int
    in_cooldown: bool
    cooldown_until: datetime | None
    last_success_at: datetime | None
    last_failure_at: datetime | None
    last_error: str | None
    last_latency_ms: int | None


class BacktestCreate(BaseModel):
    game: Game
    model_name: ProbabilityModel = ModelName.BAYESIAN_POSITION
    parameters: dict[str, Any] = Field(default_factory=dict)
    min_train_size: int = Field(default=500, ge=30, le=10000)
    k_values: list[int] = Field(default_factory=lambda: list(DEFAULT_K_VALUES))
    max_targets: int | None = Field(default=None, ge=10, le=20000)

    @field_validator("k_values")
    @classmethod
    def validate_k_values(cls, values: list[int]) -> list[int]:
        normalized = sorted(set(values))
        if not normalized or any(value < 1 or value > 10000 for value in normalized):
            raise ValueError("k_values must contain integers between 1 and 10000")
        return normalized


class BacktestJobOut(ORMModel):
    id: UUID
    game: str
    model_name: str
    parameters: dict[str, Any]
    min_train_size: int
    k_values: list[int]
    max_targets: int | None
    status: str
    progress_current: int
    progress_total: int
    summary: dict[str, Any] | None
    error_message: str | None
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None


class BacktestResultOut(ORMModel):
    id: UUID
    job_id: UUID
    target_issue: str
    target_date: date
    market: str
    mask: str
    k: int
    hit: bool
    actual_candidate: str
    actual_rank: int
    baseline_probability: float
    selected_probability_mass: float


class BacktestResultList(BaseModel):
    items: list[BacktestResultOut]
    total: int
    limit: int
    offset: int


class ModelRunOut(ORMModel):
    id: UUID
    game: str
    target_issue: str
    model_name: str
    model_version: str
    train_start_issue: str
    train_end_issue: str
    train_size: int
    generated_at: datetime


class ReplayRequest(BaseModel):
    game: Game
    target_issue: str = Field(min_length=1, max_length=32)
    model_name: ModelName = ModelName.BAYESIAN_POSITION
    parameters: dict[str, Any] = Field(default_factory=dict)
    min_train_size: int = Field(default=100, ge=30, le=10000)
    k_values: list[int] = Field(default_factory=lambda: list(DEFAULT_K_VALUES))

    @field_validator("k_values")
    @classmethod
    def validate_k_values(cls, values: list[int]) -> list[int]:
        normalized = sorted(set(values))
        if not normalized or any(value < 1 or value > 10000 for value in normalized):
            raise ValueError("k_values must contain integers between 1 and 10000")
        return normalized


class RankingOut(BaseModel):
    candidate: str
    rank: int
    probability: float


class ReplayMarketOut(BaseModel):
    market: str
    mask: str
    candidate_space: int
    actual_candidate: str
    actual_rank: int
    baseline_by_k: dict[str, float]
    hit_by_k: dict[str, bool]
    selected_mass_by_k: dict[str, float]
    ranking: list[RankingOut]


class ReplayOut(BaseModel):
    run_id: UUID
    game: str
    target_issue: str
    target_date: date
    actual_four: str
    model_name: str
    train_start_issue: str
    train_end_issue: str
    train_size: int
    generated_at: datetime
    markets: list[ReplayMarketOut]
    warning: str
    # 复查接口用：True 表示目标期之前的训练数据与回放当时的 data_hash 一致，
    # 即当前按现存数据重算的结果与原始榜单一致；False 时 warning 会追加说明。
    data_hash_verified: bool = True
