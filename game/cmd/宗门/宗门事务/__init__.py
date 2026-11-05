"""宗门事务：玩家宗门关系命令。"""

from __future__ import annotations

from game.app import current_game_services
from game.features.jiezhi import JiezhiError
from game.features.zongmen import SectFeatureError

from ...command import GameCommand
from . import reply, space_reply
from ...reply_composer import send_game_reply
from launch.adapter import MessageContext
from message import M
from typing import Any


@GameCommand.command(
    cmd="宗门",
    metadata={
        "scope": "通用",
        "guard_rule": "自主空闲或休息且可行动",
        "space": "宗门根",
        "help": {
            "category": "宗门",
            "summary": "创建和管理玩家宗门",
            "usage": (
                "宗门",
                "宗门 创建 宗门名",
                "宗门 邀请 角色名或编号",
                "宗门 拒绝",
                "宗门 逐出 角色名或编号",
                "宗门 任命长老 角色名或编号",
                "宗门 罢免长老 角色名或编号",
                "宗门 转让 角色名或编号",
                "宗门 解散",
            ),
            "side_effect": "创建宗门须在地表任意位置；邀请 600 秒内有效；加入宗门用「加入宗门」，退出宗门用「退出宗门」；进入/离开芥子空间用「进入宗门」「离开宗门」",
            "order": 36,
        },
    },
)
async def sect_command(
    game_user_id: str, message: str, message_context: MessageContext, manager: Any
) -> None:
    services = current_game_services()
    feature = services.features.zongmen
    if str(message or "").strip().split()[:1] == ["解散"]:
        await services.features.jiezhi.evict_own_sect(
            game_user_id, f"{message_context .request_id }:evict"
        )
    try:
        entry = await feature.enter(game_user_id, message_context.request_id, message)
    except SectFeatureError as exc:
        await send_game_reply(reply.error(feature.copy(), exc.code), title="宗门")
        return
    if entry.kind == "format":
        await send_game_reply(
            reply.format_error(feature.copy(), feature.page_actions("格式")),
            title="宗门",
        )
    elif entry.kind == "page" and entry.page is not None:
        title = f"宗门 {entry .page .name }" if entry.page.name else "宗门"
        await send_game_reply(
            reply.page(
                feature.copy(), entry.page, feature.page_actions(entry.page.page)
            ),
            title=title,
        )
    elif entry.kind == "operation" and entry.operation is not None:
        operation = entry.operation
        if operation.action == "创建":
            space = current_game_services().features.jiezhi
            try:
                entered = await space.enter(
                    game_user_id, f"{message_context .request_id }:space"
                )
                view = await space.view(game_user_id)
            except JiezhiError:
                pass
            else:
                await send_game_reply(
                    space_reply.entered(space, entered), title="创建宗门"
                )
                await send_game_reply(space_reply.plaza(space, view), title="宗门广场")
                return
        title = f"宗门 {operation .action }"
        if operation.target_name:
            title += f" {operation .target_name }"
        await send_game_reply(
            reply.operation(
                feature.copy(),
                operation,
                feature.page_actions(operation.page.page),
            ),
            title=title,
        )


async def _space_enter(game_user_id: str, message_context: MessageContext) -> None:
    services = current_game_services()
    feature = services.features.jiezhi
    try:
        result = await feature.enter(game_user_id, message_context.request_id)
        view = await feature.view(game_user_id)
    except JiezhiError as exc:
        await send_game_reply(
            M.document()
            .section("芥子空间", icon="game.pin")
            .line(feature.error(str(exc)))
            .build(),
            title="芥子空间",
        )
        return
    from . import space_reply

    await send_game_reply(space_reply.entered(feature, result), title="进入宗门")
    await send_game_reply(space_reply.plaza(feature, view), title="宗门广场")


@GameCommand.command(
    cmd=("进入宗门", "入宗"),
    metadata={
        "scope": "通用",
        "guard_rule": "自主空闲或休息且可行动",
        "space": "任意",
        "help": {
            "category": "宗门",
            "summary": "进入本宗芥子空间",
            "usage": ("进入宗门", "入宗"),
            "side_effect": "本宗成员单人进入；队伍/同行只能由队长/宗主带队进入",
            "order": 37,
        },
    },
)
async def enter_sect_space(
    game_user_id: str, message: str, message_context: MessageContext, manager: Any
) -> None:
    await _space_enter(game_user_id, message_context)


