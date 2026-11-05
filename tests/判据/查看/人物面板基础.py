"""判据 查看-102｜人物面板基础

域：查看
规则来源：人物模板只展示六项基础数据，不展示派生攻击/神识/连击
判什么：面板有基础属性段与六项基础名，没有最终属性或其他派生属性段。
不判什么：不判排版与数值。
覆盖：见 COVERS。
反例：连击伤害、攻击、神识等派生值重新进入人物模板。
"""

import asyncio

from game.core.character.contracts import CharacterCreateCommand
from game.cmd.character_overview import overview
from message.renderers.plain_text import render_plain_text

COVERS = ("game/cmd/character_overview.py", "game/features/chakan_juese/")
ALWAYS = False


def test_overview_shows_base_attributes_only(services) -> None:
    game_user_id = "overview-base"
    asyncio.run(
        services.core.character.create(
            CharacterCreateCommand(
                game_user_id, "create-overview", "面板甲", "男", (15, 17), ""
            )
        )
    )
    result = asyncio.run(services.features.chakan_juese.inspect(game_user_id))
    text = render_plain_text(overview(result, "米").document)
    assert "基础属性" in text
    for name in ("力量", "气血上限", "神魂上限", "精神上限", "防御", "速度"):
        assert name in text, name
    assert "最终属性" not in text
    assert "连击伤害" not in text
    assert "攻击" not in text
    assert "神识" not in text
