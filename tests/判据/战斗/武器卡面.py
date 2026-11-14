"""判据 战斗-176｜武器卡面

域：战斗 / 武器
规则来源：玩家要能查看武器的攻魂、六项与兵势九阶，而不是只看到名称和器阶
判什么：55 把武器都能渲染；已设计武器写出攻魂、六项、兵势与各阶效果；不出现内部计量键或未支持项。
不判什么：不判具体数值平衡。
覆盖：game/core/item_catalog/weapon_text.py、data/物品/内容/武器/
反例：武器卡面只剩名称，玩家不知道兵势怎么涨、各阶给什么。
"""

import asyncio

from game.core.item_catalog.weapon_text import weapon_card

COVERS = (
    "game/core/item_catalog/weapon_text.py",
    "game/features/chakan_wupin/",
    "data/物品/内容/武器/",
)
ALWAYS = False


def test_all_weapons_render(data_service) -> None:
    weapons = data_service.entities("武器")
    assert len(weapons) == 55
    for content_id, entity in weapons.items():
        lines = weapon_card(entity)
        body = "\n".join(lines)
        assert lines and str(entity.get("名称")) == lines[0], content_id
        assert "兵势档·" not in body, content_id
        assert "未支持" not in body, content_id
        if entity.get("占位"):
            continue
        assert "攻魂：" in body, content_id
        assert "六项：" in body, content_id
        assert "兵势（" in body, content_id
        assert "阶：" in body, content_id


def test_weapon_names_resolve_in_view(services, data_service) -> None:
    """查看 武器名称 要能查到武器，并把兵势正文带出来；不能只认编号。"""

    feature = services.features.chakan_wupin
    for content_id, entity in data_service.entities("武器").items():
        if entity.get("占位"):
            continue
        result = asyncio.run(feature.inspect(str(entity["名称"])))
        assert result.detail is not None, (content_id, entity["名称"])
        assert (result.detail.section, result.detail.item_id) == ("武器", content_id)
        assert any("兵势" in line for line in result.rendered), content_id
