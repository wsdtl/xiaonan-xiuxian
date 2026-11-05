"""判据 查看-101｜纳戒武器

域：查看
规则来源：武器实例应作为普通物品出现在纳戒分类
判什么：人物已有初始武器时，纳戒出现“武器”大类与可翻页条目。
不判什么：不判具体排版。
覆盖：见 COVERS。
反例：武器只存在于人物状态，纳戒完全看不到。
"""

import asyncio

from game.core.character.contracts import CharacterCreateCommand

COVERS = ("game/features/najie/", "game/cmd/查看与工具/纳戒/")
ALWAYS = False


def test_najie_lists_weapon(services) -> None:
    game_user_id = "najie-weapon"
    asyncio.run(
        services.core.character.create(
            CharacterCreateCommand(
                game_user_id, "create-najie", "纳戒甲", "男", (15, 17), ""
            )
        )
    )
    home = asyncio.run(services.features.najie.home(game_user_id))
    assert "武器" in {category.name for category in home.categories}
    page = asyncio.run(services.features.najie.page(game_user_id, "武器", "武器", 1))
    assert len(page.entries) == 1
    assert page.entries[0].name == "赤手空拳"
    assert page.entries[0].equipped_slots == ("装备",)
    assert page.entries[0].stage == "凡器"
    assert page.entries[0].level == 1
    assert page.entries[0].instance_id
    asset = asyncio.run(services.core.asset.snapshot(game_user_id))
    assert "武器" in {category.name for category in asset.categories}
    weapon_entries = tuple(entry for entry in asset.entries if entry.category == "武器")
    assert len(weapon_entries) == 1
    assert weapon_entries[0].instance_key == page.entries[0].instance_id
    assert weapon_entries[0].level == 1
    assert weapon_entries[0].stage == "凡器"
