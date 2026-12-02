"""判据 战斗-190｜响应预算边界

域：战斗
规则来源：当前领域说明与事务、资源安全边界。
判什么：验证实际伤害、恢复、控制与战斗防失控底线。
不判什么：文案、数量、命名、单卡细节与玩法平衡，由说明交叉核对。
覆盖：COVERS 仅声明本文件实际执行的路径。
"""


import random
from collections.abc import Iterable, Mapping


import pytest


from plugins.xiuxian.game.core.combat.capabilities import CapabilityDeclaration
from plugins.xiuxian.game.core.combat.card_text import listener_display, listener_lines
from plugins.xiuxian.game.core.combat.models import BattleContext, Fighter
from plugins.xiuxian.game.core.combat.service import prepare_weapon_momentum
from plugins.xiuxian.game.core.combat.response_contract import ResponseContractError
from plugins.xiuxian.game.core.item_catalog.weapon_text import weapon_display


COVERS = ('plugins/xiuxian/game/core/combat/', 'plugins/xiuxian/data/战斗/内容/功法/',
          'plugins/xiuxian/data/战斗/内容/真意/', 'plugins/xiuxian/data/物品/内容/武器/',
          'plugins/xiuxian/data/战斗/定义/原子能力.json')


ALWAYS = False


def _scene(services):
    engine = services.core.combat._require_engine()
    attrs = {"血气上限": 1000, "神魂上限": 1000, "精神上限": 1000}
    actor = Fighter(id="budget-a", name="budget-a", side=0, attributes=dict(attrs),
        health=500, spirit=500, soul=1000)
    target = Fighter(id="budget-b", name="budget-b", side=1, attributes=dict(attrs),
        health=1000, spirit=1000, soul=1000)
    context = BattleContext(random.Random(1), actor, target, {}, engine=engine)
    context.left_team, context.right_team = [actor], [target]
    context.rebuild_indexes()
    return engine, context, actor, target


def _budget_listener(owner, category, effects):
    owner.passives = [{"节点": {"能力": "监听事件", "事件": "技能施放后",
        "响应方式": "事件窗口", "响应ID": 700,
        "效果": effects}, "监听键": "budget-entry", "来源类别": category,
        "结算顺序": 1}]


def test_response_budget_exhaustion_does_not_block_internal_effects_and_resets_next_action(services):
    engine, context, actor, target = _scene(services)
    effects = [{"能力": "恢复资源", "资源": "精神", "数值": 10, "目标": "自身"}]
    _budget_listener(actor, "真意", effects)
    context.response_turn = context.turn_number
    context.response_count = context.response_limit
    engine._dispatch_event(context, kind="技能施放后", source=actor, target=target)
    assert actor.spirit == 500 and context.response_count == context.response_limit
    assert not context.trigger_counts and not context.battle_trigger_counts
    assert any(miss["原因"] == "响应预算已满" for miss in context.trigger_misses)
    _budget_listener(actor, "器律", effects)
    context.mark_listener_index_dirty()
    engine._dispatch_event(context, kind="技能施放后", source=actor, target=target)
    assert actor.spirit > 500 and context.response_count == context.response_limit
    before = actor.spirit
    _budget_listener(actor, "真意", effects)
    context.mark_listener_index_dirty()
    context.turn_number += 1
    context.action_number += 1
    engine._dispatch_event(context, kind="技能施放后", source=actor, target=target)
    assert actor.spirit > before and context.response_count == 1


def test_weapon_threshold_reads_weapon_counter_during_skill_event(services):
    engine, context, actor, target = _scene(services)
    weapon = services.core.data.entity("武器", "710003")
    actor.momentum = prepare_weapon_momentum(weapon["兵势"], "710003", weapon["名称"])
    context.mark_listener_index_dirty()
    spend = actor.momentum.listeners[-3]
    meter = spend["效果"][0]["计量"]
    context.current_build_instance = "outer-technique"
    weapon_key = (actor.id, "", meter)
    technique_key = (actor.id, "outer-technique", meter)
    context.ability_counters[weapon_key] = 8
    context.ability_counters[technique_key] = 2

    engine._dispatch_event(context, kind="技能施放后", source=actor, target=target)

    assert context.ability_counters[weapon_key] == 3
    assert context.ability_counters[technique_key] == 2
    assert context.current_build_instance == "outer-technique"
    assert any(status.name == "卸尺" for status in actor.statuses)


