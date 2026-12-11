"""辅助路由：官方 QQ WS 入站 -> 内部身份映射库。

本包不再连接 NapCat；游戏业务只通过 identity 端口读取 internal_id。
"""

from __future__ import annotations

from launch import C, logger
from launch.adapter.identity import register_identity_resolver
from launch.on_event import OnEvent

from .api import endpoints
from .service import AssistRouterService

service = AssistRouterService()


def _resolve_internal_id(*, official_bot_key: str, platform_user_id: str) -> str:
    try:
        return service.resolve_internal_id(
            official_bot_key=official_bot_key,
            platform_user_id=platform_user_id,
        )
    except Exception:  # noqa: BLE001 - 解析失败不能拖垮 QQ 命令
        return ""


def _resolve_account_qq(*, internal_id: str) -> str:
    try:
        return service.identity.account_qq(internal_id)
    except Exception:  # noqa: BLE001 - 查询失败按未知处理
        return ""


def _resolve_openid_by_internal_id(*, internal_id: str) -> str:
    try:
        return service.resolve_openid_by_internal_id(internal_id=internal_id)
    except Exception:  # noqa: BLE001 - 主动推送解析失败必须失败关闭
        return ""


def _resolve_openid_by_qq(*, qq_uin: str) -> str:
    try:
        return service.resolve_openid_by_qq(qq_uin=qq_uin)
    except Exception:  # noqa: BLE001 - @ 解析失败不能拖垮发送
        return ""


def _resolve_qq_uin(*, official_bot_key: str, platform_user_id: str) -> str:
    try:
        return str(
            service.resolve_qq_uin(
                official_bot_key=official_bot_key,
                platform_user_id=platform_user_id,
            )
            or ""
        )
    except Exception:  # noqa: BLE001 - 解析失败不能拖垮 QQ 命令
        return ""


def _resolve_qq_group_id(*, official_bot_key: str, group_openid: str) -> str:
    try:
        return str(
            service.resolve_qq_group_id(
                official_bot_key=official_bot_key,
                group_openid=group_openid,
            )
            or ""
        )
    except Exception:  # noqa: BLE001 - 解析失败不能拖垮 QQ 命令
        return ""


def _display_profile(
    *, official_bot_key: str, platform_user_id: str, group_openid: str = ""
) -> dict:
    try:
        return service.identity.display_profile(platform_user_id, group_openid)
    except Exception:  # noqa: BLE001 - 展示资料失败不能拖垮命令
        return {}


def _resolve_account_internal_id(*, identifier: str) -> str:
    try:
        return service.resolve_account_internal_id(identifier=identifier)
    except Exception:  # noqa: BLE001 - 目标解析失败按不存在处理
        return ""


def _bind_qq(*, internal_id: str, qq_uin: str) -> dict:
    try:
        return service.bind_qq(internal_id=internal_id, qq_uin=qq_uin)
    except Exception:  # noqa: BLE001 - 身份库失败按未绑定处理
        return {"ok": False, "reason": "identity_unavailable"}


def _bind_group(*, group_id: str, qq_group_id: str) -> dict:
    try:
        return service.bind_group(group_id=group_id, qq_group_id=qq_group_id)
    except Exception:  # noqa: BLE001 - 身份库失败按未绑定处理
        return {"ok": False, "reason": "identity_unavailable"}


register_identity_resolver(
    internal_id=_resolve_internal_id,
    openid_by_internal_id=_resolve_openid_by_internal_id,
    account_qq=_resolve_account_qq,
    openid_by_qq=_resolve_openid_by_qq,
    qq_uin=_resolve_qq_uin,
    qq_group=_resolve_qq_group_id,
    display_profile=_display_profile,
    account_internal_id=_resolve_account_internal_id,
    bind_qq=_bind_qq,
    bind_group=_bind_group,
)


@OnEvent.connect(priority=0)
def _start_assist_router() -> None:
    try:
        service.start()
    except Exception:  # noqa: BLE001 - 辅助路由失败不能拖垮主服务
        logger.opt(colors=True).exception(
            C.join(C.warn("辅助路由启动失败，主服务继续运行"))
        )


@OnEvent.disconnect(priority=0)
async def _stop_assist_router() -> None:
    await service.stop()


from . import commands as _commands  # noqa: F401 - 注册平台身份绑定命令


def web_contribution():
    from api import WebContribution
    from .web import identity_page

    return WebContribution("assist-router", pages=(identity_page(),), endpoints=endpoints(service))


__all__ = ["AssistRouterService", "service", "web_contribution"]
