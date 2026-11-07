"""判据 战斗-140｜器律卡面

域：战斗
规则来源：器律链外常驻，卡面不写事件响应顺序
判什么：64 个器律都能渲染，不出现“响应：”和“响应顺序”。
不判什么：不判文案风格与数值强度。
覆盖：game/core/combat/card_text.py、data/物品/内容/器律/。
反例：器律卡面写“响应：事件结算时”。
"""
from game.core.combat.card_text import CardText

COVERS = ("game/core/combat/card_text.py", "data/物品/内容/器律/")
ALWAYS = False


def test_law_cards_do_not_show_response(data_service) -> None:
    entities = data_service.entities("器律")
    assert len(entities) == 64
    for content_id, entity in entities.items():
        body = "\n".join(CardText(entity).body())
        assert "响应：" not in body, content_id
        assert "响应顺序" not in body, content_id
