"""框架级身份解析端口。

launch 不依赖辅助路由；辅助路由启动时把解析器注册进来。QQ 驱动器在构造
MessageContext 时通过这里解析 qq_uin / qq_group_id；平台身份字段保持独立。
"""

from __future__ import annotations

from collections.abc import Callable

from launch import C, logger

IdentityResolver = Callable[[str, str], str | None]

_qq_uin_resolver: IdentityResolver | None = None
_qq_group_resolver: IdentityResolver | None = None


def register_identity_resolver(
    *,
    qq_uin: IdentityResolver | None = None,
    qq_group: IdentityResolver | None = None,
) -> None:
    """注册用户/群身份解析器；只覆盖传入的那一部分。"""

    global _qq_uin_resolver, _qq_group_resolver
    if qq_uin is not None:
        _qq_uin_resolver = qq_uin
    if qq_group is not None:
        _qq_group_resolver = qq_group


def clear_identity_resolver() -> None:
    """清空解析器；主要供测试和热重载使用。"""

    global _qq_uin_resolver, _qq_group_resolver
    _qq_uin_resolver = None
    _qq_group_resolver = None


def resolve_qq_uin(*, official_bot_key: str, platform_user_id: str) -> str:
    """官方 platform_user_id -> QQ 号；未接入或解析失败时返回空串。"""

    if _qq_uin_resolver is None:
        return ""
    try:
        value = _qq_uin_resolver(
            str(official_bot_key or ""), str(platform_user_id or "")
        )
    except Exception:  # noqa: BLE001 - 身份解析失败不能拖垮 QQ 命令
        logger.opt(colors=True).exception(
            C.join(
                C.warn("用户身份解析失败"),
                C.kv("bot", official_bot_key or "-"),
                C.kv("platform_user_id", platform_user_id or "-"),
            )
        )
        return ""
    return str(value or "").strip()


def resolve_route_fields(
    *,
    official_bot_key: str,
    platform_user_id: str,
    group_openid: str = "",
) -> dict[str, str]:
    """给 MessageContext 生成 qq_uin / qq_group_id；各驱动器共用这一处。"""

    return {
        "qq_uin": resolve_qq_uin(
            official_bot_key=official_bot_key,
            platform_user_id=platform_user_id,
        ),
        "qq_group_id": (
            resolve_qq_group_id(
                official_bot_key=official_bot_key,
                group_openid=group_openid,
            )
            if group_openid
            else ""
        ),
    }


def resolve_qq_group_id(*, official_bot_key: str, group_openid: str) -> str:
    """官方 group_openid -> QQ 群号；未接入或解析失败时返回空串。"""

    if _qq_group_resolver is None:
        return ""
    try:
        value = _qq_group_resolver(str(official_bot_key or ""), str(group_openid or ""))
    except Exception:  # noqa: BLE001 - 身份解析失败不能拖垮 QQ 命令
        logger.opt(colors=True).exception(
            C.join(
                C.warn("群身份解析失败"),
                C.kv("bot", official_bot_key or "-"),
                C.kv("group_openid", group_openid or "-"),
            )
        )
        return ""
    return str(value or "").strip()


__all__ = [
    "IdentityResolver",
    "clear_identity_resolver",
    "register_identity_resolver",
    "resolve_qq_group_id",
    "resolve_qq_uin",
    "resolve_route_fields",
]
