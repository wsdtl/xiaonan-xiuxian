"""判据 战斗-138｜战丹卡面

域：战斗
规则来源：战丹卡面必须写明战前生效、绝境触发与效果，不泄漏链内响应字段
判什么：64 颗战丹都能渲染，含战前生效，不含响应ID/响应方式。
不判什么：不判数值平衡与每颗文案风格。
覆盖：game/core/combat/card_text.py、data/物品/内容/丹药/战丹/。
反例：战丹卡面只有一句说明，没有触发条件。
"""
from game.core.combat.card_text import CardText

COVERS = ("game/core/combat/card_text.py", "data/物品/内容/丹药/战丹/")
ALWAYS = False


def test_war_pills_render_without_response_fields(data_service) -> None:
    entities = {
        key: value
        for key, value in data_service.entities("丹药").items()
        if str(value.get("编号", "")).startswith("120")
    }
    assert len(entities) == 64
    for content_id, entity in entities.items():
        body = "\n".join(CardText(entity).body())
        assert "战前生效：" in body, content_id
        assert "响应ID" not in body, content_id
        assert "响应方式" not in body, content_id
