"""判据 战斗-026｜丽雅三件套实战

域：战斗
规则来源：600002《拾光余烬》与 300194 敌·丽雅的实际战斗快照
判什么：光痕真的落到敌方、余晖真的落到自身，两者都能叠；不是只校验 JSON 里有没有字段。
不判什么：不判具体数值强度与胜率。
覆盖：见 COVERS。
反例：卡面有文字，但进战斗后状态没出现、没叠层，判据仍然绿。
"""
import asyncio

from game.core.combat.contracts import CombatantSpec, CombatRequest

COVERS = (
    "data/战斗/内容/构筑/600002-拾光余烬.json",
    "data/战斗/内容/功法/拾光余烬/",
    "data/战斗/内容/真意/拾光余烬/",
    "data/战斗/内容/气机/拾光余烬/",
    "data/世界/内容/敌人/登堂/登堂修士/300194-敌·丽雅.json",
    "game/core/combat/",
)
ALWAYS = False
TARGET = {
    "血气上限": 100000,
    "神魂上限": 100000,
    "精神上限": 100000,
    "攻击": 1,
    "防御": 100,
    "速度": 50,
    "命中率": 100,
    "闪避率": 0,
    "暴击率": 0,
    "抗暴率": 0,
    "暴击伤害": 150,
    "伤害加成": 100,
    "伤害减免": 0,
}


def test_liya_kit_really_applies_both_statuses(services) -> None:
    import random

    instance = services.core.enemy._instance(
        "300194", random.Random(20261105), instance_id="liya-kit"
    )
    refs = instance.combatant.build
    by_section: dict[str, list[str]] = {}
    for ref in refs:
        by_section.setdefault(ref.section, []).append(ref.content_id)
    assert [len(by_section[key]) for key in ("功法", "真意", "气机")] == [6, 6, 6]

    target = CombatantSpec(
        id="target",
        name="靶",
        attributes=TARGET,
        level=60,
    )
    report = asyncio.run(
        services.core.combat.execute(
            CombatRequest(
                left_team=(instance.combatant,),
                right_team=(target,),
                seed=20261105,
                action_limit=32,
            )
        )
    )
    left = {status.name: status for status in report.left_results[0].statuses}
    right = {status.name: status for status in report.right_results[0].statuses}

    aura = left.get("拾光余烬·余晖")
    mark = right.get("拾光余烬·光痕")
    assert aura is not None, "余晖没有落到自身"
    assert mark is not None, "光痕没有落到敌方"
    assert aura.stacks >= 2, f"余晖没有叠起来：{aura.stacks}"
    assert mark.stacks >= 2, f"光痕没有叠起来：{mark.stacks}"
    assert {"闪避率", "速度"} <= set(aura.modifiers)
    assert {"命中率", "闪避率", "抗暴率"} <= set(mark.modifiers)
