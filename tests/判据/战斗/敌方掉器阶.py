"""判据 战斗-106｜敌方掉器阶

域：战斗
规则来源：敌方修士掉构筑武器，等级 1，器阶按敌人阶级加权抽取
判什么：同一敌人的掉落实例器阶不唯一，且都在正式器阶表内，等级恒为 1。
不判什么：不判各器阶概率是否精确等于权重。
覆盖：见 COVERS。
反例：所有敌人永远掉凡器，或掉落等级跟随敌人等级。
"""
import random

COVERS = ("game/core/enemy/", "data/世界/内容/敌人/")
ALWAYS = False


def test_enemy_weapon_drop_stages(services) -> None:
    stages = []
    for seed in range(100):
        instance = services.core.enemy._instance(
            "300194", random.Random(seed), instance_id=f"drop-{seed}"
        )
        for drop in instance.reward.weapon_drops:
            stages.append(drop.weapon_stage)
            assert drop.weapon_level == 1
            assert drop.weapon_id.startswith("71")
    known = {stage.name for stage in services.core.forging.stages()}
    assert stages
    assert set(stages) <= known
    assert len(set(stages)) >= 2
