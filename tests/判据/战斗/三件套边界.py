"""判据 战斗-001｜三件套边界

域：战斗
规则来源：data/战斗/规则/三件套边界.md、data/战斗/规则/构筑契约.json
判什么：功法至少一条主动、固定属性仅成长五属性；真意只被动无属性；气机只一条固定属性且不含成长五属性；三件套不含三类禁术。
不判什么：不判卡面数值、冷却分配、内容强度与六卡搭配。
覆盖：见 COVERS。
反例：功法挂被动；气机含血气上限；三件套出现修改状态持续。
"""
from __future__ import annotations

from game.core.combat.builds import load_build_contracts
from game.core.data import JsonDataService

COVERS = (
    "data/战斗/内容/功法/",
    "data/战斗/内容/真意/",
    "data/战斗/内容/气机/",
    "data/战斗/规则/构筑契约.json",
    "data/战斗/规则/三件套边界.md",
    "data/战斗/定义/原子能力.json",
    "data/基础/定义/属性.json",
    "game/core/combat/",
    "game/core/data/",
)
ALWAYS = False


def _walk(node: object):
    if isinstance(node, dict):
        yield node
        for value in node.values():
            yield from _walk(value)
    elif isinstance(node, list):
        for value in node:
            yield from _walk(value)


def _fixed_attributes(roots: list[dict]) -> set[str]:
    attributes: set[str] = set()
    for node in roots:
        if node.get("能力") == "固定属性加成":
            attributes |= set((node.get("属性") or {}).keys())
    return attributes


def test_three_piece_boundaries(data_service: JsonDataService) -> None:
    contracts = load_build_contracts(data_service)
    for section in ("功法", "真意", "气机"):
        contract = contracts[section]
        allowed_roots = set(contract.get("根能力") or ())
        fixed_rule = contract.get("固定属性") or {}
        allowed_attributes = set(fixed_rule.get("允许") or ())
        forbidden_attributes = set(fixed_rule.get("禁止") or ())
        banned_abilities = set(contract.get("禁用能力") or ())
        required_count = contract.get("能力数量")

        for content_id, raw in data_service.entities(section).items():
            roots = list(raw.get("能力") or ())
            kinds = [str(node.get("能力") or "") for node in roots]
            assert set(kinds) <= allowed_roots, (section, content_id, kinds)
            if contract.get("要求主动技能"):
                assert "主动技能" in kinds, (section, content_id)
            if required_count is not None:
                assert len(roots) == int(required_count), (section, content_id, kinds)

            attributes = _fixed_attributes(roots)
            if "允许" in fixed_rule:
                assert attributes <= allowed_attributes, (section, content_id, attributes)
            assert not (attributes & forbidden_attributes), (section, content_id, attributes)

            for node in _walk(raw):
                assert str(node.get("能力") or "") not in banned_abilities, (
                    section,
                    content_id,
                    node.get("能力"),
                )
