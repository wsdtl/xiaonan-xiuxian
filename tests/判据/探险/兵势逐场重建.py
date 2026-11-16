"""判据 探险-103｜兵势逐场重建

域：探险
规则来源：兵势每场从零起，跨场保留武器定义，不继承本场计量
判什么：真实六场探险每场都有独立兵势，首次读写计量前为空。
不判什么：不判随机遭遇强度，控制双方数值保证六场可观测。
覆盖：见 COVERS。
反例：首场后清除战前状态导致后五场丢失兵势，或沿用前场计量。
"""

import asyncio
from dataclasses import replace

from game.core.character.contracts import CharacterCreateCommand
from game.core.exploration.contracts import ExplorationStartCommand

COVERS = ("game/core/exploration/", "game/core/combat/", "game/core/character/")
ALWAYS = False


def test_momentum_rebuilt_for_each_encounter(services, monkeypatch):
    uid = "momentum-encounters"
    asyncio.run(services.core.character.create(
        CharacterCreateCommand(uid, "encounters-create", "跨场核对", "男", (15, 17), "")
    ))
    execute = services.core.combat.execute
    engine = services.core.combat._require_engine()
    modify = engine._ability_handlers["修改构筑计量"]
    counts, initial_values = [], []
    active_contexts = []

    def inspect(context, source, target, effect, multiplier, **kwargs):
        if str(effect.get("计量", "")).startswith("兵势档·") and not any(context is old for old in active_contexts):
            active_contexts.append(context)
            initial_values.append(dict(context.ability_counters))
        return modify(context, source, target, effect, multiplier, **kwargs)

    async def capture(request):
        counts.append(request.left_team[0].momentum is not None)
        left = tuple(replace(s, attributes={
            **s.attributes, "力量": 1000000000, "气血上限": 1000000000,
            "神魂上限": 1000000000, "速度": 100000,
        }, health=1000000000, soul=1000000000) for s in request.left_team)
        right = tuple(replace(s, health=1, soul=1, attributes={**s.attributes, "速度": 1})
                      for s in request.right_team)
        return await execute(replace(request, left_team=left, right_team=right))

    monkeypatch.setitem(engine._ability_handlers, "修改构筑计量", inspect)
    monkeypatch.setattr(services.core.combat, "execute", capture)
    started = asyncio.run(services.core.exploration.start(
        ExplorationStartCommand(uid, "encounters-start", (uid,), seed=9)
    ))
    assert started.battle_count == 6
    assert counts == [True] * 6
    assert len(initial_values) == 6
    assert all(not any(key[2].startswith("兵势档·") for key in values) for values in initial_values)