@pytest.mark.parametrize(("weapon_id", "expected"), [
    ("710010", 120), ("710025", 107), ("710029", 132),
    ("710032", 112), ("710048", 126), ("710049", 116),
])
def test_weapon_threshold_multiplies_damage_by_displayed_percentage(services, weapon_id, expected):
    engine, context, actor, target = _scene(services)
    weapon = services.core.data.entity("武器", weapon_id)
    rules = weapon["兵势"]
    actor.momentum = prepare_weapon_momentum(rules, weapon_id, weapon["名称"])
    context.mark_listener_index_dirty()
    threshold = actor.momentum.listeners[-3]
    meter = threshold["效果"][0]["计量"]
    context.ability_counters[(actor.id, "", meter)] = rules["上限"]

    frame = engine._dispatch_event(
        context, kind="造成伤害前", source=actor, target=target, amount=100,
    )

    assert frame.amount == pytest.approx(expected)
    mechanics = weapon_display(weapon).momentum.mechanics
    lines = listener_lines(listener_display({"监听": mechanics}), show_observer=True)
    assert any(f"×{expected}%" in line for line in lines)


def test_elemental_spellbook_restores_soul_to_ally_with_lowest_soul_ratio(services):
    engine, context, actor, target = _scene(services)
    weapon = services.core.data.entity("武器", "710030")
    rules = weapon["兵势"]
    actor.momentum = prepare_weapon_momentum(rules, "710030", weapon["名称"])
    low_health = Fighter(
        id="low-health", name="low-health", side=actor.side,
        attributes=dict(actor.attributes), health=300, spirit=1000, soul=1000,
    )
    low_soul = Fighter(
        id="low-soul", name="low-soul", side=actor.side,
        attributes=dict(actor.attributes), health=1000, spirit=1000, soul=300,
    )
    context.left_team.extend((low_health, low_soul))
    context.rebuild_indexes()
    meter = actor.momentum.listeners[-3]["效果"][0]["计量"]
    context.ability_counters[(actor.id, "", meter)] = rules["上限"]

    engine._dispatch_event(context, kind="技能施放后", source=actor, target=target)

    assert low_soul.soul > 300
    assert low_health.soul == 1000
    mechanics = weapon_display(weapon).momentum.mechanics
    lines = listener_lines(listener_display({"监听": mechanics}), show_observer=True)
    assert any("神魂比例最低" in line and "恢复13点神魂" in line for line in lines)


@pytest.mark.parametrize(("enemy_shield", "soul"), [(0, 1000), (0, 900), (5, 900), (20, 900)])
def test_devouring_core_recovers_even_without_enemy_shield(services, enemy_shield, soul):
    engine, context, actor, target = _scene(services)
    actor.attributes["护盾上限"] = 100
    target.attributes["护盾上限"] = 100
    actor.soul = soul
    target.shield = enemy_shield
    weapon = services.core.data.entity("武器", "710036")
    rules = weapon["兵势"]
    actor.momentum = prepare_weapon_momentum(rules, "710036", weapon["名称"])
    context.mark_listener_index_dirty()
    meter = actor.momentum.listeners[-3]["效果"][0]["计量"]
    context.ability_counters[(actor.id, "", meter)] = rules["上限"]

    engine._dispatch_event(context, kind="造成伤害后", source=actor, target=target, amount=100)

    assert target.shield == pytest.approx(max(0, enemy_shield - 9))
    assert actor.shield > 0
    if soul < actor.soul_max:
        assert actor.soul > soul
    else:
        assert actor.soul == soul


