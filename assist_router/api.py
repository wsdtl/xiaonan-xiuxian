"""辅助路由的公开 HTTP 接口；挂到框架现有 FastAPI。

查询只读；绑定/改绑是本地人工操作。所有写操作都只改身份库。
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from fastapi.responses import HTMLResponse

from api import PlatformSession, require_csrf, require_owner
from api.shell import PAGE_HEADERS

from .service import AssistRouterService
from .web import page_html

router = APIRouter(
    prefix="/assist-router",
    tags=["assist-router"],
    dependencies=[Depends(require_owner)],
)


def bind(service: AssistRouterService) -> None:
    @router.get("", response_class=HTMLResponse)
    @router.get("/", response_class=HTMLResponse)
    def page(session: PlatformSession = Depends(require_owner)) -> HTMLResponse:
        return HTMLResponse(page_html(session), headers=dict(PAGE_HEADERS))

    @router.get("/users/resolve")
    def resolve_user(
        official_bot_key: str = Query(...),
        platform_user_id: str = Query(...),
    ) -> dict:
        value = service.resolve_qq_uin(
            official_bot_key=official_bot_key,
            platform_user_id=platform_user_id,
        )
        return {"found": bool(value), "route": value or None}

    @router.get("/groups/resolve")
    def resolve_group(
        official_bot_key: str = Query(...),
        group_openid: str = Query(...),
    ) -> dict:
        value = service.resolve_qq_group_id(
            official_bot_key=official_bot_key,
            group_openid=group_openid,
        )
        return {"found": bool(value), "route": value or None}

    @router.get("/identity/accounts")
    def accounts(limit: int = Query(200, ge=1, le=2000)) -> dict:
        return {"items": service.identity.list_accounts(limit)}

    @router.get("/identity/groups")
    def groups(limit: int = Query(200, ge=1, le=2000)) -> dict:
        return {"items": service.identity.list_groups(limit)}

    @router.get("/identity/conflicts")
    def conflicts(limit: int = Query(200, ge=1, le=2000)) -> dict:
        return {"items": service.identity.list_conflicts(limit)}

    @router.post("/identity/bind-qq")
    def bind_qq(
        internal_id: str = Query(...),
        qq_uin: str = Query(""),
        _session: PlatformSession = Depends(require_csrf),
    ) -> dict:
        return service.identity.bind_qq(internal_id, qq_uin)

    @router.post("/identity/rebind-openid")
    def rebind_openid(
        internal_id: str = Query(...),
        new_openid: str = Query(...),
        _session: PlatformSession = Depends(require_csrf),
    ) -> dict:
        return service.identity.rebind_openid(internal_id, new_openid)

    @router.post("/identity/bind-group")
    def bind_group(
        group_id: str = Query(...),
        qq_group_id: str = Query(""),
        _session: PlatformSession = Depends(require_csrf),
    ) -> dict:
        return service.identity.bind_group(group_id, qq_group_id)
