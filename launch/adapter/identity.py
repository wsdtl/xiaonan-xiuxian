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

#: 绑定端口在解析器缺失或抛错时的统一回报。
_IDENTITY_UNAVAILABLE: dict[str, object] = {"ok": False, "reason": "identity_unavailable"}

#: 已注册的解析器；键与 `register_identity_resolver` 的关键字同名。
#: 用一张表而不是十个模块变量：注册和清空都只碰这一处。
_RESOLVERS: dict[str, Callable[..., object] | None] = {}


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

    provided = {
        "internal_id": internal_id,
        "openid_by_internal_id": openid_by_internal_id,
        "openid_by_qq": openid_by_qq,
        "qq_uin": qq_uin,
        "qq_group": qq_group,
        "display_profile": display_profile,
        "account_internal_id": account_internal_id,
        "account_qq": account_qq,
        "bind_qq": bind_qq,
        "bind_group": bind_group,
    }
    # 只覆盖显式传入的项；None 表示"不改这一项"。
    for name, func in provided.items():
        if func is not None:
            _RESOLVERS[name] = func


def clear_identity_resolver() -> None:
    """清空解析器；主要供测试和热重载使用。"""

    _RESOLVERS.clear()


def _resolver(name: str) -> Callable[..., object] | None:
    """取一个已注册的解析器；未注册返回 None，由调用方失败关闭。"""

    return _RESOLVERS.get(name)


def _resolve_text(name: str, warn: str, /, **kwargs: object) -> str:
    """调用一个返回文本的解析器：未注册、抛错、空值一律给空串。

    `warn` 是异常日志的标题；`kwargs` 原样透传，值统一转成去空白的字符串。
    """

    resolver = _resolver(name)
    if resolver is None:
        return ""
    try:
        value = resolver(**{key: str(item or "") for key, item in kwargs.items()})
    except Exception:  # noqa: BLE001 - 身份解析失败不能拖垮协议命令
        logger.opt(colors=True).exception(
            C.join(
                C.warn(warn),
                *(C.kv(key, str(item or "-")) for key, item in kwargs.items()),
            )
        )
        return ""
    return str(value or "").strip()


def _resolve_mapping(
    name: str, warn: str, fallback: dict[str, object], /, **kwargs: object
) -> dict[str, object]:
    """调用一个返回字典的解析器；未注册、抛错、非字典一律给 `fallback`。"""

    resolver = _resolver(name)
    if resolver is None:
        return dict(fallback)
    try:
        value = resolver(**{key: str(item or "") for key, item in kwargs.items()})
    except Exception:  # noqa: BLE001 - 展示资料失败不能拖垮协议命令
        logger.opt(colors=True).exception(
            C.join(
                C.warn(warn),
                *(C.kv(key, str(item or "-")) for key, item in kwargs.items()),
            )
        )
        return dict(fallback)
    return dict(value) if isinstance(value, dict) else dict(fallback)


def resolve_internal_id(*, official_bot_key: str, platform_user_id: str) -> str:
    """官方 platform_user_id -> internal_id；未接入或冲突时返回空串。"""

    return _resolve_text(
        "internal_id", "内部身份解析失败",
        official_bot_key=official_bot_key, platform_user_id=platform_user_id,
    )


def resolve_openid_by_internal_id(internal_id: str) -> str:
    """internal_id -> 当前 openid；主动推送的唯一通道解析。"""

    return _resolve_text(
        "openid_by_internal_id", "内部 ID 反查 openid 失败", internal_id=internal_id,
    )


def resolve_openid_by_qq(qq_uin: str) -> str:
    """QQ 号 -> 当前 openid；只用于出站 @ 的最后一跳。"""

    return _resolve_text("openid_by_qq", "QQ 号反查 openid 失败", qq_uin=qq_uin)


def resolve_qq_uin(*, official_bot_key: str, platform_user_id: str) -> str:
    """官方 platform_user_id -> QQ 号；未接入或解析失败时返回空串。"""

    return _resolve_text(
        "qq_uin", "用户身份解析失败",
        official_bot_key=official_bot_key, platform_user_id=platform_user_id,
    )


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

    return _resolve_text(
        "qq_group", "群身份解析失败",
        official_bot_key=official_bot_key, group_openid=group_openid,
    )


def resolve_identity_profile(
    *,
    official_bot_key: str,
    platform_user_id: str,
    group_openid: str = "",
) -> dict[str, object]:
    """取消息头展示资料；未接入或失败时返回空字典，调用方自行兜底。"""

    return _resolve_mapping(
        "display_profile", "身份展示资料解析失败", {},
        official_bot_key=official_bot_key,
        platform_user_id=platform_user_id,
        group_openid=group_openid,
    )


def resolve_account_internal_id(*, identifier: str) -> str:
    """用户代码 / QQ 号 / openid -> internal_id；只读，不建号。"""

    return _resolve_text(
        "account_internal_id", "目标内部 ID 解析失败", identifier=identifier,
    )


def resolve_account_qq(*, internal_id: str) -> str:
    """internal_id -> 当前 QQ 号；只读，用于 br 不静默覆盖已有绑定。"""

    return _resolve_text("account_qq", "目标账号 QQ 查询失败", internal_id=internal_id)


def bind_qq(*, internal_id: str, qq_uin: str) -> dict[str, object]:
    """按 internal_id 绑定 QQ；冲突由身份库判定，不覆盖。"""

    return _resolve_mapping(
        "bind_qq", "QQ 绑定失败", _IDENTITY_UNAVAILABLE,
        internal_id=internal_id, qq_uin=qq_uin,
    )


def bind_group(*, group_id: str, qq_group_id: str) -> dict[str, object]:
    """按群代码绑定 QQ 群号；冲突由身份库判定，不覆盖。"""

    return _resolve_mapping(
        "bind_group", "群号绑定失败", _IDENTITY_UNAVAILABLE,
        group_id=group_id, qq_group_id=qq_group_id,
    )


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
