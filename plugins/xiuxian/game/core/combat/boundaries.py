"""战斗来源能力边界审计。"""

from __future__ import annotations

from collections.abc import Iterable, Mapping

from .capabilities import split_node_type


class BoundaryError(ValueError):
    """来源能力越界。"""


def _walk(
    value: object, section: str, source: str, rules: Mapping[str, object]
) -> None:
    if isinstance(value, Mapping):
        node_type = str(value.get("类型") or "")
        if node_type:
            # 类型字段（主动/应对/应式/极x）拆出类型轴，极不影响边界审计。
            kind = split_node_type(node_type)[0]
        else:
            ability = str(value.get("能力") or "")
            kind = {"固定属性加成": "固定加成"}.get(ability, ability)
        allowed = rules.get("允许") or ()
        forbidden = rules.get("禁止") or ()
        if kind in forbidden:
            raise BoundaryError(f"{source}:{section} 禁止携带 {kind}")
        if kind in allowed:
            pass
        for key, child in value.items():
            _walk(child, section, f"{source}.{key}", rules)
    elif isinstance(value, (list, tuple)):
        for index, child in enumerate(value):
            _walk(child, section, f"{source}[{index}]", rules)


def audit_source_boundaries(
    entities: Iterable[object], mapping: Mapping[str, object]
) -> None:
    table = mapping.get("来源") or {}
    if not isinstance(table, Mapping):
        raise BoundaryError("战斗能力边界缺少来源表")
    for entity in entities:
        section = str(getattr(entity, "section", ""))
        rules = table.get(section)
        if not isinstance(rules, Mapping):
            continue
        value = getattr(entity, "value", None)
        source = getattr(entity, "source_file", "") or getattr(entity, "entity_id", "")
        if value is not None:
            _walk(value, section, str(source), rules)
