"""地点专属交易命令。"""

from __future__ import annotations

from plugins.xiuxian.game.app import current_game_services
from plugins.xiuxian.game.core.location import LocationMissingError
from plugins.xiuxian.game.features.jiaoyi import CategoryMissing, PurchaseSyntax, TradeError, TradePurchaseCommand

from plugins.xiuxian.game.features.presentation import parse_item_and_grade

from ...command import GameCommand
from .md_reply import (
    failure_values,
    overview_actions,
    overview_values,
    page_actions,
    page_values,
    purchased_values,
)
from .site import router
from ...message_dispatch import send_player_markdown
from launch.adapter import MessageContext


@GameCommand.command(
    cmd=("当地商城", "本地商城"),
    metadata={
        "scope": "专属",
        "guard_rule": "空闲或活动中",
        "help": {
            "category": "行动",
            "usage": (
                "当地商城",
                "本地商城",
                "当地商城 类别",
                "当地商城 类别 页码",
            ),
            "order": 55,
        
            "text": "只读查询,不消耗灵石"},
    },
)
async def inspect_trade(game_user_id: str, message: str) -> None:
    feature = current_game_services().features.jiaoyi
    try:
        entry = await feature.enter_query(game_user_id, message)
    except LocationMissingError:
        await send_player_markdown({}, exit_key="存档-位置缺失")
        return
    except TradeError as exc:
        actions = ()
        if isinstance(exc, CategoryMissing):
            try:
                overview = await feature.overview(game_user_id)
            except LocationMissingError:
                await send_player_markdown({}, exit_key="存档-位置缺失")
                return
            except TradeError as current_error:
                exc = current_error
            else:
                actions = overview_actions(overview)
        await send_player_markdown(
            failure_values(exc),
            exit_key="当地商城-失败",
            actions=actions,
        )
        return
    if entry.kind == "overview" and entry.overview is not None:
        await send_player_markdown(
            overview_values(entry.overview),
            exit_key="当地商城-总览",
            actions=overview_actions(entry.overview),
        )
    elif entry.kind == "page" and entry.page is not None:
        await send_player_markdown(
            page_values(entry.page),
            exit_key="当地商城-页面",
            actions=page_actions(entry.page),
        )


@GameCommand.command(
    cmd="购买",
    metadata={
        "scope": "专属",
        "guard_rule": "自主空闲或休息且可行动",
        "space": "地表",
        "help": {
            "category": "行动",
            "usage": ("购买 01710001", "购买 01710001 3", "购买 <品级><物品> [数量]"),
            "order": 56,
        
            "text": "扣除灵石,把商品存入对应资产;单次最多买 50 个"},
    },
)
async def purchase_trade(
    game_user_id: str, message: str, message_context: MessageContext
) -> None:
    feature = current_game_services().features.jiaoyi
    try:
        # 统一语法：<品级><物品> [数量]。
        parsed = parse_item_and_grade(str(message or "").split())
        item, grade, quantity = parsed.item, parsed.grade, parsed.quantity
    except ValueError:
        await send_player_markdown(
            failure_values(PurchaseSyntax(), purchase=True),
            exit_key="购买-失败",
        )
        return
    try:
        value = await feature.purchase(
            TradePurchaseCommand(
                game_user_id=game_user_id,
                request_id=message_context.request_id,
                identifier=item,
                grade_id=grade,
                quantity=quantity,
            )
        )
        await send_player_markdown(
            purchased_values(value),
            exit_key="购买-成功",
        )
    except LocationMissingError:
        await send_player_markdown({}, exit_key="存档-位置缺失")
    except TradeError as exc:
        await send_player_markdown(
            failure_values(exc, purchase=True),
            exit_key="购买-失败",
        )


__all__ = ["router"]