@pytest.mark.parametrize("mode", ["事件窗口", "结果窗口", "内部触发"])
def test_listener_exception_restores_execution_context_and_releases_trigger_stack(services, mode):
    engine, context, actor, target = _scene(services)
    _budget_listener(actor, "器律" if mode == "内部触发" else "真意",
        [{"能力": "不存在的执行器"}])
    if mode == "结果窗口":
        actor.passives[0]["节点"]["响应方式"] = mode
    context.current_ability = "outer"
    context.current_build_instance = "outer-instance"
    context.current_element_composition = {"火": 100}
    context.current_response_id = 55
    context.current_response_entry = "outer-entry"
    if mode == "结果窗口":
        entries = engine.entries_for(context, {"结果": [{"来源": actor.id,
            "目标": target.id, "事件类型": ["技能施放后"], "结果": {}}]})
        assert len(entries) == 1
        with pytest.raises(ValueError, match="未登记原子能力"):
            entries[0].resolve()
    else:
        with pytest.raises(ValueError, match="未登记原子能力"):
            engine._dispatch_event(context, kind="技能施放后", source=actor, target=target)
    assert not context.trigger_stack and not context.event_stack
    assert context.event_depth == 0 and context.ability_depth == 0
    assert context.current_ability == "outer" and context.current_build_instance == "outer-instance"
    assert context.current_element_composition == {"火": 100}
    assert context.current_response_id == 55 and context.current_response_entry == "outer-entry"


def test_response_admission_exception_restores_outer_window(services, monkeypatch):
    engine, context, actor, target = _scene(services)
    _budget_listener(actor, "真意", [
        {"能力": "恢复资源", "资源": "精神", "数值": 10, "目标": "自身"}
    ])
    context.current_response_order = "outer-order"
    context.current_chain_window = "outer-window"

    def fail_admission(*args):
        raise ValueError("准入失败")

    monkeypatch.setattr(engine, "_admit_listener", fail_admission)
    with engine.root_chain(context):
        parent_root = context.current_root_chain_id
        with pytest.raises(ValueError, match="准入失败"):
            engine._dispatch_event(context, kind="技能施放后", source=actor, target=target)

        assert context.current_root_chain_id == parent_root
        assert context.current_response_order == "outer-order"
        assert context.current_chain_window == "outer-window"
        assert not context.event_stack and context.event_depth == 0


def test_completed_action_releases_roots_after_deferred_work_is_drained(services):
    engine, context, _, _ = _scene(services)
    with engine.root_chain(context):
        original_id = context.current_root_chain_id
        original_root = context.root_chains[original_id]
        original_root.trigger_counts["entry"] = 1
        context.pending_results.append({"链根": original_id})

    engine._release_completed_roots(context)
    deferred_result = context.pending_results.pop()
    with engine.response_root(context, root_id=deferred_result["链根"]):
        assert context.response_chain_counts is original_root.trigger_counts
        assert context.response_chain_counts["entry"] == 1

    engine._release_completed_roots(context)
    assert not context.root_chains
    with engine.root_chain(context):
        assert context.current_root_chain_id > original_id
        assert not context.response_chain_counts


def test_response_resource_event_records_its_build_instance(services):
    engine, context, actor, target = _scene(services)
    _budget_listener(actor, "真意", [
        {"能力": "恢复资源", "资源": "精神", "数值": 10, "目标": "自身"}
    ])
    actor.passives[0]["构筑实例"] = "equipped-copy-2"
    context.action_number = 3

    frame = engine._dispatch_event(context, kind="技能施放后", source=actor, target=target)

    settlement = next(
        event for event in context.events
        if event.kind == "资源恢复后" and event.values.get("资源") == "精神"
    )
    assert settlement.turn == 3
    assert settlement.source_id == settlement.target_combatant_id == actor.id
    assert settlement.values["链根"] == frame.facts["链根"]
    assert settlement.values["响应ID"] == 700
    assert settlement.values["构筑实例"] == "equipped-copy-2"
    assert "构筑实例" not in frame.facts


