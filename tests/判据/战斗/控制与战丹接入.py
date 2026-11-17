"""判据 战斗-184｜控制与战丹接入

域：战斗 / 战丹
规则来源：战丹复用通用状态与控制；控制命中、抵抗、韧性和承载对全部来源统一。
判什么：全部正式控制实际对抗、普通状态不吃控制上限、同控制刷新、添加前取消、真战丹复活。
不判什么：不新增控制种类，不比较角色强度。
覆盖：见 COVERS。
反例：战丹限制技能却绕过抵抗，或复活只会选择活人。
"""
import asyncio
import json
import random
from collections.abc import Mapping
from dataclasses import replace
from pathlib import Path

from game.core.combat import CombatantSpec, CombatRequest, CombatReportSpec
from game.core.combat.models import BattleContext, Fighter, StatusState

COVERS = ("game/core/combat/", "data/物品/内容/丹药/战丹/", "data/战斗/内容/")
ALWAYS = False
ROOT = Path(__file__).resolve().parents[3]


def _walk(value):
    if isinstance(value, Mapping):
        yield value
        for child in value.values():
            yield from _walk(child)
    elif isinstance(value, (list, tuple)):
        for child in value:
            yield from _walk(child)


def _pair(services):
    engine = services.core.combat._require_engine()
    def actor(uid, side):
        return Fighter(id=uid, name=uid, side=side, attributes={
            "气血上限": 1000, "血气上限": 1000, "神魂上限": 1000,
            "精神上限": 1000, "力量": 10, "防御": 0,
        }, health=1000, spirit=1000, soul=1000)
    source, target = actor("control-source", 0), actor("control-target", 1)
    context = BattleContext(random.Random(9), source, target, {}, engine=engine)
    context.left_team, context.right_team = [source], [target]
    context.rebuild_indexes()
    return engine, context, source, target


def test_all_formal_control_states_use_common_resistance(services):
    effects = []
    for root in (ROOT / "data/战斗/内容", ROOT / "data/物品/内容/丹药"):
        for path in root.rglob("*.json"):
            for node in _walk(json.loads(path.read_text(encoding="utf-8"))):
                if node.get("能力") == "添加状态" and (node["状态"].get("行动限制") or node["状态"].get("控制类型")):
                    assert node["状态"].get("是否控制") is True, path
                    effects.append((path, node))
    assert len(effects) == 216  # 500033 普智的[眩晕]新增一条
    for path, raw in effects:
        engine, context, source, target = _pair(services)
        effect = {"状态": raw["状态"]}
        target.attributes["控制抵抗率"] = 100
        assert not engine._ability_add_status(context, source, target, effect, 1), path
        assert not target.statuses, path
        source.attributes["控制命中率"] = 100
        target.attributes["韧性"] = 90
        assert engine._ability_add_status(context, source, target, effect, 1), path
        assert target.statuses[0].is_control and target.statuses[0].remaining_turns == 1, path


def test_control_caps_leave_buffs_and_same_control_refresh_intact(services):
    engine, context, source, target = _pair(services)
    target.battle_profile = {"控制持续上限": 1, "同时承受控制上限": 1}
    effect = {"状态": {"名称": "控制容量核对", "是否控制": True, "剩余行动": 4, "行动限制": ["技能"]}}
    assert engine._ability_add_status(context, source, target, effect, 1)
    assert target.statuses[0].remaining_turns == 1
    assert engine._ability_add_status(context, source, target, effect, 1)
    assert len(target.statuses) == 1
    assert not engine._ability_add_status(context, source, target,
        {"状态": {**effect["状态"], "名称": "第二控制"}}, 1)
    assert engine._ability_add_status(context, source, target,
        {"状态": {"名称": "普通持续核对", "剩余行动": 5}}, 1)
    assert next(s.remaining_turns for s in target.statuses if s.name == "普通持续核对") == 5


def test_cancelled_reception_keeps_transferred_original(services):
    engine, context, source, target = _pair(services)
    original = StatusState.from_dict({"名称": "取消转移核对", "剩余行动": 3})
    source.statuses.append(original)
    target.statuses.append(StatusState.from_dict({"名称": "接收免疫核对", "持续单位": "整场战斗",
        "监听": [{"能力": "监听事件", "事件": "添加状态前", "观察角色": "承受者",
            "每场战斗最多触发": 1, "效果": [{"能力": "取消事件"}]}]}))
    assert not engine._ability_transfer_status(context, source, target, {
        "状态": {"能力": "选择状态", "名称": original.name, "目标": {"能力": "选择目标", "范围": "自身"}},
        "接收目标": {"能力": "选择目标", "范围": "敌方"}}, 1)
    assert source.statuses[0] is original
    assert all(s.name != original.name for s in target.statuses)


def test_real_revival_pill_revives_dead_ally_once(services):
    core = services.core
    plain = CombatantSpec(id="revive-victim", name="复活目标", attributes={
        "力量": 0, "气血上限": 1000, "血气上限": 1000, "神魂上限": 1000,
        "精神上限": 1000, "速度": 1, "防御": 0, "闪避率": 0,
    }, health=5, soul=1000, spirit=1000)
    pill = core.medicine.prepared_status(core.medicine.battle("120023", "01"))
    support = replace(plain, id="revive-support", name="护命者", health=1000, prepared_statuses=(pill,))
    killer = replace(plain, id="revive-killer", name="致命攻击者", health=1000,
        attributes={**plain.attributes, "力量": 10000, "速度": 1000,
            "命中率": 10000, "普通攻击威力": 100}, attack_ratio=1,
        # 显式选定复活目标，不能依赖行动调度恰好消耗多少随机数。
        tactic=({"行动": "普通攻击", "目标": {"能力": "选择目标", "范围": "敌方",
            "排序": ["血气比例从低到高"], "数量": 1}},))
    result = asyncio.run(core.combat.execute(CombatRequest((plain, support), (killer,), seed=9, action_limit=1, report=CombatReportSpec())))
    revived = next(f for f in result.left_results if f.id == plain.id)
    assert revived.alive and revived.health == 350 and revived.soul == 350
    assert revived.spirit == 200
    _, view = core.combat.build_report_view(result.report)
    event = next(e for e in view["animation"]["events"] if e["type"] == "revive")
    assert event["value"] == revived.health
    assert event["soul"] == revived.soul
    assert event["spirit"] == revived.spirit
    timeline = view["animation"]["events"]
    assert next(i for i, e in enumerate(timeline) if e["type"] == "unit_down") < next(i for i, e in enumerate(timeline) if e["type"] == "revive")
    assert sum(e.kind == "复活后" for e in result.events) == 1
    assert not any(e.kind == "击杀后" and e.target_combatant_id == plain.id for e in result.events)