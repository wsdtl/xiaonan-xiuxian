"""血脉命令（主命令「血脉」，子命令写在参数里）。"""

from __future__ import annotations

from launch import logger
from launch.adapter import MessageContext

from plugins.xiuxian.game.app import current_game_services
from plugins.xiuxian.game.features.xuemai import XuemaiError

from ...command import GameCommand
from . import input
from ...message_dispatch import send_player_markdown
from message.md_templates import markdown_literal

_SUBCOMMANDS = ("族谱",)


@GameCommand.command(
    cmd="血脉",
    metadata={
        "scope": "通用",
        "guard_rule": "空闲或活动中",
        "help": {
            "category": "修行",
            "usage": ("血脉 族谱", "血脉 族谱 名字或编号"),
            "order": 30,
        
            "text": "只读族谱,不改动任何记录"},
    },
)
async def xuemai(game_user_id: str, message: str) -> None:
    services = current_game_services()
    feature = services.features.xuemai
    param = input.parse(message)
    if param.subcommand not in _SUBCOMMANDS:
        await send_player_markdown({}, exit_key="血脉-格式错误")
        return
    try:
        view = await feature.genealogy(game_user_id, param.query)
    except XuemaiError as exc:
        if not exc.reason:
            logger.exception("族谱查询失败: 用户 {}", game_user_id)
        from plugins.xiuxian.game.features.xuemai.failures import BloodlineFailure, SuccessionUnknown

        failure = exc if isinstance(exc, BloodlineFailure) else SuccessionUnknown()
        await send_player_markdown(
            {"原因": failure.text()},
            exit_key="血脉-失败",
        )
        return
    await send_player_markdown(
        {
            "当前壳": markdown_literal(view.self_code),
            "代次": view.generation,
            "查询": markdown_literal(param.query),
            "族谱列表": [
                {
                    "族谱名": markdown_literal(entry.blood_name),
                    "玩家名": markdown_literal(entry.player_name or entry.blood_name),
                    "性别": markdown_literal(entry.sex),
                    "基因": markdown_literal(entry.dna),
                    "已传位": entry.retired,
                }
                for entry in view.entries
            ],
        },
        exit_key="血脉-页面",
    )


@GameCommand.command(
    cmd=("传位",),
    metadata={
        "scope": "通用",
        "guard_rule": "自主空闲或休息且可行动",
        "help": {
            "category": "修行",
            "usage": ("传位 新生儿编号", "传位 新生儿名字"),
            "order": 31,
        
            "text": "旧壳记入族谱并标已传位;境界等级属性构筑纳戒都不变,血脉按新生儿 DNA 重算"},
    },
)
async def succession(game_user_id: str, message: str, message_context: MessageContext) -> None:
    services = current_game_services()
    feature = services.features.xuemai
    child = str(message or "").strip()
    if not child:
        await send_player_markdown({}, exit_key="传位-格式错误")
        return
    try:
        result = await feature.succession(game_user_id, child, message_context.request_id)
    except XuemaiError as exc:
        from plugins.xiuxian.game.features.xuemai.failures import BloodlineFailure, SuccessionUnknown

        failure = exc if isinstance(exc, BloodlineFailure) else SuccessionUnknown()
        if isinstance(failure, SuccessionUnknown):
            logger.exception("传位失败: 用户 {} 请求 {}", game_user_id, message_context.request_id)
        await send_player_markdown(
            {"原因": failure.text()},
            exit_key="传位-失败",
        )
        return
    await send_player_markdown(
        {
            "旧壳": markdown_literal(result.retired_name),
            "新壳": markdown_literal(result.new_name),
            "代次": result.generation,
            "血脉": [markdown_literal(name) for name in result.bloodlines],
        },
        exit_key="传位-成功",
    )
