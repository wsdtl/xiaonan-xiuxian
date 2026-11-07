"""判据 灵兽-101｜血脉DNA

域：灵兽
规则来源：灵兽实例化随机 DNA、物种攻魂系数
判什么：灵兽实例有 12 位 DNA，性别由最后一组奇偶决定，攻魂系数存在。
不判什么：不判具体血脉命中。
覆盖：见 COVERS。
反例：灵兽没有 DNA，或性别与 DNA 不一致。
"""
import random

COVERS = ("game/core/enemy/", "game/core/companion/", "data/世界/内容/敌人/")
ALWAYS = False


def test_beast_dna_and_ratio(services) -> None:
    instance = services.core.enemy._instance(
        "300069", random.Random(7), instance_id="beast-dna"
    )
    combatant = instance.combatant
    assert len(combatant.dna) == 12 and combatant.dna.isdigit()
    assert (int(combatant.dna[-2:]) % 2 == 1) == (combatant.gender == "男")
    assert combatant.attack_ratio > 0
    assert combatant.soul_ratio >= 0
