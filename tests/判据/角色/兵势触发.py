"""判据 角色-112｜兵势触发

域：角色
规则来源：兵势进场从 0 起，在战斗中升档并触发质变
判什么：同一武器、同一靶子，带兵势状态打出的伤害高于剥离兵势状态。
不判什么：不判具体升到第几档、第几轮触发。
覆盖：见 COVERS。
反例：兵势只改面板，不参与战斗行动。
"""
import asyncio
from dataclasses import replace

from game.core.character.contracts import CharacterCreateCommand
from game.core.combat import CombatantSpec, CombatRequest

COVERS = ("game/core/character/", "data/物品/内容/武器/")
ALWAYS = False

TARGET = {
    "力量": 0,
    "气血上限": 1000000000,
    "神魂上限": 1000000000,
    "精神上限": 1000,
    "防御": 0,
    "速度": 1,
    "命中率": 0,
    "闪避率": 0,
    "暴击率": 0,
    "抗暴率": 0,
    "伤害加成": 100,
    "伤害减免": 0,
    "格挡率": 0,
    "格挡减伤": 0,
}


def _target() -> CombatantSpec:
    return CombatantSpec(
        id="bingshi-trigger-target", name="兵势触发靶", attributes=TARGET, health=1000000000, soul=1000000000
    )


def _run(services, spec) -> float:
    result = asyncio.run(
        services.core.combat.execute(
            CombatRequest((spec,), (_target(),), seed=9, action_limit=10)
        )
    )
    return result.right_results[0].health


def test_bingshi_triggers(services) -> None:
    user_id = "bingshi-trigger"
    asyncio.run(
        services.core.character.create(
            CharacterCreateCommand(user_id, "create-bingshi-trigger", "兵势触发", "男", (15, 17), "")
        )
    )
    spec = asyncio.run(services.core.character.combatant(user_id))
    assert spec.prepared_statuses
    plain = _run(services, replace(spec, prepared_statuses=()))
    triggered = _run(services, spec)
    assert triggered < plain
