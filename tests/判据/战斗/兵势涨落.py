"""判据 战斗-182｜兵势涨落

域：战斗 / 武器
规则来源：每把武器自身行动开始扣除兵势掉层，最低零、最高九。
判什么：55 把正式武器的真实行动开始监听，低于掉层数时仍扣到零。
不判什么：不改各武器的背景触发条件与强度。
覆盖：见 COVERS。
反例：兵势1阶遇到掉2阶，通用支付不足失败，反而保住1阶。
"""
from dataclasses import replace

from game.core.combat import CombatantSpec
from game.core.combat.service import prepare_weapon_momentum

COVERS = ("game/core/combat/service.py", "data/物品/内容/武器/")
ALWAYS = False


def test_every_weapon_decay_clamps_to_zero(services, data_service, monkeypatch):
    combat = services.core.combat
    engine = combat._require_engine()
    original = type(engine)._execute_mechanism
    observed = []
    current = {}

    def observe(self, context, source, target, node, multiplier, **kwargs):
        decay = (context.current_ability == current["name"]
                 and node.get("能力") == "修改构筑计量"
                 and node.get("方式") == "减少"
                 and node.get("数值") == current["decay"])
        if decay:
            key = (source.id, context.current_build_instance, str(node["计量"]))
            context.ability_counters[key] = 1
        result = original(self, context, source, target, node, multiplier, **kwargs)
        if decay:
            observed.append((current["id"], context.ability_counters[key]))
        return result

    monkeypatch.setattr(type(engine), "_execute_mechanism", observe)
    plain = CombatantSpec(id="momentum-decay", name="兵势涨落核对", attributes={
        "力量": 0, "气血上限": 1e7, "血气上限": 1e7,
        "神魂上限": 1e7, "精神上限": 10000, "速度": 100,
    }, health=1e7, soul=1e7, spirit=10000)
    target = replace(plain, id="momentum-target", attributes={**plain.attributes, "速度": 1})
    for cid, weapon in data_service.entities("武器").items():
        momentum = prepare_weapon_momentum(weapon["兵势"], cid, weapon["名称"])
        current.update(id=cid, name=momentum.name, decay=weapon["兵势"]["掉层"])
        engine.simulate_teams(left=(combat._runtime_snapshot(replace(plain, momentum=momentum)),),
            right=(combat._runtime_snapshot(target),), medicine_definitions={},
            medicine_selection_strategy="", seed=9, action_limit=1)
    assert len(observed) == 55
    assert all(value == 0 for _, value in observed), observed
