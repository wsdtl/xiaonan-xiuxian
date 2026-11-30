"""FastAPI 依赖：统一 session、主人校验与 CSRF。

access=owner 的页面/接口统一用 require_owner；写接口再加 require_csrf。
页面请求未登录时跳登录页，JSON/API 请求返回 401，避免接口被浏览器跳转
包装成“成功”。
"""

from __future__ import annotations

from urllib.parse import quote

from fastapi import Depends, HTTPException, Request, Response

from .auth import (
    CSRF_HEADER_NAME,
    SESSION_COOKIE_NAME,
    PlatformSession,
    service,
)
from .pages import owner_pages


def current_session(request: Request) -> PlatformSession | None:
    """读取 cookie 中的 session；无 cookie、过期或伪造都返回 None。"""

    session_id = request.cookies.get(SESSION_COOKIE_NAME, "")
    return service.require(session_id)


def require_owner(request: Request, response: Response) -> PlatformSession:
    """主人页面/接口的唯一入口依赖。

    主人 HTML 入口未登录时 303 到登录页；其他路径返回 401，
    防止 API 调用方把重定向当成成功。
    """

    session = current_session(request)
    if session is not None:
        response.headers["Cache-Control"] = "no-store"
        return session

    path = request.url.path.rstrip("/") or "/"
    if request.method == "GET" and (
        path in {"/admin", "/assist-router"}
        or any(page.path == path for page in owner_pages())
    ):
        target = request.url.path
        if request.url.query:
            target = f"{target}?{request.url.query}"
        raise HTTPException(
            status_code=303,
            detail="需要主人登录",
            headers={
                "Location": f"/login?next={quote(target, safe='/')}",
                "Cache-Control": "no-store",
            },
        )
    raise HTTPException(
        status_code=401,
        detail="未登录或会话已过期",
        headers={"WWW-Authenticate": "Cookie", "Cache-Control": "no-store"},
    )


def require_csrf(
    request: Request,
    session: PlatformSession = Depends(require_owner),
) -> PlatformSession:
    """写操作依赖：必须已登录且带正确 CSRF token。"""

    token = (
        request.headers.get(CSRF_HEADER_NAME)
        or request.headers.get(CSRF_HEADER_NAME.lower())
        or request.headers.get("x-csrftoken")
        or ""
    )
    origin = str(request.headers.get("origin") or "").rstrip("/")
    expected = str(request.base_url).rstrip("/")
    if origin and origin != expected:
        raise HTTPException(
            status_code=403, detail="拒绝跨站操作", headers={"Cache-Control": "no-store"}
        )
    if not service.verify_csrf(session, token):
        raise HTTPException(
            status_code=403, detail="CSRF 校验失败", headers={"Cache-Control": "no-store"}
        )
    return session


__all__ = ["current_session", "require_csrf", "require_owner"]
