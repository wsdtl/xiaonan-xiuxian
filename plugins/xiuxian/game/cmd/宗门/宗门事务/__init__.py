"""宗门事务：玩家宗门关系命令。"""

from __future__ import annotations

from plugins.xiuxian.game.app import current_game_services
from plugins.xiuxian.game.features.jiezhi import JiezhiError
from plugins.xiuxian.game.features.zongmen import SectFailure, SectFeatureError

from ...actions import action_calls
from ...command import GameCommand
from .. import space_reply
from . import reply
from ...message_dispatch import send_player_markdown
from message.md_templates import markdown_literal
from launch import logger
from launch.adapter import MessageContext


@GameCommand.command(
    cmd="宗门",
    metadata={
        "scope": "通用",
        "guard_rule": "自主空闲或休息且可行动",
        "space": "宗门根",
        "help": {
            "category": "宗门",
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
            "order": 36,
        
            "text": "创建宗门须在地表任意位置;邀请 600 秒内有效;加入宗门用[加入宗门],退出宗门用[退出宗门];进入/离开芥子空间用[进入宗门][离开宗门]"},
    },
)
async def sect_command(
    game_user_id: str, message: str, message_context: MessageContext
) -> None:
    services = current_game_services()
    feature = services.features.zongmen
    rules = services.core.data.dataset("宗门创造规则")["宗门"]
    try:
        entry = await feature.enter(game_user_id, message_context.request_id, message)
    except (SectFailure, SectFeatureError) as exc:
        await send_player_markdown(
            reply.error_values(exc),
            exit_key="宗门-失败",
        )
        return
    contribution_divisor = rules["贡献"]["来源"]["炼制"]["贡献除数"]
    if entry.kind == "format":
        await send_player_markdown({}, exit_key="宗门-格式错误")
    elif entry.kind == "page" and entry.page is not None:
        await send_player_markdown(
            reply.page_values(entry.page, contribution_divisor=contribution_divisor),
            exit_key="宗门-页面",
            calls=action_calls(feature.page_actions(entry.page.page)),
            use_exit_fallback=True,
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
            except Exception:
                logger.exception("创建宗门后的空间进入失败，账号={}", game_user_id)
            else:
                await send_player_markdown(
                    space_reply.entered_values(entered),
                    exit_key="宗门-创建",
                    calls=action_calls(space.actions()),
                    use_exit_fallback=True,
                )
                await _send_plaza(space, view)
                return
        await send_player_markdown(
            reply.page_values(operation.page, operation, contribution_divisor=contribution_divisor),
            exit_key="宗门-页面",
        )


async def _space_enter(game_user_id: str, message_context: MessageContext) -> None:
    services = current_game_services()
    feature = services.features.jiezhi
    try:
        result = await feature.enter(game_user_id, message_context.request_id)
        view = await feature.view(game_user_id)
    except JiezhiError as exc:
        await send_player_markdown(
            space_reply.failure_values(exc), exit_key="进入宗门-失败",
        )
        return
    except Exception:
        logger.exception("进入宗门空间失败，账号={}", game_user_id)
        await send_player_markdown(space_reply.failure_values(), exit_key="进入宗门-失败")
        return

    await send_player_markdown(
        space_reply.entered_values(result), exit_key="进入宗门-进入",
        calls=action_calls(feature.actions()), use_exit_fallback=True,
    )
    await _send_plaza(feature, view)


async def _send_plaza(feature, view) -> None:
    await send_player_markdown(
        space_reply.plaza_values(view), exit_key="宗门-广场",
        calls=action_calls(feature.actions()), use_exit_fallback=True,
    )


@GameCommand.command(
    cmd=("进入宗门", "入宗"),
    metadata={
        "scope": "通用",
        "guard_rule": "自主空闲或休息且可行动",
        "space": "任意",
        "help": {
            "category": "宗门",
            "usage": ("进入宗门", "入宗"),
            "order": 37,
        
            "text": "本宗成员单人进入;队伍/同行只能由队长/宗主带队进入"},
    },
)
async def enter_sect_space(
    game_user_id: str, message_context: MessageContext
) -> None:
    await _space_enter(game_user_id, message_context)


async def _space_leave(game_user_id: str, message_context: MessageContext) -> None:
    services = current_game_services()
    feature = services.features.jiezhi
    try:
        result = await feature.leave(game_user_id, message_context.request_id)
    except JiezhiError as exc:
        await send_player_markdown(
            space_reply.failure_values(exc), exit_key="离开宗门-失败",
        )
        return
    except Exception:
        logger.exception("离开宗门空间失败，账号={}", game_user_id)
        await send_player_markdown(space_reply.failure_values(), exit_key="离开宗门-失败")
        return

    await send_player_markdown(
        {"地点": markdown_literal(result.place_name)}, exit_key="离开宗门-离开",
    )


@GameCommand.command(
    cmd=("离开宗门", "离宗"),
    metadata={
        "scope": "通用",
        "guard_rule": "自主空闲或休息且可行动",
        "space": "任意",
        "help": {
            "category": "宗门",
            "usage": ("离开宗门", "离宗"),
            "order": 38,
        
            "text": "回自己进入前的地表位置;不是退出宗门"},
    },
)
async def leave_sect_space(
    game_user_id: str, message_context: MessageContext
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
            "usage": ("加入宗门",),
            "order": 39,
        
            "text": "接受后自动进入本宗宗门广场;与[进入宗门]不同"},
    },
)
async def join_sect(
    game_user_id: str, message_context: MessageContext
) -> None:
    services = current_game_services()
    feature = services.features.zongmen
    space = services.features.jiezhi
    if not await space.can_join_sect_alone(game_user_id):
        await send_player_markdown({"原因": "请先退出队伍或宗门同行,再加入宗门."}, exit_key="加入宗门-失败")
        return
    try:
        result = await feature.accept(game_user_id, message_context.request_id)
    except (SectFailure, SectFeatureError) as exc:
        await send_player_markdown(
            {**reply.error_values(exc), "正在同行": False},
            exit_key="加入宗门-失败",
        )
        return
    try:
        entered = await space.enter(
            game_user_id, f"{message_context .request_id }:space"
        )
        view = await space.view(game_user_id)
    except JiezhiError:
        pass
    except Exception:
        logger.exception("加入宗门后的空间进入失败，账号={}", game_user_id)
    else:
        await send_player_markdown(
            {**space_reply.entered_values(entered), "已进入": True},
            exit_key="加入宗门-加入",
            calls=action_calls(space.actions()),
            use_exit_fallback=True,
        )
        await _send_plaza(space, view)
        return

    await send_player_markdown(
        {
            "宗门": markdown_literal(result.page.name or result.target_name),
            "已进入": False,
            "地点": "",
            "未进入人数": 0,
        },
        exit_key="加入宗门-加入",
    )


@GameCommand.command(
    cmd="退出宗门",
    metadata={
        "scope": "通用",
        "guard_rule": "自主空闲或休息且可行动",
        "space": "任意",
        "help": {
            "category": "宗门",
            "usage": ("退出宗门",),
            "order": 40,
        
            "text": "成员退出与离开本宗芥子空间同一事务提交;宗主须先转让或解散"},
    },
)
async def quit_sect(
    game_user_id: str, message_context: MessageContext
) -> None:
    feature = current_game_services().features.zongmen
    try:
        await feature.leave(game_user_id, message_context.request_id)
    except (SectFailure, SectFeatureError) as exc:
        await send_player_markdown(
            {**reply.error_values(exc), "处理失败": False}, exit_key="退出宗门-失败",
        )
        return
    except Exception:
        logger.exception("退出宗门事务失败，账号={}，请求={}", game_user_id, message_context.request_id)
        await send_player_markdown({"原因": "当前无法退出宗门,请稍后重试."}, exit_key="退出宗门-失败")
        return
    await send_player_markdown({}, exit_key="退出宗门-退出")


__all__ = []
