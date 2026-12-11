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
PAGE_MEDIA_TYPE = "application/vnd.xiaonan.page+json"


def wants_page_content(request: Request) -> bool:
    for value in request.headers.get("accept", "").split(","):
        media, *params = value.lower().split(";")
        if media.strip() == PAGE_MEDIA_TYPE:
            for param in params:
                name, _, quality = param.strip().partition("=")
                if name == "q":
                    try:
                        return 0 < float(quality) <= 1
                    except ValueError:
                        return False
            return True
    return False


def current_session(request: Request) -> PlatformSession | None:
    """读取 cookie 中的 session；无 cookie、过期或伪造都返回 None。"""

    session_id = request.cookies.get(SESSION_COOKIE_NAME, "")
    return service.require(session_id)


def require_owner(request: Request, response: Response) -> PlatformSession:
    """主人 API 缺少有效会话时返回 401。"""
    return _require_owner(request, response, owner_page=False)


def require_owner_page(request: Request, response: Response) -> PlatformSession:
    """声明式主人页面明确走 HTML 鉴权，包含不进菜单的动态详情页。"""
    return _require_owner(request, response, owner_page=True)


def _require_owner(
    request: Request, response: Response, *, owner_page: bool,
) -> PlatformSession:
    session = current_session(request)
    if session is not None:
        response.headers["Cache-Control"] = "no-store"
        return session

    if owner_page:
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

    token = request.headers.get(CSRF_HEADER_NAME) or ""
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
