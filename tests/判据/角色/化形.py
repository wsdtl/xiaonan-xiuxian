"""判据 角色-109｜化形

域：角色
规则来源：太素坊化形可从种族登记表切换 55 个种族，消耗万化易形丹
判什么：人族人物在太素坊吃丹化为妖族，种族真实改变。
不判什么：不判丹药价格与动画。
覆盖：见 COVERS。
反例：种族只能初始选择，化形只能看不能改。
"""
import asyncio

from game.core.asset import InventoryAdjustment
from game.core.character.contracts import CharacterCreateCommand
from game.core.database import TransactionCommand

COVERS = ("game/features/fanben/", "data/世界/内容/地点/特殊地点/太素坊/")
ALWAYS = False


def test_fanben_changes_race(services) -> None:
    user_id = "fanben-race"
    asyncio.run(
        services.core.character.create(
            CharacterCreateCommand(user_id, "create-fanben", "化形甲", "男", (60, 52), "")
        )
    )
    grant = asyncio.run(
        services.core.asset.plan_inventory_changes(
            user_id, (InventoryAdjustment("160005", "01", 1),)
        )
    )
    asyncio.run(
        services.core.database.commit(
            TransactionCommand(user_id, "grant-fanben", "测试赠丹", grant.operations, {})
        )
    )
    result = asyncio.run(
        services.features.fanben.change(user_id, "change-fanben", "妖族")
    )
    assert result.race_after == "妖族"
    profile = asyncio.run(services.core.character.profile(user_id))
    assert profile.race == "妖族"
