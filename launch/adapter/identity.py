"""框架级身份解析端口。

launch 不依赖辅助路由；辅助路由启动时把解析器注册进来。QQ 驱动器在构造
MessageContext 时通过这里解析 qq_uin / qq_group_id；平台身份字段保持独立。
"""

from __future__ import annotations

from collections.abc import Callable

from launch import C, logger

#: 解析器按关键字接收 official_bot_key 与对应的平台标识；实现方可以是任意具名函数。
IdentityResolver = Callable[..., str | None]
#: 展示资料返回 dict；绑定端口返回 {"ok": bool, "reason": str}。
IdentityProfileResolver = Callable[..., dict[str, object] | None]
IdentityBindingResolver = Callable[..., dict[str, object]]

_internal_id_resolver: IdentityResolver | None = None
_openid_by_internal_id_resolver: IdentityResolver | None = None
_openid_by_qq_resolver: IdentityResolver | None = None
_qq_uin_resolver: IdentityResolver | None = None
_qq_group_resolver: IdentityResolver | None = None
_display_profile_resolver: IdentityProfileResolver | None = None
_account_internal_id_resolver: IdentityResolver | None = None
_account_qq_resolver: IdentityResolver | None = None
_bind_qq_resolver: IdentityBindingResolver | None = None
_bind_group_resolver: IdentityBindingResolver | None = None


def register_identity_resolver(
    *,
    internal_id: IdentityResolver | None = None,
    openid_by_internal_id: IdentityResolver | None = None,
    openid_by_qq: IdentityResolver | None = None,
    qq_uin: IdentityResolver | None = None,
    qq_group: IdentityResolver | None = None,
    display_profile: IdentityProfileResolver | None = None,
    account_internal_id: IdentityResolver | None = None,
    account_qq: IdentityResolver | None = None,
    bind_qq: IdentityBindingResolver | None = None,
    bind_group: IdentityBindingResolver | None = None,
) -> None:
    """注册用户/群身份解析器与绑定端口；只覆盖传入的那一部分。"""

    global _internal_id_resolver, _openid_by_internal_id_resolver, _openid_by_qq_resolver, _qq_uin_resolver, _qq_group_resolver
    global _display_profile_resolver, _account_internal_id_resolver, _account_qq_resolver
    global _bind_qq_resolver, _bind_group_resolver
    if internal_id is not None:
        _internal_id_resolver = internal_id
    if openid_by_internal_id is not None:
        _openid_by_internal_id_resolver = openid_by_internal_id
    if openid_by_qq is not None:
        _openid_by_qq_resolver = openid_by_qq
    if qq_uin is not None:
        _qq_uin_resolver = qq_uin
    if qq_group is not None:
        _qq_group_resolver = qq_group
    if display_profile is not None:
        _display_profile_resolver = display_profile
    if account_internal_id is not None:
        _account_internal_id_resolver = account_internal_id
    if account_qq is not None:
        _account_qq_resolver = account_qq
    if bind_qq is not None:
        _bind_qq_resolver = bind_qq
    if bind_group is not None:
        _bind_group_resolver = bind_group


def clear_identity_resolver() -> None:
    """清空解析器；主要供测试和热重载使用。"""

    global _internal_id_resolver, _openid_by_internal_id_resolver, _openid_by_qq_resolver, _qq_uin_resolver, _qq_group_resolver
    global _display_profile_resolver, _account_internal_id_resolver, _account_qq_resolver
    global _bind_qq_resolver, _bind_group_resolver
    _internal_id_resolver = None
    _openid_by_internal_id_resolver = None
    _openid_by_qq_resolver = None
    _qq_uin_resolver = None
    _qq_group_resolver = None
    _display_profile_resolver = None
    _account_internal_id_resolver = None
    _account_qq_resolver = None
    _bind_qq_resolver = None
    _bind_group_resolver = None


def resolve_internal_id(*, official_bot_key: str, platform_user_id: str) -> str:
    """官方 platform_user_id -> internal_id；未接入或冲突时返回空串。"""

    if _internal_id_resolver is None:
        return ""
    try:
        value = _internal_id_resolver(
            official_bot_key=str(official_bot_key or ""),
            platform_user_id=str(platform_user_id or ""),
        )
    except Exception:  # noqa: BLE001 - 身份解析失败不能拖垮 QQ 命令
        logger.opt(colors=True).exception(
            C.join(
                C.warn("内部身份解析失败"),
                C.kv("bot", official_bot_key or "-"),
                C.kv("platform_user_id", platform_user_id or "-"),
            )
        )
        return ""
    return str(value or "").strip()


def resolve_openid_by_internal_id(internal_id: str) -> str:
    """internal_id -> 当前 openid；主动推送的唯一通道解析。"""

    if _openid_by_internal_id_resolver is None:
        return ""
    try:
        return str(
            _openid_by_internal_id_resolver(internal_id=str(internal_id or "")) or ""
        ).strip()
    except Exception:  # noqa: BLE001 - 主动推送解析失败必须失败关闭
        logger.opt(colors=True).exception(C.warn("内部 ID 反查 openid 失败"))
        return ""