def _check_explicit_contract(
    node: Mapping[str, object], declaration: CapabilityDeclaration, path: str
) -> None:
    """卡牌显式写了九项字段时，必须与来源/类型推导一致。"""

    explicit_source = node.get("来源")
    if explicit_source is not None and str(explicit_source) != declaration.source:
        raise ResponseContractError(f"{path}:来源声明与所在数据不一致")
    explicit_type = node.get("类型")
    if explicit_type is not None and str(explicit_type) != declaration.type:
        raise ResponseContractError(f"{path}:类型声明与能力结构不一致")
    explicit_extreme = node.get("极")
    if explicit_extreme is not None and str(explicit_extreme) != declaration.extreme:
        raise ResponseContractError(f"{path}:极声明不一致")
    chain = node.get("入链")
    if chain is not None:
        if not isinstance(chain, Mapping):
            raise ResponseContractError(f"{path}:入链必须是对象")
        if bool(chain.get("自身可响应")) != declaration.self_respondable:
            raise ResponseContractError(f"{path}:自身可响应声明不一致")
        if str(chain.get("结算结构") or "") != declaration.chain_structure:
            raise ResponseContractError(f"{path}:结算结构声明不一致")
    cost = node.get("代价时点")
    if cost is not None and str(cost) != declaration.cost_timing:
        raise ResponseContractError(f"{path}:代价时点声明不一致")
    target = node.get("目标时点")
    if target is not None and str(target) != declaration.target_timing:
        raise ResponseContractError(f"{path}:目标时点声明不一致")
    death = node.get("死亡处理")
    if death is not None and str(death) != declaration.death_handling:
        raise ResponseContractError(f"{path}:死亡处理声明不一致")
    limits = node.get("次数")
    if limits is not None:
        if not isinstance(limits, Mapping):
            raise ResponseContractError(f"{path}:次数必须是对象")
        if any(key not in ("每链", "每回合", "每场") for key in limits):
            raise ResponseContractError(f"{path}:次数键非法")
        if any(
            not isinstance(value, int) or isinstance(value, bool) or value < 1
            for value in limits.values()
        ):
            raise ResponseContractError(f"{path}:次数必须是正整数")


def _capability_for(
    section: str, node: Mapping[str, object], path: str
) -> CapabilityDeclaration | None:
    ability = node.get("能力")
    extreme = str(node.get("极") or "普通")
    response_id = node.get("响应ID")
    if section == "功法" and ability == "主动技能":
        normal = extreme == "普通"
        declaration = CapabilityDeclaration(
            source="功法",
            type="主动",
            extreme=extreme,
            self_respondable=normal,
            chain_structure="主动开链" if normal else "直接结算",
            response_id=response_id if normal else None,
            cost_timing="发动时",
            target_timing="发动时",
            death_handling="已入链继续",
        )
        _check_explicit_contract(node, declaration, path)
        return declaration
    if section == "功法" and ability == "监听事件":
        declaration = CapabilityDeclaration(
            source="功法",
            type="应对",
            extreme=extreme,
            self_respondable=True,
            chain_structure="另开链",
            response_id=response_id,
            cost_timing="发动时",
            target_timing="发动时",
            death_handling="已入链继续",
        )
        _check_explicit_contract(node, declaration, path)
        return declaration
    if section == "真意" and ability == "监听事件":
        declaration = CapabilityDeclaration(
            source="真意",
            type="应式",
            extreme=extreme,
            self_respondable=True,
            chain_structure="插入当前链",
            response_id=response_id,
            cost_timing="发动时",
            target_timing="发动时",
            death_handling="已入链继续",
        )
        _check_explicit_contract(node, declaration, path)
        return declaration
    return None


def _walk_capabilities(
    value: object, section: str, path: str, counts: dict[str, int]
) -> None:
    if isinstance(value, Mapping):
        declaration = _capability_for(section, value, path)
        if declaration is not None:
            counts[declaration.type] += 1
        for key, child in value.items():
            _walk_capabilities(child, section, f"{path}.{key}", counts)
    elif isinstance(value, (list, tuple)):
        for index, child in enumerate(value):
            _walk_capabilities(child, section, f"{path}[{index}]", counts)


def audit_capability_declarations(entities: Iterable[object]) -> dict[str, int]:
    """按九项契约检查功法/真意的类型、极和响应结构。"""

    counts = {"主动": 0, "应对": 0, "应式": 0}
    for entity in entities:
        section = str(getattr(entity, "section", ""))
        if section not in {"功法", "真意"}:
            continue
        value = getattr(entity, "value", None)
        source = getattr(entity, "source_file", "") or getattr(entity, "entity_id", "")
        if value is None:
            continue
        _walk_capabilities(value, section, str(source), counts)
    return counts


def test_formal_cards_declare_consistent_response_contracts(data_service):
    audit_capability_declarations(data_service.numbered_entities())
