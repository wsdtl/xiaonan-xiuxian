"""判据 战斗-122｜伤害文案

域：战斗
规则来源：攻击系数/神识系数必须渲染成玩家能读的倍率，不能写成0伤害
判什么：直拳显示0.55倍攻击；勾拳显示0.8倍攻击并写明无视防御。
不判什么：不判实际伤害与战斗结果。
覆盖：game/core/combat/card_text.py、data/战斗/内容/功法/600001-咸鱼之道/。
反例：卡面写成「造成0的伤害」。
"""

from game.core.combat.card_text import CardText

COVERS = ("game/core/combat/card_text.py", "data/战斗/内容/功法/600001-咸鱼之道/")
ALWAYS = False


def test_axian_damage_text_uses_coefficient(data_service) -> None:
    straight = "\n".join(CardText(data_service.entity("功法", "400101")).body())
    assert "0.75倍攻击的血气伤害" in straight, straight
    assert "0.5倍神识的神魂伤害" in straight, straight
    assert "造成0的伤害" not in straight, straight
    hook = "\n".join(CardText(data_service.entity("功法", "400104")).body())
    assert "0.45倍攻击的血气伤害" in hook, hook
    assert "0.35倍神识的神魂伤害" in hook, hook
    assert "无视防御" in hook, hook
