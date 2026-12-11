"""平台统一入口与主人鉴权路由。

路由面按冻结口径保持小而稳定：
  GET  /            公开门户壳
  GET  /login       登录页
  POST /login       登录
  POST /logout      退出（CSRF）
  GET  /api/session 当前会话（require_owner）
  GET  /admin       主人后台壳（require_owner）

平台只承接自己的后台入口：
  GET /admin/console（平台消息监测）。
游戏页面/路由由组件注册，api 不依赖游戏层或辅助路由。
"""

from __future__ import annotations

import json
from pathlib import Path
from urllib.parse import parse_qs

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response

from .auth import (
    SESSION_COOKIE_NAME,
    SESSION_TTL_SECONDS,
    PlatformSession,
    service,
    session_payload,
)
from .deps import current_session, require_csrf, require_owner
from .page_contrib import EndpointSpec, PageContribution, WebContribution
from .pages import PageRegistry, PageSpec
from .monitor import console_endpoints, console_page
from .shell import (
    JSON_HEADERS,
    PAGE_HEADERS,
    admin_body,
    render_login_page,
    render_public_portal,
)

router = APIRouter()


def _html(response: str, status_code: int = 200) -> HTMLResponse:
    return HTMLResponse(response, status_code=status_code, headers=dict(PAGE_HEADERS))


def _json(payload: object, status_code: int = 200) -> JSONResponse:
    return JSONResponse(payload, status_code=status_code, headers=dict(JSON_HEADERS))


def _is_secure(request: Request) -> bool:
    return (
        request.url.scheme == "https"
        or str(request.headers.get("x-forwarded-proto") or "").lower() == "https"
    )


def _set_session_cookie(
    response: Response, request: Request, session: PlatformSession
) -> None:
    response.set_cookie(
        SESSION_COOKIE_NAME,
        session.session_id,
        max_age=SESSION_TTL_SECONDS,
        path="/",
        httponly=True,
        secure=_is_secure(request),
        samesite="strict",
    )


def _clear_session_cookie(response: Response, request: Request) -> None:
    response.delete_cookie(
        SESSION_COOKIE_NAME,
        path="/",
        httponly=True,
        secure=_is_secure(request),
        samesite="strict",
    )


def _source(request: Request) -> str:
    client = request.client
    return client.host if client is not None and client.host else "unknown"


def _safe_next(value: object) -> str:
    """只允许站内绝对路径，避免登录后被带到外部站点。"""

    text = str(value or "").strip()
    if not text or len(text) > 2048:
        return ""
    if not text.startswith("/") or text.startswith("//"):
        return ""
    if "\\" in text or "\r" in text or "\n" in text:
        return ""
    return text


async def _credentials(request: Request) -> tuple[str, str, str, bool]:
    """读取 JSON 或 urlencoded 表单；返回 username/password/next/is_form。"""

    content_type = str(request.headers.get("content-type") or "").split(";", 1)[0].strip().lower()
    raw = await request.body()
    if content_type == "application/json" or (
        not content_type and raw.lstrip().startswith(b"{")
    ):
        try:
            payload = json.loads(raw.decode("utf-8") or "{}")
        except (UnicodeDecodeError, ValueError) as exc:
            raise HTTPException(status_code=400, detail="请求体不是合法 JSON") from exc
        if not isinstance(payload, dict):
            raise HTTPException(status_code=400, detail="请求体必须是 JSON 对象")
        return (
            str(payload.get("username") or ""),
            str(payload.get("password") or ""),
            str(payload.get("next") or ""),
            False,
        )

    if content_type in {"application/x-www-form-urlencoded", ""}:
        try:
            form = parse_qs(raw.decode("utf-8"), keep_blank_values=True)
        except UnicodeDecodeError as exc:
            raise HTTPException(status_code=400, detail="表单编码不是 UTF-8") from exc
        return (
            str((form.get("username") or [""])[0]),
            str((form.get("password") or [""])[0]),
            str((form.get("next") or [""])[0]),
            True,
        )

    raise HTTPException(status_code=415, detail="只接受 JSON 或 urlencoded 表单")


@router.get("/", response_class=HTMLResponse, include_in_schema=False)
def public_portal(request: Request) -> HTMLResponse:
    """公开门户壳；匿名可访问，公开菜单里不出现 owner 入口。"""

    pages = getattr(request.app.state, "page_registry", PageRegistry())
    return _html(render_public_portal(current_session(request), pages))


@router.get("/login", response_class=HTMLResponse, include_in_schema=False)
def login_page(request: Request) -> HTMLResponse:
    """登录页；未配置密码或主人列表时展示关闭原因。"""

    session = current_session(request)
    next_path = _safe_next(request.query_params.get("next", ""))
    reason = "" if session is not None else service.login_disabled_reason()
    return _html(
        render_login_page(
            session,
            next_path=next_path,
            disabled_reason=reason,
        )
    )


async def login(request: Request) -> Response:
    """校验主人列表项 + 共享密码，签发 12h 统一 session。"""

    username, password, next_value, is_form = await _credentials(request)
    next_path = _safe_next(next_value or request.query_params.get("next", ""))

    reason = service.login_disabled_reason()
    if reason:
        raise HTTPException(status_code=503, detail="主人登录未启用")
    if len(username) > 256 or len(password) > 512:
        raise HTTPException(status_code=400, detail="用户名或密码过长")

    source = _source(request)
    if service.is_rate_limited(source):
        raise HTTPException(status_code=429, detail="登录失败次数过多,请稍后再试")

    session = service.login(username, password, source=source)
    if session is None:
        raise HTTPException(status_code=401, detail="用户名或密码错误")

    if is_form and "text/html" in str(request.headers.get("accept") or ""):
        response: Response = RedirectResponse(
            url=next_path or "/admin",
            status_code=303,
            headers=dict(PAGE_HEADERS),
        )
    else:
        response = _json(
            {
                **session_payload(session),
                "next": next_path or "/admin",
            }
        )
    _set_session_cookie(response, request, session)
    return response


async def logout(
    request: Request,
    session: PlatformSession = Depends(require_csrf),
) -> Response:
    """退出：校验 CSRF，吊销 session，并删除全站 cookie。"""

    service.logout(session.session_id)
    response = _json({"ok": True})
    _clear_session_cookie(response, request)
    return response


def session_info(
    session: PlatformSession = Depends(require_owner),
) -> Response:
    """当前主人会话；未登录返回 401。"""

    return _json(session_payload(session))


def web_contribution() -> WebContribution:
    return WebContribution(
        "platform",
        pages=(PageContribution(PageSpec("admin", "后台", "/admin", access="owner", audience="主人",
                                         menu_group="后台", surface="admin"), admin_body, "wide"), console_page()),
        endpoints=(
            EndpointSpec("login", "POST", "/login", "login", login),
            EndpointSpec("logout", "POST", "/logout", "owner_write", logout),
            EndpointSpec("session", "GET", "/api/session", "owner_read", session_info),
            *console_endpoints(),
        ),
        web_root=Path(__file__).resolve().parent / "web",
    )


__all__ = ["router"]
