"""天道回收的武器列表、预览与确认命令。"""

from __future__ import annotations

from collections.abc import Mapping

from launch.adapter import MessageContext
from message.md_templates import markdown_literal
from plugins.xiuxian.game.app import current_game_services
from plugins.xiuxian.game.features.tiandao_huishou import WeaponRecycleError

from ...command import GameCommand
from ...message_dispatch import send_player_markdown

_LEVEL_DIGITS = "零一二三四五六七八九"


@GameCommand.command(
    cmd="武器回收",
    metadata={
        "scope": "通用",
        "guard_rule": "已创建",
        "help": {
            "category": "行动",
            "usage": ("武器回收", "武器回收 武器实例ID"),
            "text": "查看可回收的武器,或预览指定武器的回收结果.",
        },
    },
)
async def weapon_recycle(game_user_id: str, message: str) -> None:
    feature = current_game_services().features.tiandao_huishou
    token = message.strip()
    try:
        if not token or (token.startswith("第") and token.endswith("页")):
            number = token[1:-1] if token else "1"
            if not number.isascii() or not number.isdecimal() or len(number) > 19:
                raise WeaponRecycleError("请填写有效页码.")
            page = int(number)
            pages, entries = await feature.weapon_page(game_user_id, page)
            await send_player_markdown({
                "武器": [
                    {
                        "名称": markdown_literal(entry.name),
                        "器阶": markdown_literal(entry.stage),
                        "阶数": _level_text(entry.level),
                        "已装备": bool(entry.equipped_slots),
                        "实例": entry.instance_key,
                    }
                    for entry in entries
                ],
                "上页": page - 1 if page > 1 else 0,
                "下页": page + 1 if page < pages else 0,
            }, exit_key="武器回收-列表")
        else:
            offer = await feature.weapon_recycle_preview(game_user_id, token)
            await send_player_markdown(_receipt_values(offer), exit_key="武器回收-预览")
    except WeaponRecycleError as exc:
        await _send_failure(exc)


@GameCommand.command(
    cmd="确认回收",
    metadata={
        "scope": "通用",
        "guard_rule": "已创建",
        "help": {
            "category": "行动",
            "usage": ("确认回收 确认码",),
            "text": "按预览结果确认回收一把武器.",
        },
    },
)
async def confirm_weapon_recycle(game_user_id: str, message: str, message_context: MessageContext) -> None:
    feature = current_game_services().features.tiandao_huishou
    try:
        result = await feature.weapon_recycle_confirm(game_user_id, message_context.request_id, message.strip())
    except WeaponRecycleError as exc:
        await _send_failure(exc)
        return
    await send_player_markdown(_receipt_values(result), exit_key="武器回收-成功")


def _level_text(level: int) -> str:
    return _LEVEL_DIGITS[level] if 0 < level < len(_LEVEL_DIGITS) else str(level)


def _receipt_values(receipt: Mapping[str, object]) -> dict[str, object]:
    return {
        "名称": markdown_literal(str(receipt["名称"])),
        "器阶": markdown_literal(str(receipt["器阶"])),
        "阶数": _level_text(receipt["等级"]),
        "经验": receipt.get("经验", 0),
        "器律": [{"名称": markdown_literal(str(name))} for name in receipt.get("器律", ())],
        "替补名称": markdown_literal(str(receipt["替补名称"])),
        "灵石": receipt["灵石"],
        "确认码": receipt["确认码"],
        "有效秒数": receipt.get("有效秒数", 0),
    }


async def _send_failure(error: WeaponRecycleError) -> None:
    await send_player_markdown({"原因": markdown_literal(str(error))}, exit_key="武器回收-失败")


__all__ = []
