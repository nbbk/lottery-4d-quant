from collections import deque
from threading import Lock
from time import monotonic
from urllib.parse import urlsplit
import re
import time

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, SecretStr, ValidationError
from sqlalchemy import func, select

from app.api.deps import DbSession, require_admin
from app.core.config import Settings, settings
from app.services.admin_auth import COOKIE, hash_password, issue_session, password_matches, same_origin, valid_session
from app.services.collector import SOURCE_REGISTRY
from app.services.preferences import (
    EDITABLE_FIELDS, RUNTIME_FIELDS, SOURCE_FIELDS, SOURCE_SECRETS,
    effective_settings, read_preference, write_preference,
)

router = APIRouter(prefix="/admin", tags=["admin"])
DOMAIN = re.compile(r"(?=.{4,253}$)(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z](?:[a-z0-9-]{0,61}[a-z0-9])?")
_guard = Lock()
_failures: deque[float] = deque()


class Credentials(BaseModel):
    username: str
    password: SecretStr


def require_origin(request: Request) -> None:
    if not same_origin(request):
        raise HTTPException(403, "请通过应用页面提交。")


@router.get("/session")
def session_status(request: Request, session: DbSession):
    account = read_preference(session, "account")
    active = valid_session(request, account)
    return {"configured": bool(account), "authenticated": active,
            "username": account.get("username") if active else None}


@router.post("/login")
def login(payload: Credentials, request: Request, response: Response, session: DbSession):
    require_origin(request)
    account = read_preference(session, "account")
    password = payload.password.get_secret_value()
    with _guard:
        now = monotonic()
        while _failures and _failures[0] <= now - 60:
            _failures.popleft()
        if len(_failures) >= 12:
            raise HTTPException(429, "登录尝试过多，请一分钟后重试。")
        if (
            not account or len(password) > 128 or payload.username != account["username"]
            or not password_matches(password, account["password_hash"])
        ):
            _failures.append(now)
            raise HTTPException(401, "账号或密码错误。")
        _failures.clear()
    issue_session(request, response, account)
    return {"username": account["username"]}


@router.post("/logout")
def logout(request: Request, response: Response):
    require_origin(request)
    response.delete_cookie(COOKIE)
    return {"ok": True}


@router.put("/account", dependencies=[Depends(require_admin)])
def change_account(payload: Credentials, request: Request, response: Response, session: DbSession):
    require_origin(request)
    username = payload.username.strip()
    password = payload.password.get_secret_value()
    if not 1 <= len(username) <= 64 or not 12 <= len(password) <= 128:
        raise HTTPException(422, "用户名须为 1–64 个字符，密码须为 12–128 个字符。")
    account = {"username": username, "password_hash": hash_password(password)}
    write_preference(session, "account", account)
    issue_session(request, response, account)
    return {"username": username}


@router.get("/settings", dependencies=[Depends(require_admin)])
def get_settings(session: DbSession):
    snapshot = effective_settings(session)
    return {
        "version": settings.app_version,
        "values": {name: getattr(snapshot, name) for name in (*RUNTIME_FIELDS, *SOURCE_FIELDS)},
        "secret_status": {name: bool(getattr(snapshot, name)) for name in SOURCE_SECRETS},
        "sources": list(SOURCE_REGISTRY),
    }


@router.put("/settings", dependencies=[Depends(require_admin)])
def update_settings(payload: dict, session: DbSession):
    if not set(payload) <= set(EDITABLE_FIELDS):
        raise HTTPException(422, "设置中存在不支持的字段。")
    try:
        snapshot = Settings.model_validate(effective_settings(session).model_dump() | payload)
    except ValidationError as exc:
        raise HTTPException(422, "配置值超出允许范围。") from exc
    sources = snapshot.collector_sources_list
    if not sources or set(sources) - set(SOURCE_REGISTRY):
        raise HTTPException(422, "至少选择一个支持的数据源。")
    snapshot.collector_sources = ",".join(sources)
    for field in set(payload) & set(SOURCE_FIELDS):
        value = getattr(snapshot, field)
        if len(value) > 512:
            raise HTTPException(422, "数据源配置长度超出限制。")
        if field.endswith("_url"):
            try:
                proposed = urlsplit(value)
                original = urlsplit(Settings.model_fields[field].default)
                allowed = (
                    proposed.scheme == "https" and proposed.hostname == original.hostname
                    and proposed.port in {None, 443} and not proposed.username
                    and not proposed.password and not proposed.query and not proposed.fragment
                )
            except ValueError:
                allowed = False
            if not allowed:
                raise HTTPException(422, f"{field} 只允许对应数据源的公开 HTTPS 地址。")
    if any(len(getattr(snapshot, field)) > 512 for field in SOURCE_SECRETS):
        raise HTTPException(422, "数据源密钥长度超出限制。")
    previous = read_preference(session, "runtime")
    write_preference(session, "runtime", previous | {key: getattr(snapshot, key) for key in payload})
    return get_settings(session)


@router.get("/host", dependencies=[Depends(require_admin)])
def host_status(session: DbSession):
    return {
        "enabled": settings.host_admin_enabled,
        "version": settings.app_version,
        "operation": read_preference(session, "host_operation"),
    }


@router.post("/host", dependencies=[Depends(require_admin)], status_code=202)
def queue_host_operation(payload: dict, session: DbSession):
    if not settings.host_admin_enabled or not read_preference(session, "account"):
        raise HTTPException(409, "请先启用服务器管理并设置网页登录账号。")
    kind = payload.get("action")
    domain = str(payload.get("domain", "")).lower().strip()
    if kind not in {"update", "domain"} or (kind == "domain" and not DOMAIN.fullmatch(domain)):
        raise HTTPException(422, "请选择更新或填写完整域名。")
    if session.get_bind().dialect.name == "postgresql":
        session.execute(select(func.pg_advisory_xact_lock(1468523983)))
    operation = read_preference(session, "host_operation")
    if operation.get("status") in {"queued", "running"} and time.time() - operation.get("timestamp", 0) < 3600:
        raise HTTPException(409, "已有服务器操作在执行。")
    result = {"action": kind, "status": "queued", "timestamp": time.time()}
    if kind == "domain":
        result["domain"] = domain
    write_preference(session, "host_operation", result)
    return result
