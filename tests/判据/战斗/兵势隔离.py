"""判据 战斗-178｜兵势隔离

域：战斗
规则来源：兵势独立于普通状态，不能被状态能力选中，监听来源独立
判什么：真实武器兵势不受移除、复制、转移影响，同一能力仍能操作普通状态。
不判什么：不判各武器数值强度。
覆盖：见 COVERS。
反例：兵势冒充受保护状态，或为保护兵势把全部状态操作关闭。
"""

import asyncio
import uuid
from dataclasses import replace

import pytest

from game.core.character.contracts import CharacterCreateCommand
from game.core.combat import CombatantSpec, CombatRequest, CombatStatusSpec
from game.core.combat.mechanics import _ListenerSink

COVERS = ("game/core/combat/", "game/core/character/", "data/战斗/规则/时序.json")
ALWAYS = False


@pytest.mark.parametrize("ability", ("移除状态", "复制状态", "转移状态", "修改状态层数"))
def test_status_abilities_cannot_select_momentum(services, monkeypatch, ability):
    uid = f"isolation-{uuid.uuid4().hex}"
    asyncio.run(services.core.character.create(
        CharacterCreateCommand(uid, f"create-{uid}", f"核对{ability}", "男", (15, 17), "")
    ))
    spec = asyncio.run(services.core.character.combatant(uid))
    momentum = spec.momentum
    assert momentum is not None
    seen = []
    original_add = _ListenerSink.add

    def inspect(sink, owner, listener_id, node, **kwargs):
        if kwargs.get("source_ability") == momentum.name:
            assert kwargs["source_category"] == "兵势"
            assert owner.momentum is not None
            assert not any(s.name == momentum.name for s in owner.statuses)
            seen.append(listener_id)
        return original_add(sink, owner, listener_id, node, **kwargs)

    monkeypatch.setattr(_ListenerSink, "add", inspect)
    effects = [{
        "能力": ability,
        "状态": {"能力": "选择状态", "名称": name,
                 "目标": {"能力": "选择目标", "范围": "自身"}},
        "接收目标": {"能力": "选择目标", "范围": "敌方"},
        "方式": "增加", "层数": 1,
    } for name in (momentum.name, "普通对照")]
    operator = CombatStatusSpec(
        name="核对操作", category="增益", remaining_actions=999,
        duration_unit="状态承受者行动", listeners=tuple({
            "能力": "监听事件", "事件": "行动开始", "观察角色": "行动者",
            "阵营关系": "自身", "每场战斗最多触发": 1, "效果": [effect],
        } for effect in effects),
    )
    ordinary = CombatStatusSpec(
        name="普通对照", category="增益", remaining_actions=999,
        duration_unit="状态承受者行动", maximum_stacks=3,
    )
    dummy = CombatantSpec(
        id="isolation-target", name="靶", attributes={
            "力量": 0, "气血上限": 1000000000, "神魂上限": 1000000000,
            "精神上限": 1000, "速度": 1,
        }, health=1000000000, soul=1000000000,
    )
    result = asyncio.run(services.core.combat.execute(CombatRequest(
        (replace(spec, prepared_statuses=(ordinary, operator)),), (dummy,),
        seed=9, action_limit=4,
    )))
    assert seen
    assert not any(s.name == momentum.name for fighter in (*result.left_results, *result.right_results) for s in fighter.statuses)
    left = [s for s in result.left_results[0].statuses if s.name == ordinary.name]
    right = [s for s in result.right_results[0].statuses if s.name == ordinary.name]
    if ability == "移除状态":
        assert not left and not right
    elif ability == "复制状态":
        assert left and right
    elif ability == "转移状态":
        assert not left and right
    else:
        assert left and left[0].stacks == 2