def resolve_openid_by_qq(qq_uin: str) -> str:
    """QQ 号 -> 当前 openid；只用于出站 @ 的最后一跳。"""

    if _openid_by_qq_resolver is None:
        return ""
    try:
        return str(_openid_by_qq_resolver(qq_uin=str(qq_uin or "")) or "").strip()
    except Exception:  # noqa: BLE001 - @ 解析失败不能拖垮发送
        logger.opt(colors=True).exception(C.warn("QQ 号反查 openid 失败"))
        return ""


def resolve_qq_uin(*, official_bot_key: str, platform_user_id: str) -> str:
    """官方 platform_user_id -> QQ 号；未接入或解析失败时返回空串。"""

    if _qq_uin_resolver is None:
        return ""
    try:
        value = _qq_uin_resolver(
            official_bot_key=str(official_bot_key or ""),
            platform_user_id=str(platform_user_id or ""),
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
        "internal_id": resolve_internal_id(
            official_bot_key=official_bot_key,
            platform_user_id=platform_user_id,
        ),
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
        value = _qq_group_resolver(
            official_bot_key=str(official_bot_key or ""),
            group_openid=str(group_openid or ""),
        )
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


def resolve_identity_profile(
    *,
    official_bot_key: str,
    platform_user_id: str,
    group_openid: str = "",
) -> dict[str, object]:
    """取消息头展示资料；未接入或失败时返回空字典，调用方自行兜底。"""

    if _display_profile_resolver is None:
        return {}
    try:
        value = _display_profile_resolver(
            official_bot_key=str(official_bot_key or ""),
            platform_user_id=str(platform_user_id or ""),
            group_openid=str(group_openid or ""),
        )
    except Exception:  # noqa: BLE001 - 展示资料失败不能拖垮 QQ 命令
        logger.opt(colors=True).exception(
            C.join(
                C.warn("身份展示资料解析失败"),
                C.kv("bot", official_bot_key or "-"),
                C.kv("platform_user_id", platform_user_id or "-"),
            )
        )
        return {}
    return dict(value) if isinstance(value, dict) else {}


def resolve_account_internal_id(*, identifier: str) -> str:
    """用户代码 / QQ 号 / openid -> internal_id；只读，不建号。"""

    if _account_internal_id_resolver is None:
        return ""
    try:
        return str(
            _account_internal_id_resolver(identifier=str(identifier or "")) or ""
        ).strip()
    except Exception:  # noqa: BLE001 - 目标解析失败按不存在处理
        logger.opt(colors=True).exception(C.warn("目标内部 ID 解析失败"))
        return ""


def resolve_account_qq(*, internal_id: str) -> str:
    """internal_id -> 当前 QQ 号；只读，用于 br 不静默覆盖已有绑定。"""

    if _account_qq_resolver is None:
        return ""
    try:
        return str(
            _account_qq_resolver(internal_id=str(internal_id or "")) or ""
        ).strip()
    except Exception:  # noqa: BLE001 - 查询失败按未知处理
        logger.opt(colors=True).exception(C.warn("目标账号 QQ 查询失败"))
        return ""


def bind_qq(*, internal_id: str, qq_uin: str) -> dict[str, object]:
    """按 internal_id 绑定 QQ；冲突由身份库判定，不覆盖。"""

    if _bind_qq_resolver is None:
        return {"ok": False, "reason": "identity_unavailable"}
    try:
        value = _bind_qq_resolver(
            internal_id=str(internal_id or ""), qq_uin=str(qq_uin or "")
        )
    except Exception:  # noqa: BLE001 - 身份库失败按未绑定处理
        logger.opt(colors=True).exception(C.warn("QQ 绑定失败"))
        return {"ok": False, "reason": "identity_unavailable"}
    return dict(value) if isinstance(value, dict) else {
        "ok": False,
        "reason": "identity_unavailable",
    }


def bind_group(*, group_id: str, qq_group_id: str) -> dict[str, object]:
    """按群代码绑定 QQ 群号；冲突由身份库判定，不覆盖。"""

    if _bind_group_resolver is None:
        return {"ok": False, "reason": "identity_unavailable"}
    try:
        value = _bind_group_resolver(
            group_id=str(group_id or ""), qq_group_id=str(qq_group_id or "")
        )
    except Exception:  # noqa: BLE001 - 身份库失败按未绑定处理
        logger.opt(colors=True).exception(C.warn("群号绑定失败"))
        return {"ok": False, "reason": "identity_unavailable"}
    return dict(value) if isinstance(value, dict) else {
        "ok": False,
        "reason": "identity_unavailable",
    }


__all__ = [
    "IdentityBindingResolver",
    "IdentityProfileResolver",
    "IdentityResolver",
    "bind_group",
    "bind_qq",
    "clear_identity_resolver",
    "register_identity_resolver",
    "resolve_account_internal_id",
    "resolve_account_qq",
    "resolve_identity_profile",
    "resolve_internal_id",
    "resolve_openid_by_internal_id",
    "resolve_openid_by_qq",
    "resolve_qq_group_id",
    "resolve_qq_uin",
    "resolve_route_fields",
]
