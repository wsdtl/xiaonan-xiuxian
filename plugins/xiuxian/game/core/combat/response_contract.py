"""启动期审计：所有战斗监听/主动技能必须带响应声明。

响应节点必须声明响应ID；缺失时明确拒绝。
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping

from plugins.xiuxian.game.core.data import JsonDataService

from .capabilities import is_active_node_type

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
            raise ResponseContractError(f"{path}:极标记非法")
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
                    raise ResponseContractError(f"{path}:监听事件缺少合法响应ID")
                mode = str(value.get("响应方式") or "")
                if mode not in RESPONSE_MODES:
                    raise ResponseContractError(f"{path}:监听事件响应方式非法")
                if "响应等级" in value or "结算阶段" in value:
                    raise ResponseContractError(
                        f"{path}:监听事件仍带旧响应等级/结算阶段"
                    )
            counts["监听事件"] += 1
        elif is_active_node_type(value.get("类型")):
            response_id = value.get("响应ID")
            if (
                not isinstance(response_id, int)
                or isinstance(response_id, bool)
                or not 1 <= response_id <= 99999
            ):
                raise ResponseContractError(f"{path}:主动技能缺少合法响应ID")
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
                    f"{path}:{section} 内部监听只能使用事件窗口"
                )
        for key, child in value.items():
            _walk_internal_modes(child, section, f"{path}.{key}", war_pill=war_pill)
    elif isinstance(value, (list, tuple)):
        for index, child in enumerate(value):
            _walk_internal_modes(child, section, f"{path}[{index}]", war_pill=war_pill)


def _walk_item_abilities(value: object, path: str) -> None:
    if isinstance(value, Mapping):
        if is_active_node_type(value.get("类型")):
            raise ResponseContractError(f"{path}:该来源不能携带主动技能")
        for key, child in value.items():
            _walk_item_abilities(child, f"{path}.{key}")
    elif isinstance(value, (list, tuple)):
        for index, child in enumerate(value):
            _walk_item_abilities(child, f"{path}[{index}]")


def audit_response_contract(
    data: JsonDataService, entities: Iterable[object]
) -> dict[str, int]:
    """遍历数据实体；返回监听/主动技能计数。"""

    counts = {"监听事件": 0, "主动技能": 0}
    card_sections = data.build_card_sections()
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
        if section in NON_CARD_SECTIONS or section == "真意":
            _walk_item_abilities(value, str(source))
        if section not in card_sections:
            _walk_internal_modes(value, section, str(source))
    return counts
