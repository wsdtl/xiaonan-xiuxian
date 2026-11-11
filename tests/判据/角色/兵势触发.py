"""判据 角色-112｜兵势触发

域：角色
规则来源：兵势进场从 0 起，在战斗中升档并触发质变
判什么：同一武器、同一靶子，带兵势状态打出的伤害高于剥离兵势状态。
不判什么：不判具体升到第几档、第几轮触发。
覆盖：见 COVERS。
反例：兵势只改面板，不参与战斗行动。
"""

import asyncio
import uuid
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


def _target(target_combatant_id: str) -> CombatantSpec:
    return CombatantSpec(
        id=target_combatant_id,
        name="兵势触发靶",
        attributes=TARGET,
        health=1000000000,
        soul=1000000000,
    )


def _run(services, spec, target_combatant_id: str) -> float:
    result = asyncio.run(
        services.core.combat.execute(
            CombatRequest(
                (spec,), (_target(target_combatant_id),), seed=9, action_limit=20
            )
        )
    )
    return result.right_results[0].health


def test_bingshi_triggers(services) -> None:
    suffix = uuid.uuid4().hex
    game_user_id = f"bingshi-trigger-{suffix }"
    target_combatant_id = f"bingshi-trigger-target-{suffix }"
    asyncio.run(
        services.core.character.create(
            CharacterCreateCommand(
                game_user_id,
                f"create-bingshi-trigger-{suffix }",
                "兵势触发",
                "男",
                (15, 17),
                "",
            )
        )
    )
    spec = asyncio.run(services.core.character.combatant(game_user_id))
    assert spec.prepared_statuses
    bloodline_fixed = services.core.bloodline.bloodline_fixed(spec.dna)
    attributes = {
        name: float(value) - float(bloodline_fixed.get(name, 0.0))
        for name, value in spec.attributes.items()
    }
    spec = replace(
        spec, attributes=attributes, dna="", bloodline_disabled=True
    )
    plain = _run(
        services,
        replace(spec, prepared_statuses=()),
        target_combatant_id,
    )
    triggered = _run(services, spec, target_combatant_id)
    assert triggered < plain
