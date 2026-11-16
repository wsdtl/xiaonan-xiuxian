"""判据 战斗-179｜敌方武器快照

域：战斗
规则来源：敌方修士武器统一9级，四个器阶各随机一条器律，兵势使用独立载体
判什么：遍历全部敌人，核对修士武器等级、固定器阶、器律准入及兵势；实际战斗中兵势参与伤害。
不判什么：不判敌方整体难度；灵兽不凭空取得修士武器。
覆盖：见 COVERS。
反例：敌方持有同编号武器却漏兵势，或孔位/器律仍按敌人等级混用。
"""

import asyncio
from collections import Counter
from dataclasses import replace
import random

from game.core.combat import CombatantSpec, CombatRequest

COVERS = ("game/core/enemy/", "game/core/combat/", "data/角色/规则/主体/敌方修士.json", "data/物品/内容/武器/")
ALWAYS = False


def test_every_enemy_weapon_snapshot(services, data_service):
    seen = set()
    for eid, raw in data_service.entities("敌人").items():
        enemy = services.core.enemy._instance(eid, random.Random(9), instance_id=f"weapon:{eid}")
        spec = enemy.combatant
        if raw["角色规则"] != "敌方修士":
            assert spec.momentum is None
            assert spec.loadout.weapon is None
            continue
        template = data_service.entity("构筑", raw["构筑"])
        slot = spec.loadout.weapon
        assert slot.content_id == template["武器"]
        assert slot.level == 9
        assert slot.grade == "后天灵宝"
        stage = services.core.forging.stage_by_name(slot.grade)
        assert len(spec.loadout.laws) == stage.open_law_slots == 4
        stages = Counter(data_service.entity("器律", law.content_id)["器阶"] for law in spec.loadout.laws)
        assert stages == {"灵器": 1, "法器": 1, "法宝": 1, "后天灵宝": 1}
        assert all(services.core.forging.law_allowed_stage(slot.grade, name) for name in stages)
        assert len({law.content_id for law in spec.loadout.laws}) == 4
        assert spec.momentum is not None
        assert spec.momentum.source == slot.content_id
        assert not spec.prepared_statuses
        assert len([ref for ref in spec.build if ref.section == "器律"]) == 4
        seen.add(slot.content_id)
        # 战败掉落是新实例模板，不是参战武器的9级/器律拷贝。
        assert len(enemy.reward.weapon_drops) == 1
        assert enemy.reward.weapon_drops[0].weapon_level == 1
    assert seen == set(data_service.entities("武器"))


def test_laws_are_seeded_and_vary_by_encounter(services):
    def snapshot(seed):
        return services.core.enemy._instance("300195", random.Random(seed), instance_id="seeded-enemy")
    assert snapshot(9) == snapshot(9)
    signatures = {tuple(law.content_id for law in snapshot(seed).combatant.loadout.laws)
                  for seed in range(10)}
    assert len(signatures) > 1


def test_enemy_momentum_executes_in_real_combat(services):
    spec = services.core.enemy._instance("300195", random.Random(9), instance_id="enemy-momentum").combatant
    dummy = CombatantSpec(id="enemy-momentum-target", name="靶", attributes={
        "力量": 0, "气血上限": 1e9, "血气上限": 1e9,
        "神魂上限": 1e9, "精神上限": 1000, "速度": 1,
    }, health=1e9, soul=1e9)
    async def run(value):
        return await services.core.combat.execute(CombatRequest((value,), (dummy,), seed=9, action_limit=24))
    active = asyncio.run(run(spec))
    plain = asyncio.run(run(replace(spec, momentum=None)))
    assert active.right.health < plain.right.health
    assert not any(s.name.startswith("兵势·") for s in active.left.statuses)
