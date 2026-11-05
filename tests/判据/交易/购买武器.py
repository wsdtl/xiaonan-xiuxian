"""判据 交易-102｜购买武器

域：交易
规则来源：商店最低阶武器不是普通堆叠物品，购买时生成独立武器实例
判什么：真实走到丹泉苑商店购买赤手空拳，得到第二把独立 uid。
不判什么：不判价格平衡。
覆盖：见 COVERS。
反例：购买后只增加计数器，人物武器实例没有增加。
"""

import asyncio

from game.core.character.contracts import CharacterCreateCommand
from game.core.database import TransactionCommand
from game.core.trade.contracts import TradePurchaseCommand

COVERS = ("game/core/trade/", "data/世界/内容/设施/", "game/core/character/")
ALWAYS = False


def test_buy_weapon_creates_instance(services) -> None:
    game_user_id = "trade-weapon"
    asyncio.run(
        services.core.character.create(
            CharacterCreateCommand(
                game_user_id, "create-trade", "商店甲", "男", (60, 30), ""
            )
        )
    )
    grant = asyncio.run(
        services.core.asset.plan_spirit_stone_change(game_user_id, 2000)
    )
    asyncio.run(
        services.core.database.commit(
            TransactionCommand(
                game_user_id, "grant-trade", "测试赠石", grant.operations, {}
            )
        )
    )
    result = asyncio.run(
        services.core.trade.purchase(
            TradePurchaseCommand(game_user_id, "buy-trade", "赤手空拳", "01")
        )
    )
    assert result.product.category == "武器"
    assert result.delivery_after == 2
    profile = asyncio.run(services.core.character.profile(game_user_id))
    assert len(profile.weapons) == 2
    assert len({value.uid for value in profile.weapons}) == 2
