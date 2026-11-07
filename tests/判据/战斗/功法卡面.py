"""判据 战斗-135｜功法卡面

域：战斗
规则来源：330 个功法卡面必须显示主动/应对，不泄漏响应字段
判什么：每个功法都能渲染，带主动/应对标记，不出现响应ID/响应方式。
不判什么：不判具体数值与文案节奏。
覆盖：game/core/combat/card_text.py、data/战斗/内容/功法/。
反例：功法卡面把响应ID直接印出来。
"""
from game.core.combat.card_text import CardText

COVERS = ("game/core/combat/card_text.py", "data/战斗/内容/功法/")
ALWAYS = False


def test_all_gongfa_render_without_internal_response_fields(data_service) -> None:
    entities = data_service.entities("功法")
    assert len(entities) == 330
    for content_id, entity in entities.items():
        body = "\n".join(CardText(entity).body())
        assert "主动：" in body or "应对：" in body, content_id
        assert "响应ID" not in body, content_id
        assert "响应方式" not in body, content_id
