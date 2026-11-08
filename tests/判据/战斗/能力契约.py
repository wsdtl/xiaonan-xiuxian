"""判据 战斗-126｜战斗能力契约

域：战斗
规则来源：统一九项能力声明；链只是运行方式
判什么：主动/极主动/应对/应式/固定加成的结算结构与自响应标记；响应ID和类型强制。
不判什么：不判卡牌实际挂载与链结算。
覆盖：data/战斗/规则/战斗能力契约.json、game/core/combat/capabilities.py。
反例：主动写成不入链，或极主动仍带响应ID。
"""

import json
from pathlib import Path

import pytest

from game.core.combat.capabilities import (
    CapabilityDeclaration,
    CapabilityError,
    parse_capability,
)
from game.core.combat.response_contract import (
    ResponseContractError,
    audit_capability_declarations,
)

COVERS = ("data/战斗/规则/战斗能力契约.json", "game/core/combat/capabilities.py")
ALWAYS = False
ROOT = Path(__file__).resolve().parents[3]


def _base(**overrides):
    value = {
        "来源": "功法",
        "类型": "主动",
        "极": "普通",
        "入链": {"自身可响应": True, "结算结构": "主动开链"},
        "响应ID": 1,
        "代价时点": "发动时",
        "目标时点": "发动时",
        "次数": {"每回合": 1},
        "死亡处理": "已入链继续",
    }
    value.update(overrides)
    return value


def test_contract_data_shape() -> None:
    raw = json.loads(
        (ROOT / "data/战斗/规则/战斗能力契约.json").read_text(encoding="utf-8")
    )
    assert set(raw["字段"]) == {
        "来源",
        "类型",
        "极",
        "入链",
        "响应ID",
        "代价时点",
        "目标时点",
        "次数",
        "死亡处理",
    }


def test_normal_active_and_extreme_active() -> None:
    active = parse_capability(_base())
    assert active.chain_structure == "主动开链"
    assert active.self_respondable is True
    extreme = parse_capability(
        _base(
            **{
                "极": "极",
                "入链": {"自身可响应": False, "结算结构": "直接结算"},
                "响应ID": None,
            }
        )
    )
    assert extreme.chain_structure == "直接结算"
    assert extreme.self_respondable is False


def test_explicit_contract_must_match_derived() -> None:
    class Entity:
        section = "功法"
        source_file = "显式契约"
        value = {
            "能力": "主动技能",
            "极": "普通",
            "响应ID": 1,
            "入链": {"自身可响应": False, "结算结构": "直接结算"},
        }

    with pytest.raises(ResponseContractError):
        audit_capability_declarations([Entity()])


def test_type_structure_enforced() -> None:
    with pytest.raises(CapabilityError):
        CapabilityDeclaration(
            source="功法",
            type="主动",
            extreme="普通",
            self_respondable=False,
            chain_structure="直接结算",
            response_id=None,
            cost_timing="发动时",
            target_timing="发动时",
            death_handling="已入链继续",
        )
    with pytest.raises(CapabilityError):
        CapabilityDeclaration(
            source="功法",
            type="应式",
            extreme="普通",
            self_respondable=False,
            chain_structure="插入当前链",
            response_id=2,
            cost_timing="发动时",
            target_timing="发动时",
            death_handling="已入链继续",
        )


def test_response_id_required_for_self_respondable() -> None:
    with pytest.raises(CapabilityError):
        parse_capability(_base(**{"响应ID": None}))
    with pytest.raises(CapabilityError):
        parse_capability(_base(**{"响应ID": 100000}))


def test_all_active_skills_have_response_id() -> None:
    ids: list[int] = []
    for path in sorted((ROOT / "data/战斗/内容").rglob("*.json")):
        value = json.loads(path.read_text(encoding="utf-8"))

        def walk(node) -> None:
            if isinstance(node, dict):
                if node.get("能力") == "主动技能":
                    assert isinstance(node.get("响应ID"), int), path
                    ids.append(int(node["响应ID"]))
                for child in node.values():
                    walk(child)
            elif isinstance(node, list):
                for child in node:
                    walk(child)

        walk(value)
    assert len(ids) == 330
    assert all(1 <= value <= 99999 for value in ids)


def test_all_true_intent_listeners_have_response_id() -> None:
    ids: list[int] = []
    for path in sorted((ROOT / "data/战斗/内容/真意").rglob("*.json")):
        value = json.loads(path.read_text(encoding="utf-8"))

        def walk(node) -> None:
            if isinstance(node, dict):
                if node.get("能力") == "监听事件":
                    assert isinstance(node.get("响应ID"), int), path
                    ids.append(int(node["响应ID"]))
                for child in node.values():
                    walk(child)
            elif isinstance(node, list):
                for child in node:
                    walk(child)

        walk(value)
    assert len(ids) == 330
    assert all(1 <= value <= 99999 for value in ids)


def test_all_content_listeners_have_response_id() -> None:
    ids: list[int] = []
    for path in sorted((ROOT / "data/战斗/内容").rglob("*.json")):
        if "战场环境" in path.parts:
            continue
        value = json.loads(path.read_text(encoding="utf-8"))

        def walk(node) -> None:
            if isinstance(node, dict):
                if node.get("能力") == "监听事件":
                    assert isinstance(node.get("响应ID"), int), path
                    ids.append(int(node["响应ID"]))
                for child in node.values():
                    walk(child)
            elif isinstance(node, list):
                for child in node:
                    walk(child)

        walk(value)
    assert len(ids) == 354
    assert all(1 <= value <= 99999 for value in ids)


def test_all_item_listeners_have_response_id() -> None:
    ids: list[int] = []
    for path in sorted((ROOT / "data/物品").rglob("*.json")):
        value = json.loads(path.read_text(encoding="utf-8"))
        roots = value if isinstance(value, list) else [value]

        for root in roots:
            is_war_pill = (
                isinstance(root, dict)
                and (root.get("使用效果") or {}).get("类型") == "寄存战丹"
            )
            is_law = "器律" in path.parts

            def walk(node, war_pill=is_war_pill, law=is_law) -> None:
                if isinstance(node, dict):
                    if node.get("能力") == "监听事件" and not war_pill and not law:
                        assert isinstance(node.get("响应ID"), int), path
                        ids.append(int(node["响应ID"]))
                    for child in node.values():
                        walk(child, war_pill, law)
                elif isinstance(node, list):
                    for child in node:
                        walk(child, war_pill, law)

            walk(root)
    assert len(ids) == 273
    assert all(1 <= value <= 99999 for value in ids)
