"""三件套根能力/固定属性边界的共享实现。"""
from __future__ import annotations

from game.core.combat.builds import load_build_contracts
from game.core.data import JsonDataService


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


def check_section(data_service: JsonDataService, section: str) -> list[str]:
    contract = load_build_contracts(data_service)[section]
    allowed_roots = set(contract.get("根能力") or ())
    fixed_rule = contract.get("固定属性") or {}
    allowed_attributes = set(fixed_rule.get("允许") or ())
    forbidden_attributes = set(fixed_rule.get("禁止") or ())
    banned_abilities = set(contract.get("禁用能力") or ())
    required_count = contract.get("能力数量")
    problems: list[str] = []
    for content_id, raw in data_service.entities(section).items():
        roots = list(raw.get("能力") or ())
        kinds = [str(node.get("能力") or "") for node in roots]
        if not set(kinds) <= allowed_roots:
            problems.append(f"{section}[{content_id}] 根能力越界：{kinds}")
        if contract.get("要求主动技能") and "主动技能" not in kinds:
            problems.append(f"{section}[{content_id}] 缺少主动技能")
        if required_count is not None and len(roots) != int(required_count):
            problems.append(f"{section}[{content_id}] 根能力数量不是 {required_count}：{kinds}")
        attributes = _fixed_attributes(roots)
        if "允许" in fixed_rule and not attributes <= allowed_attributes:
            problems.append(f"{section}[{content_id}] 固定属性越界：{sorted(attributes)}")
        if attributes & forbidden_attributes:
            problems.append(f"{section}[{content_id}] 固定属性被禁：{sorted(attributes & forbidden_attributes)}")
        for node in _walk(raw):
            ability = str(node.get("能力") or "")
            if ability in banned_abilities:
                problems.append(f"{section}[{content_id}] 出现禁术：{ability}")
    return problems
