"""判据 战斗-136｜主动结果窗口

域：战斗
规则来源：主动技能造成的伤害结果必须开结果窗口，可被结果应式响应
判什么：400201 命中后，真意 410102 在结果窗口响应并添加“眼准”。
不判什么：不判伤害数值与技能平衡。
覆盖：game/core/combat/engine.py、data/战斗/内容/功法/710002-方向/400201、data/战斗/内容/真意/710001-方向/410102。
反例：主动技能伤害结果被吞掉，结果窗口没有开。
"""
import asyncio

from game.core.combat import CombatBuildRef, CombatantSpec, CombatRequest

COVERS = (
    "game/core/combat/engine.py",
    "data/战斗/内容/功法/710002-方向/400201",
    "data/战斗/内容/真意/710001-方向/410102",
)
ALWAYS = False


def _actor() -> CombatantSpec:
    return CombatantSpec(
        id="result-actor",
        name="主动结果",
        attributes={
            "力量": 10,
            "血气上限": 100000,
            "气血上限": 100000,
            "神魂上限": 100000,
            "精神上限": 100000,
            "防御": 0,
            "速度": 100,
            "命中率": 100,
            "闪避率": 0,
            "暴击率": 0,
            "抗暴率": 0,
            "伤害加成": 0,
            "伤害减免": 0,
            "格挡率": 0,
            "格挡减伤": 0,
        },
        health=100000,
        spirit=100000,
        soul=100000,
        build=(
            CombatBuildRef("功法", "400201", "0"),
            CombatBuildRef("真意", "410102", "0"),
        ),
    )


def _target() -> CombatantSpec:
    return CombatantSpec(
        id="result-target",
        name="木桩",
        attributes={
            "力量": 1,
            "血气上限": 1000000,
            "气血上限": 1000000,
            "神魂上限": 1000000,
            "精神上限": 1000000,
            "防御": 0,
            "速度": 1,
            "命中率": 0,
            "闪避率": 0,
            "暴击率": 0,
            "抗暴率": 0,
            "伤害加成": 0,
            "伤害减免": 0,
            "格挡率": 0,
            "格挡减伤": 0,
        },
        health=1000000,
    )


def test_active_damage_opens_result_window(services) -> None:
    result = asyncio.run(
        services.core.combat.execute(
            CombatRequest((_actor(),), (_target(),), seed=5, action_limit=1)
        )
    )
    assert any(
        event.kind == "添加状态后"
        and event.values.get("状态") == "眼准"
        and event.values.get("链窗口") == "结果"
        for event in result.events
    )
