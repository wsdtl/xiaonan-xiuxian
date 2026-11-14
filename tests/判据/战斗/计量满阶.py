"""判据 战斗-175｜计量满阶

域：战斗 / 计量
规则来源：构筑计量到达武器声明的上限时，派发通用事件「构筑计量满阶」
判什么：从上限以下加到上限派发一次；停在上限再加不重复派发。
不判什么：不判具体武器兵势数值。
覆盖：game/core/combat/mechanics.py、game/core/character/service.py、data/战斗/定义/事件.json
反例：计量超过上限才派发，或每次加层都派发。
"""

import random

from game.core.combat.models import BattleContext, Fighter

COVERS = (
    "game/core/combat/mechanics.py",
    "game/core/character/service.py",
    "data/战斗/定义/事件.json",
)
ALWAYS = False


def _fighter(name: str) -> Fighter:
    return Fighter(
        id=name, name=name, side=0,
        attributes={"气血上限": 100.0}, health=100.0, spirit=100.0, soul=100.0,
    )


def test_counter_cap_emits_event_once(services) -> None:
    engine = services.core.combat._require_engine()
    actor = _fighter("满阶甲")
    target = _fighter("满阶乙")
    context = BattleContext(random.Random(1), actor, target, {}, engine=engine)

    calls = []
    original = engine._dispatch_event

    def capture(context, **kwargs):
        calls.append(kwargs)
        return original(context, **kwargs)

    engine._dispatch_event = capture
    try:
        effect = {
            "能力": "修改构筑计量",
            "计量": "测试档",
            "方式": "增加",
            "数值": 3,
            "最低值": 0,
            "最高值": 5,
            "目标": {"能力": "选择目标", "范围": "自身"},
        }
        assert engine._ability_modify_counter(context, actor, actor, effect, 1.0)
        assert not [call for call in calls if call.get("kind") == "构筑计量满阶"]
        assert engine._ability_modify_counter(context, actor, actor, effect, 1.0)
        hits = [call for call in calls if call.get("kind") == "构筑计量满阶"]
        assert len(hits) == 1, calls
        assert hits[0]["values"]["计量"] == "测试档"
        assert hits[0]["values"]["上限"] == 5
        engine._ability_modify_counter(context, actor, actor, effect, 1.0)
        hits = [call for call in calls if call.get("kind") == "构筑计量满阶"]
        assert len(hits) == 1, calls
    finally:
        engine._dispatch_event = original
