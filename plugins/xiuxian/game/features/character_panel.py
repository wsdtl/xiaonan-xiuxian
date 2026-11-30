"""人物/道侣面板与活动结算页共用的资源表只读视图。

资源集合、展示顺序与上限属性只有一个来源：`战斗/定义/资源.json`。
本模块把该表解释成冻结的展示行：命令层只负责按行画控件，不再自行读 JSON，
也不再把资源表的字段校验抄第二份。
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from plugins.xiuxian.game.core.data import (
    JsonDataService,
    boolean,
    nonnegative_int,
    require_mapping,
    resource_cap_attribute,
    resource_definitions,
)

#: 资源表的唯一来源；报错文案保持与命令层原样一致。
RESOURCE_TABLE_LABEL = "战斗/定义/资源.json"
#: 人物基础属性的来源数据集。
CHARACTER_RULES_DATASET = "角色规则"


@dataclass(frozen=True)
class ResourceField:
    """一行资源：名称与它声明的上限属性；没有上限属性时是空串。"""

    name: str
    cap_attribute: str = ""


@dataclass(frozen=True)
class ResourcePanel:
    """按 `展示顺序` 排好的资源行；未登记的资源由调用方按传入顺序追加。"""

    rows: tuple[ResourceField, ...]
    cap_attributes: tuple[str, ...] = ()
    hidden_names: frozenset[str] = frozenset()

    def fields(
        self,
        values: Mapping[str, object] | Sequence[tuple[str, object]],
    ) -> tuple[ResourceField, ...]:
        """要展示的资源：表内按 `展示顺序`，未登记的资源按传入顺序追加。"""

        names = tuple(values)
        known = self.hidden_names.union(row.name for row in self.rows)
        return tuple(row for row in self.rows if row.name in names) + tuple(
            ResourceField(str(name)) for name in names if str(name) not in known
        )

    def base_attribute_names(
        self, person_rules: Mapping[str, object]
    ) -> tuple[str, ...]:
        """基础属性里不作为资源条展示的那几项；集合来自 人物.json.基础属性。"""

        caps = frozenset(self.cap_attributes)
        return tuple(
            name
            for name in (person_rules.get("基础属性") or ())
            if str(name) not in caps
        )


def load_resource_panel(definitions: Mapping[str, object]) -> ResourcePanel:
    """把资源表解释成展示行；`是否展示` 为假的资源不进面板。"""

    table = require_mapping(definitions, RESOURCE_TABLE_LABEL)
    rows: dict[str, ResourceField] = {}
    ordered: list[tuple[int, str]] = []
    for name, raw in table.items():
        entry = require_mapping(raw, f"资源.{name }")
        row = ResourceField(str(name), resource_cap_attribute(entry))
        rows[row.name] = row
        if boolean(entry.get("是否展示"), f"资源.{name }.是否展示"):
            ordered.append(
                (
                    nonnegative_int(entry.get("展示顺序"), f"资源.{name }.展示顺序"),
                    row.name,
                )
            )
    ordered.sort(key=lambda item: item[0])
    return ResourcePanel(
        rows=tuple(rows[name] for _order, name in ordered),
        cap_attributes=tuple(row.cap_attribute for row in rows.values()),
        hidden_names=frozenset(rows).difference(name for _order, name in ordered),
    )


@dataclass(frozen=True)
class CharacterPanel:
    """人物/道侣面板的只读展示数据：资源行与基础属性名。"""

    resources: ResourcePanel
    base_attributes: tuple[str, ...] = ()


def character_panel(data: JsonDataService) -> CharacterPanel:
    """按正式 JSON 组装人物面板；资源顺序与上限属性由资源表唯一解释。"""

    resources = load_resource_panel(resource_definitions(data))
    rules = data.dataset(CHARACTER_RULES_DATASET).get("人物") or {}
    return CharacterPanel(
        resources=resources,
        base_attributes=resources.base_attribute_names(
            require_mapping(rules, "角色规则.人物")
        ),
    )


__all__ = [
    "CHARACTER_RULES_DATASET",
    "RESOURCE_TABLE_LABEL",
    "CharacterPanel",
    "ResourceField",
    "ResourcePanel",
    "character_panel",
    "load_resource_panel",
]
