"""启动期审计：所有战斗监听/主动技能必须带响应声明。

旧即时监听路径已经删除，缺响应ID的节点不能被静默放过。
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping

from .capabilities import CapabilityDeclaration

RESPONSE_MODES = ("结果窗口", "事件窗口")
#: 这些来源只能提供固定/常驻/链外效果，不得携带主动技能。
NON_CARD_SECTIONS = frozenset(
    {"武器", "器律", "阵法", "丹药", "战场环境", "血脉", "伤势", "先天灵宝"}
)


class ResponseContractError(ValueError):
    """战斗响应声明不完整。"""


def _walk(value: object, path: str, counts: dict[str, int]) -> None:
    if isinstance(value, Mapping):
        ability = value.get("能力")
        if "极" in value and str(value.get("极")) not in ("普通", "极"):
            raise ResponseContractError(f"{path}：极标记非法")
        if ability == "监听事件":
            response_id = value.get("响应ID")
            if (
                not isinstance(response_id, int)
                or isinstance(response_id, bool)
                or not 1 <= response_id <= 99999
            ):
                raise ResponseContractError(f"{path}：监听事件缺少合法响应ID")
            mode = str(value.get("响应方式") or "")
            if mode not in RESPONSE_MODES:
                raise ResponseContractError(f"{path}：监听事件响应方式非法")
            if "响应等级" in value or "结算阶段" in value:
                raise ResponseContractError(f"{path}：监听事件仍带旧响应等级/结算阶段")
            counts["监听事件"] += 1
        elif ability == "主动技能":
            response_id = value.get("响应ID")
            if (
                not isinstance(response_id, int)
                or isinstance(response_id, bool)
                or not 1 <= response_id <= 99999
            ):
                raise ResponseContractError(f"{path}：主动技能缺少合法响应ID")
            counts["主动技能"] += 1
        for key, child in value.items():
            _walk(child, f"{path}.{key}", counts)
    elif isinstance(value, (list, tuple)):
        for index, child in enumerate(value):
            _walk(child, f"{path}[{index}]", counts)


def _capability_for(
    section: str, node: Mapping[str, object], path: str
) -> CapabilityDeclaration | None:
    ability = node.get("能力")
    extreme = str(node.get("极") or "普通")
    response_id = node.get("响应ID")
    if section == "功法" and ability == "主动技能":
        normal = extreme == "普通"
        return CapabilityDeclaration(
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
    if section == "功法" and ability == "监听事件":
        return CapabilityDeclaration(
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
    if section == "真意" and ability == "监听事件":
        return CapabilityDeclaration(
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
    return None


def _walk_capabilities(
    value: object, section: str, path: str, counts: dict[str, int]
) -> None:
    if isinstance(value, Mapping):
        if section == "真意" and value.get("能力") == "主动技能":
            raise ResponseContractError(
                f"{path}：真意只能携带应式监听，不能携带主动技能"
            )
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


def _walk_internal_modes(value: object, section: str, path: str) -> None:
    if isinstance(value, Mapping):
        if value.get("能力") == "监听事件":
            if str(value.get("响应方式") or "") != "事件窗口":
                raise ResponseContractError(
                    f"{path}：{section} 内部监听只能使用事件窗口"
                )
        for key, child in value.items():
            _walk_internal_modes(child, section, f"{path}.{key}")
    elif isinstance(value, (list, tuple)):
        for index, child in enumerate(value):
            _walk_internal_modes(child, section, f"{path}[{index}]")


def _walk_item_abilities(value: object, path: str) -> None:
    if isinstance(value, Mapping):
        if value.get("能力") == "主动技能":
            raise ResponseContractError(f"{path}：该来源不能携带主动技能")
        for key, child in value.items():
            _walk_item_abilities(child, f"{path}.{key}")
    elif isinstance(value, (list, tuple)):
        for index, child in enumerate(value):
            _walk_item_abilities(child, f"{path}[{index}]")


def audit_response_contract(entities: Iterable[object]) -> dict[str, int]:
    """遍历数据实体；返回监听/主动技能计数。"""

    counts = {"监听事件": 0, "主动技能": 0}
    for entity in entities:
        value = getattr(entity, "value", None)
        source = getattr(entity, "source_file", "") or getattr(entity, "entity_id", "")
        if value is None:
            continue
        _walk(value, str(source), counts)
        section = str(getattr(entity, "section", ""))
        if section in NON_CARD_SECTIONS:
            _walk_item_abilities(value, str(source))
        if section not in {"功法", "真意"}:
            _walk_internal_modes(value, section, str(source))
    return counts
