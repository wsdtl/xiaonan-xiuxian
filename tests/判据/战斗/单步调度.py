"""判据 战斗-009｜单步调度

域：战斗
规则来源：game/core/combat/engine.py 的单步行动调度
判什么：每次行动结束后按当前速度重新算下一位；行动中改速度立即影响下一次排序；拉条也立即影响下一次排序。
不判什么：不判具体技能数值、战报排版与平衡。
覆盖：见 COVERS。
反例：速度改完后仍按旧批量窗口出队，或拉条后下一位不变。
"""
from __future__ import annotations

import random

from game.core.combat.models import BattleContext, Fighter

COVERS = ("game/core/combat/",)
ALWAYS = False


def _fighter(fighter_id: str, speed: float, side: int) -> Fighter:
    return Fighter(
        id=fighter_id,
        name=fighter_id,
        attributes={
            "速度": speed,
            "血气上限": 1000,
            "神魂上限": 1000,
            "精神上限": 1000,
        },
        health=1000,
        spirit=1000,
        soul=1000,
        side=side,
    )


def _context(engine, left: Fighter, right: Fighter) -> BattleContext:
    context = BattleContext(
        rng=random.Random(1),
        left=left,
        right=right,
        medicine_definitions={},
        engine=engine,
    )
    context.left_team = [left]
    context.right_team = [right]
    context.action_progress = {left.id: 0.0, right.id: 0.0}
    context.action_delay = {}
    context.rebuild_indexes()
    return context


def test_speed_change_takes_effect_on_next_actor(services) -> None:
    engine = services.core.combat._engine
    fast = _fighter("fast", 100, 0)
    slow = _fighter("slow", 50, 1)
    context = _context(engine, fast, slow)

    first = engine._next_actor(context)
    assert first is fast
    assert context.action_progress[slow.id] == 0.5

    # 行动中把速度从 100 改到 300：下一次排序必须立即使用新速度。
    fast.attributes["速度"] = 300
    second = engine._next_actor(context)
    assert second is fast


def test_action_advance_takes_effect_on_next_actor(services) -> None:
    engine = services.core.combat._engine
    left = _fighter("left", 100, 0)
    right = _fighter("right", 100, 1)
    context = _context(engine, left, right)

    first = engine._next_actor(context)
    assert first.id in {left.id, right.id}
    other = right if first is left else left
    # 拉条把另一位推到 0.9；下一次必须是它，而不是继续按旧窗口。
    context.action_progress[other.id] = 0.9
    second = engine._next_actor(context)
    assert second is other
