"""判据 战斗-123｜应对文案

域：战斗
规则来源：卡面用“应对/触发/每回合限1次/整场最多发动1次”，不显示引擎词
判什么：翻浪勾拳用应对段和触发段；真意用每回合/整场限制；不出现应式（二速）、根链、此支路。
不判什么：不判触发频率与数值。
覆盖：game/core/combat/card_text.py、data/战斗/内容/功法/600001-咸鱼之道/、data/战斗/内容/真意/600001-咸鱼之道/。
反例：卡面继续出现应式（二速）、此支路每条根链。
"""

from game.core.combat.card_text import CardText

COVERS = (
    "game/core/combat/card_text.py",
    "data/战斗/内容/功法/600001-咸鱼之道/",
    "data/战斗/内容/真意/600001-咸鱼之道/",
)
ALWAYS = False


def test_reactive_and_intent_copy_terms(data_service) -> None:
    hook = "\n".join(CardText(data_service.entity("功法", "400104")).body())
    assert "应对：" in hook, hook
    assert "触发：" in hook, hook
    assert "每回合限1次" in hook, hook
    assert "冷却7回合" in hook, hook
    assert "应式" not in hook, hook
    assert "根链" not in hook, hook
    assert "此支路" not in hook, hook
    assert "响应：事件结算时" in hook, hook
    assert "响应顺序41004" in hook, hook
    assert "应对链：不并入当前链" in hook, hook

    active = "\n".join(CardText(data_service.entity("功法", "400101")).body())
    assert "响应顺序10000" in active, active

    first = "\n".join(CardText(data_service.entity("真意", "410101")).body())
    assert "整场最多发动1次" in first, first
    assert "每回合" not in first, first
    assert "响应：事件结算时" in first, first
    assert "应式：加入当前链尾" in first, first
