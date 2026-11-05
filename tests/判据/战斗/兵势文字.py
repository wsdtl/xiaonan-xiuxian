"""判据 战斗-119｜兵势文字名

域：战斗
规则来源：兵势档是武器的内部纯计量，不应把内部键写进卡面正文
判什么：兵势档·武器名 统一显示为「兵势」，其他计量保持原名。
不判什么：不判兵势数值与触发概率。
覆盖：game/core/combat/card_text.py、data/物品/内容/武器/。
反例：卡面出现 [兵势档·赤手空拳]。
"""

from game.core.combat.card_text import CardText

COVERS = ("game/core/combat/card_text.py", "data/物品/内容/武器/")
ALWAYS = False


def test_bingshi_counter_display(data_service) -> None:
    renderer = CardText({})
    assert renderer._counter_display("兵势档") == "兵势"
    assert renderer._counter_display("兵势档·赤手空拳") == "兵势"
    assert renderer._counter_display("兵势档·青锋剑") == "兵势"
    assert renderer._counter_display("裂岳锋痕") == "裂岳锋痕"
    for category in ("功法", "真意"):
        for content_id, value in data_service.entities(category).items():
            assert "兵势档" not in repr(value), f"{category} {content_id}"