async def _space_leave(game_user_id: str, message_context: MessageContext) -> None:
    services = current_game_services()
    feature = services.features.jiezhi
    try:
        result = await feature.leave(game_user_id, message_context.request_id)
    except JiezhiError as exc:
        await send_game_reply(
            M.document()
            .section("芥子空间", icon="game.pin")
            .line(feature.error(str(exc)))
            .build(),
            title="离开宗门",
        )
        return
    from . import space_reply

    await send_game_reply(space_reply.left(feature, result), title="离开宗门")


@GameCommand.command(
    cmd=("离开宗门", "离宗"),
    metadata={
        "scope": "通用",
        "guard_rule": "自主空闲或休息且可行动",
        "space": "任意",
        "help": {
            "category": "宗门",
            "summary": "离开本宗芥子空间",
            "usage": ("离开宗门", "离宗"),
            "side_effect": "回自己进入前的地表位置；不是退出宗门",
            "order": 38,
        },
    },
)
async def leave_sect_space(
    game_user_id: str, message: str, message_context: MessageContext, manager: Any
) -> None:
    await _space_leave(game_user_id, message_context)


@GameCommand.command(
    cmd="加入宗门",
    metadata={
        "scope": "通用",
        "guard_rule": "自主空闲或休息且可行动",
        "space": "任意",
        "help": {
            "category": "宗门",
            "summary": "接受宗门邀请并加入宗门",
            "usage": ("加入宗门",),
            "side_effect": "接受后自动进入本宗宗门广场；与「进入宗门」不同",
            "order": 39,
        },
    },
)
async def join_sect(
    game_user_id: str, message: str, message_context: MessageContext, manager: Any
) -> None:
    services = current_game_services()
    feature = services.features.zongmen
    space = services.features.jiezhi
    if not await space.can_join_sect_alone(game_user_id):
        await send_game_reply(
            M.document()
            .section("加入宗门", icon="game.seed")
            .line("请先退出队伍/宗门同行，再加入宗门。")
            .build(),
            title="加入宗门",
        )
        return
    try:
        result = await feature.accept(game_user_id, message_context.request_id)
    except SectFeatureError as exc:
        await send_game_reply(reply.error(feature.copy(), exc.code), title="加入宗门")
        return
    try:
        entered = await space.enter(
            game_user_id, f"{message_context .request_id }:space"
        )
        view = await space.view(game_user_id)
    except JiezhiError as exc:
        await send_game_reply(
            reply.operation(
                feature.copy(), result, feature.page_actions(result.page.page)
            ),
            title="加入宗门",
        )
        return
    from . import space_reply

    await send_game_reply(space_reply.entered(space, entered), title="加入宗门")
    await send_game_reply(space_reply.plaza(space, view), title="宗门广场")


@GameCommand.command(
    cmd="退出宗门",
    metadata={
        "scope": "通用",
        "guard_rule": "自主空闲或休息且可行动",
        "space": "任意",
        "help": {
            "category": "宗门",
            "summary": "退出当前宗门",
            "usage": ("退出宗门",),
            "side_effect": "退出前若在芥子空间内会先离开空间；宗主须先转让或解散",
            "order": 40,
        },
    },
)
async def quit_sect(
    game_user_id: str, message: str, message_context: MessageContext, manager: Any
) -> None:
    feature = current_game_services().features.zongmen
    space = current_game_services().features.jiezhi
    try:
        current = await space.current(game_user_id)
        if current.space_type != "地表":
            await space.leave(game_user_id, f"{message_context .request_id }:space")
        result = await feature.leave(game_user_id, message_context.request_id)
    except (SectFeatureError, JiezhiError) as exc:
        code = exc.code if isinstance(exc, SectFeatureError) else str(exc)
        await send_game_reply(reply.error(feature.copy(), code), title="退出宗门")
        return
    await send_game_reply(
        reply.operation(feature.copy(), result, feature.page_actions(result.page.page)),
        title="退出宗门",
    )


__all__ = []
