"""判据 战斗-128｜真意应式

域：战斗
规则来源：真意=应式，带响应ID的监听由链内核统一执行
判什么：410102/410103 在命中/伤害后添加“眼准/顺”，并记录响应顺序。
不判什么：不判完整链顺序、应对和战报。
覆盖：data/战斗/内容/真意/600001-体术之道/410102、410103；game/core/combat/engine.py。
反例：旧监听路径继续执行，或真意状态永不出现。
"""

import asyncio

from game.core.combat import CombatBuildRef, CombatantSpec, CombatRequest

COVERS = (
    "data/战斗/内容/真意/600001-体术之道/410102-先读破绽.json",
    "data/战斗/内容/真意/600001-体术之道/410103-连段成势.json",
    "game/core/combat/engine.py",
)
ALWAYS = False


def _techniques(data_service):
    build = data_service.entity("构筑", "600001")
    return tuple(
        CombatBuildRef("功法", str(content_id), str(index))
        for index, content_id in enumerate(build["功法"])
    ) + tuple(
        CombatBuildRef("真意", str(content_id), str(index))
        for index, content_id in enumerate(build["真意"])
    )


def _fighter(build) -> CombatantSpec:
    return CombatantSpec(
        id="axian-response",
        name="李洛克响应",
        attributes={
            "力量": 100,
            "气血上限": 10000,
            "神魂上限": 10000,
            "精神上限": 1000,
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
        health=10000,
        soul=10000,
        build=build,
    )


def _target() -> CombatantSpec:
    return CombatantSpec(
        id="response-target",
        name="响应木桩",
        attributes={
            "力量": 0,
            "气血上限": 1000000,
            "神魂上限": 1000000,
            "精神上限": 1000000,
            "防御": 0,
            "速度": 0,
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
        soul=1000000,
    )


def test_intents_run_as_responses(services, data_service) -> None:
    fighter = _fighter(_techniques(data_service))
    result = asyncio.run(
        services.core.combat.execute(
            CombatRequest((fighter,), (_target(),), seed=7, action_limit=6)
        )
    )
    statuses = [
        str(event.values.get("状态") or "")
        for event in result.events
        if event.kind == "添加状态后"
    ]
    assert "眼准" in statuses, statuses
    assert "顺流" in statuses, statuses
    assert any(
        event.values.get("响应ID")
        for event in result.events
        if event.kind == "添加状态后"
    )
    assert any(
        event.values.get("响应顺序")
        for event in result.events
        if event.kind == "添加状态后"
    )
