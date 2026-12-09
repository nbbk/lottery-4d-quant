import secrets
from typing import Annotated

from fastapi import Depends, Header, HTTPException, Request, status
from sqlalchemy.orm import Session

from app.core.config import settings
from app.db.session import get_db

DbSession = Annotated[Session, Depends(get_db)]


def require_admin(
    x_admin_key: Annotated[str | None, Header(alias="X-Admin-Key")] = None,
    request: Request = None,
) -> None:
    configured_key = settings.admin_api_key.strip()
    if not configured_key:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="ADMIN_API_KEY is not configured; write operations are disabled",
        )
    supplied_key = x_admin_key or ""
    if (
        settings.portable_mode
        and request is not None
        and request.headers.get("origin") in settings.cors_origins
    ):
        supplied_key = request.cookies.get("lottery4d_local", "")
    if not secrets.compare_digest(supplied_key.encode(), configured_key.encode()):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="missing or invalid X-Admin-Key",
        )
