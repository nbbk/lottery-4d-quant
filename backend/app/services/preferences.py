from contextlib import contextmanager
from contextvars import ContextVar
from typing import Any

from sqlalchemy.orm import Session

from app.core.config import Settings, settings
from app.models.entities import AppPreference

RUNTIME_FIELDS = (
    "collector_sources", "collector_page_size", "collector_page_delay_seconds",
    "collector_timeout_seconds", "collector_max_retries", "collector_hard_max_pages",
    "collector_verify_crosscheck", "collector_crosscheck_sample", "collector_crosscheck_max_single_queries",
    "collector_source_max_failures", "collector_source_cooldown_hours",
    "collector_verify_history_days", "collector_verify_history_limit",
    "scheduler_enabled", "scheduler_hour", "scheduler_minute", "scheduler_recent_pages",
)
SOURCE_FIELDS = (
    "sporttery_history_url", "source_17500_pl5_url", "source_17500_qxc_url",
    "source_500com_base_url", "source_qxtool_url", "source_owlcloud_base_url",
    "source_juhe_url", "source_liuliu1_url", "source_owlcloud_pl5_slug",
    "source_owlcloud_qxc_slug", "source_juhe_pl5_id", "source_juhe_qxc_id",
    "source_liuliu1_pl5_id", "source_liuliu1_qxc_id",
)
SOURCE_SECRETS = ("owlcloud_api_key", "juhe_api_key", "liuliu1_api_key")
EDITABLE_FIELDS = (*RUNTIME_FIELDS, *SOURCE_FIELDS, *SOURCE_SECRETS)
_current: ContextVar[Settings | None] = ContextVar("runtime_preferences", default=None)


def read_preference(session: Session, name: str) -> dict[str, Any]:
    row = session.get(AppPreference, name)
    return row.value if row is not None else {}


def write_preference(session: Session, name: str, value: dict[str, Any]) -> None:
    session.merge(AppPreference(name=name, value=value))
    session.commit()


def effective_settings(session: Session) -> Settings:
    overrides = read_preference(session, "runtime")
    return settings.model_copy(update={k: v for k, v in overrides.items() if k in EDITABLE_FIELDS})


@contextmanager
def configured_for(session: Session):
    token = _current.set(effective_settings(session))
    try:
        yield
    finally:
        _current.reset(token)


class RuntimeSettings:
    def __getattr__(self, name: str):
        return getattr(_current.get() or settings, name)


runtime_settings = RuntimeSettings()
