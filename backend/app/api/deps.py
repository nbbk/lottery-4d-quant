import secrets
from typing import Annotated

from fastapi import Depends, Header, HTTPException, Request, status
from sqlalchemy.orm import Session

from app.core.config import settings
from app.db.session import get_db
from app.db.session import get_session_factory
from app.services.admin_auth import COOKIE, same_origin, valid_session
from app.services.preferences import read_preference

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
    if request is not None and request.cookies.get(COOKIE):
        if request.method in {"GET", "HEAD"} or same_origin(request):
            with get_session_factory()() as session:
                if valid_session(request, read_preference(session, "account")):
                    return
    if (
        settings.portable_mode
        and request is not None
        and request.headers.get("origin") in settings.cors_origins
    ):
        supplied_key = request.cookies.get("lottery4d_local", "")
    if not secrets.compare_digest(supplied_key.encode(), configured_key.encode()):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="请先登录管理后台，或在右上角填写 API 密钥。",
        )


def require_application_login(request: Request, session: DbSession) -> None:
    if request.url.path in {
        f"{settings.api_v1_prefix}/health",
        f"{settings.api_v1_prefix}/admin/session",
        f"{settings.api_v1_prefix}/admin/login",
    }:
        return
    account = read_preference(session, "account")
    if not account or valid_session(request, account):
        return
    configured = settings.admin_api_key.strip()
    supplied = request.headers.get("x-admin-key", "")
    if configured and secrets.compare_digest(supplied.encode(), configured.encode()):
        return
    raise HTTPException(401, "请先登录。")
