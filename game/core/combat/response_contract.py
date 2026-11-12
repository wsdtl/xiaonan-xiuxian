"""启动期审计：所有战斗监听/主动技能必须带响应声明。

旧即时监听路径已经删除，缺响应ID的节点不能被静默放过。
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping

from .capabilities import CapabilityDeclaration

RESPONSE_MODES = ("结果窗口", "事件窗口")
#: 这些来源只能提供固定/常驻/链外效果，不得携带主动技能。
NON_CARD_SECTIONS = frozenset(
    {
        "武器",
        "器律",
        "兵势",
        "阵法",
        "丹药",
        "战场环境",
        "血脉",
        "伤势",
        "先天灵宝",
        "灵兽",
        "敌人",
        "多人",
    }
)


class ResponseContractError(ValueError):
    """战斗响应声明不完整。"""


def _walk(
    value: object,
    path: str,
    counts: dict[str, int],
    *,
    war_pill: bool = False,
    source_section: str = "",
) -> None:
    if isinstance(value, Mapping):
        if str(value.get("类型") or "") == "寄存战丹":
            war_pill = True
        ability = value.get("能力")
        if "极" in value and str(value.get("极")) not in ("普通", "极"):
            raise ResponseContractError(f"{path}：极标记非法")
        if ability == "监听事件":
            # 战丹、器律、战场环境与武器兵势都是链外来源：不读响应ID/响应方式，
            # 正式数据也不写（判据 战斗-174）。
            if not war_pill and source_section not in {"器律", "战场环境", "武器"}:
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
                    raise ResponseContractError(
                        f"{path}：监听事件仍带旧响应等级/结算阶段"
                    )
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
            _walk(
                child,
                f"{path}.{key}",
                counts,
                war_pill=war_pill,
                source_section=source_section,
            )
    elif isinstance(value, (list, tuple)):
        for index, child in enumerate(value):
            _walk(
                child,
                f"{path}[{index}]",
                counts,
                war_pill=war_pill,
                source_section=source_section,
            )


def _check_explicit_contract(
    node: Mapping[str, object], declaration: CapabilityDeclaration, path: str
) -> None:
    """卡牌显式写了九项字段时，必须与来源/类型推导一致。"""

    explicit_source = node.get("来源")
    if explicit_source is not None and str(explicit_source) != declaration.source:
        raise ResponseContractError(f"{path}：来源声明与所在数据不一致")
    explicit_type = node.get("类型")
    if explicit_type is not None and str(explicit_type) != declaration.type:
        raise ResponseContractError(f"{path}：类型声明与能力结构不一致")
    explicit_extreme = node.get("极")
    if explicit_extreme is not None and str(explicit_extreme) != declaration.extreme:
        raise ResponseContractError(f"{path}：极声明不一致")
    chain = node.get("入链")
    if chain is not None:
        if not isinstance(chain, Mapping):
            raise ResponseContractError(f"{path}：入链必须是对象")
        if bool(chain.get("自身可响应")) != declaration.self_respondable:
            raise ResponseContractError(f"{path}：自身可响应声明不一致")
        if str(chain.get("结算结构") or "") != declaration.chain_structure:
            raise ResponseContractError(f"{path}：结算结构声明不一致")
    cost = node.get("代价时点")
    if cost is not None and str(cost) != declaration.cost_timing:
        raise ResponseContractError(f"{path}：代价时点声明不一致")
    target = node.get("目标时点")
    if target is not None and str(target) != declaration.target_timing:
        raise ResponseContractError(f"{path}：目标时点声明不一致")
    death = node.get("死亡处理")
    if death is not None and str(death) != declaration.death_handling:
        raise ResponseContractError(f"{path}：死亡处理声明不一致")
    limits = node.get("次数")
    if limits is not None:
        if not isinstance(limits, Mapping):
            raise ResponseContractError(f"{path}：次数必须是对象")
        if any(key not in ("每链", "每回合", "每场") for key in limits):
            raise ResponseContractError(f"{path}：次数键非法")
        if any(
            not isinstance(value, int) or isinstance(value, bool) or value < 1
            for value in limits.values()
        ):
            raise ResponseContractError(f"{path}：次数必须是正整数")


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


def _walk_internal_modes(
    value: object, section: str, path: str, *, war_pill: bool = False
) -> None:
    if isinstance(value, Mapping):
        if str(value.get("类型") or "") == "寄存战丹":
            war_pill = True
        if (
            value.get("能力") == "监听事件"
            and not war_pill
            and section not in {"器律", "战场环境"}
        ):
            if str(value.get("响应方式") or "") != "事件窗口":
                raise ResponseContractError(
                    f"{path}：{section} 内部监听只能使用事件窗口"
                )
        for key, child in value.items():
            _walk_internal_modes(child, section, f"{path}.{key}", war_pill=war_pill)
    elif isinstance(value, (list, tuple)):
        for index, child in enumerate(value):
            _walk_internal_modes(child, section, f"{path}[{index}]", war_pill=war_pill)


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
        _walk(
            value,
            str(source),
            counts,
            source_section=str(getattr(entity, "section", "")),
        )
        section = str(getattr(entity, "section", ""))
        if section in NON_CARD_SECTIONS:
            _walk_item_abilities(value, str(source))
        if section not in {"功法", "真意"}:
            _walk_internal_modes(value, section, str(source))
    return counts
