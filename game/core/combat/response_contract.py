"""启动期审计：所有战斗监听/主动技能必须带响应声明。

旧即时监听路径已经删除，缺响应ID的节点不能被静默放过。
"""
from __future__ import annotations

from collections.abc import Iterable, Mapping

RESPONSE_MODES = ("结果窗口", "事件窗口")


class ResponseContractError(ValueError):
    """战斗响应声明不完整。"""


def _walk(value: object, path: str, counts: dict[str, int]) -> None:
    if isinstance(value, Mapping):
        ability = value.get("能力")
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


def audit_response_contract(entities: Iterable[object]) -> dict[str, int]:
    """遍历数据实体；返回监听/主动技能计数。"""

    counts = {"监听事件": 0, "主动技能": 0}
    for entity in entities:
        value = getattr(entity, "value", None)
        source = getattr(entity, "source_file", "") or getattr(entity, "entity_id", "")
        if value is None:
            continue
        _walk(value, str(source), counts)
    return counts
