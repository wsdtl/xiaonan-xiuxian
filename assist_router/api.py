"""身份接口声明，查询和写入复用同一身份服务。"""

from __future__ import annotations

from fastapi import Query

from api import EndpointSpec

from .service import AssistRouterService


def endpoints(service: AssistRouterService) -> tuple[EndpointSpec, ...]:
    def resolve_user(official_bot_key: str = Query(...), platform_user_id: str = Query(...)) -> dict:
        value = service.resolve_qq_uin(official_bot_key=official_bot_key, platform_user_id=platform_user_id)
        return {"found": bool(value), "route": value or None}

    def resolve_group(official_bot_key: str = Query(...), group_openid: str = Query(...)) -> dict:
        value = service.resolve_qq_group_id(official_bot_key=official_bot_key, group_openid=group_openid)
        return {"found": bool(value), "route": value or None}

    def accounts(limit: int = Query(200, ge=1, le=2000)) -> dict:
        return {"items": service.identity.list_accounts(limit)}

    def groups(limit: int = Query(200, ge=1, le=2000)) -> dict:
        return {"items": service.identity.list_groups(limit)}

    def conflicts(limit: int = Query(200, ge=1, le=2000)) -> dict:
        return {"items": service.identity.list_conflicts(limit)}

    def bind_qq(internal_id: str = Query(...), qq_uin: str = Query("")) -> dict:
        return service.identity.bind_qq(internal_id, qq_uin)

    def rebind_openid(internal_id: str = Query(...), new_openid: str = Query(...)) -> dict:
        return service.identity.rebind_openid(internal_id, new_openid)

    def bind_group(group_id: str = Query(...), qq_group_id: str = Query("")) -> dict:
        return service.identity.bind_group(group_id, qq_group_id)

    base = "/assist-router"
    return (
        EndpointSpec("resolve-user", "GET", f"{base}/users/resolve", "owner_read", resolve_user),
        EndpointSpec("resolve-group", "GET", f"{base}/groups/resolve", "owner_read", resolve_group),
        EndpointSpec("accounts", "GET", f"{base}/identity/accounts", "owner_read", accounts),
        EndpointSpec("groups", "GET", f"{base}/identity/groups", "owner_read", groups),
        EndpointSpec("conflicts", "GET", f"{base}/identity/conflicts", "owner_read", conflicts),
        EndpointSpec("bind-qq", "POST", f"{base}/identity/bind-qq", "owner_write", bind_qq),
        EndpointSpec("rebind-openid", "POST", f"{base}/identity/rebind-openid", "owner_write", rebind_openid),
        EndpointSpec("bind-group", "POST", f"{base}/identity/bind-group", "owner_write", bind_group),
    )
