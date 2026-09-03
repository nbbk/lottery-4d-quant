import pytest
from fastapi import HTTPException

from app.api.deps import require_admin
from app.core.config import settings


def test_write_operations_are_closed_when_admin_key_is_unconfigured(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "admin_api_key", "")
    with pytest.raises(HTTPException) as error:
        require_admin(None)
    assert error.value.status_code == 503


def test_admin_key_uses_exact_match(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "admin_api_key", "correct-secret")
    with pytest.raises(HTTPException) as error:
        require_admin("wrong-secret")
    assert error.value.status_code == 403
    assert require_admin("correct-secret") is None
