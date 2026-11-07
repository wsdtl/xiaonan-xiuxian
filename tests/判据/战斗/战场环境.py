"""判据 战斗-149｜战场环境

域：战斗 / 数据
规则来源：环境是伤害累积驱动的阶段加速器；触发链外，阶段入阶只执行一次。
判什么：55 个环境契约、无响应ID、无修改事件数值、阶段阈值；真实战斗能推进阶段。
不判什么：不判每个环境具体数值强度。
覆盖：data/战斗/内容/战场环境/、game/core/combat/。
反例：环境触发仍带响应ID，或阶段永不推进。
"""
import asyncio
import json
from pathlib import Path

from game.core.combat import CombatantSpec, CombatFieldSpec, CombatRequest

COVERS = ("data/战斗/内容/战场环境/", "game/core/combat/")
ALWAYS = False
ROOT = Path(__file__).resolve().parents[3]
ATTRIBUTES = {
    "力量": 5000,
    "气血上限": 10000,
    "神魂上限": 1000,
    "精神上限": 1000,
    "防御": 0,
    "速度": 100,
    "命中率": 100,
    "闪避率": 0,
    "暴击率": 0,
    "抗暴率": 0,
    "伤害加成": 100,
    "伤害减免": 0,
    "格挡率": 0,
    "格挡减伤": 0,
}


def test_environment_contract_and_stage_progress(services) -> None:
    root = ROOT / "data/战斗/内容/战场环境"
    paths = list(root.rglob("*.json"))
    assert len(paths) == 55
    stage_counts = []
    for path in paths:
        data = json.loads(path.read_text(encoding="utf-8"))
        stages = data["阶段"]
        stage_counts.append(len(stages))
        assert stages[0]["起始承伤比例"] == 0
        thresholds = [float(stage["起始承伤比例"]) for stage in stages]
        assert thresholds == sorted(set(thresholds))
        for stage in stages:
            assert isinstance(stage["入阶能力"], list)
            for node in stage["常驻能力"]:
                assert node["能力"] == "监听事件", path
                assert "响应ID" not in node, path
                assert "响应方式" not in node, path
            text = json.dumps(stage, ensure_ascii=False)
            for forbidden in (
                "修改事件数值",
                "修改事件目标",
                "修改事件标签",
                "修改技能冷却",
                "固定属性加成",
                "主动技能",
                "应对",
                "应式",
            ):
                assert forbidden not in text, (path, forbidden)
            assert "响应ID" not in text and "响应方式" not in text, path
    assert stage_counts.count(1) == 1
    assert all(count in {3, 4, 5} for count in stage_counts if count != 1)
    assert stage_counts.count(3) == 12
    assert stage_counts.count(4) == 24
    assert stage_counts.count(5) == 18
    signatures = {
        json.dumps(json.loads(path.read_text(encoding="utf-8"))["阶段"], ensure_ascii=False, sort_keys=True)
        for path in paths
    }
    assert len(signatures) == 55
    boundary = json.loads(
        (ROOT / "data/战斗/规则/战斗能力边界.json").read_text(encoding="utf-8")
    )["来源"]["战场环境"]
    assert "修改事件数值" in boundary["禁止"]
    assert "修改技能冷却" in boundary["禁止"]
    assert "固定加成" in boundary["禁止"]
    assert "监听事件" in boundary["允许"]

    left = CombatantSpec(
        id="env-left",
        name="环境测试者",
        attributes=ATTRIBUTES,
        level=10,
        health=10000,
        spirit=1000,
        soul=1000,
        attack_ratio=1.0,
    )
    right = CombatantSpec(
        id="env-right",
        name="环境靶子",
        attributes={**ATTRIBUTES, "力量": 0, "速度": 1, "气血上限": 100000},
        level=10,
        health=100000,
        spirit=1000,
        soul=1000,
    )
    result = asyncio.run(
        services.core.combat.execute(
            CombatRequest(
                (left,),
                (right,),
                seed=11,
                action_limit=30,
                field=CombatFieldSpec(
                    environment_id="610005",
                    scene="冲积平原",
                    origin="地表",
                    xy=(0, 0),
                    altitude=0,
                    terrain="平原",
                ),
            )
        )
    )
    assert result.field is not None
    assert result.field.environment_id == "610005"
    assert result.field.accumulated_damage > 0
    assert result.field.stage_index > 0
    changes = [event for event in result.events if event.kind == "地势变化后"]
    assert len(changes) == result.field.stage_index
