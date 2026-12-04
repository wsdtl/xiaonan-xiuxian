"""面向其他游戏服务的只读物品查询索引。"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Callable, Mapping
from types import MappingProxyType

from plugins.xiuxian.game.core.data import JsonDataError, JsonDataService, strict_text

from ..service_base import InitializedService
from ..data import playable_category
from .contracts import (
    ItemCatalogStatus,
    ItemDetail,
    ItemNameAmbiguousError,
    ItemNotFoundError,
    ItemSummary,
)

ITEM_SECTION = "基础物品"
_ENTITY_FIELDS = {
    "人物状态": ("可转入", "附近公开"),
    "伤势": ("来源类别", "伤势状态", "叠加", "治疗"),
    "先天灵宝": ("权柄", "规则介入"),
    "功法": ("属性构成", "功法类型", "能力"),
    "器律": ("属性构成", "器阶", "能力"),
    "境界": ("等级下限", "等级上限", "下一境界"),
    "战场环境": ("阶段",),
    "丹药": ("强度", "材料", "效果", "无品级"),
    "真意": ("属性构成", "能力"),
    "道侣": ("性别", "种族", "结交", "等级", "武器"),
    "阵法": ("品级",),
    "种族": ("寿元系数",),
    "构筑": ("功法", "真意", "建议种族"),
    "血脉": ("类别", "能力", "条件", "判定", "形态", "能觉醒", "负面"),
    "武器": ("攻魂系数", "效果", "兵势"),
}


class ItemCatalogService(InitializedService):
    """启动时从 JSON 快照建立正式编号实体的编号和名称索引。"""

    def __init__(self, data: JsonDataService) -> None:
        super().__init__(
            "物品查询微服务尚未初始化",
            "物品查询微服务已经初始化",
        )
        self._data = data
        self._items: dict[str, ItemDetail] = {}
        self._entities: dict[str, ItemDetail] = {}
        self._names: dict[str, tuple[ItemSummary, ...]] = {}
        self._entity_names: dict[str, tuple[ItemSummary, ...]] = {}
        self._categories: dict[str, tuple[ItemSummary, ...]] = {}

    def initialize(self) -> ItemCatalogStatus:
        self._require_uninitialized()
        if not self._data.status().loaded:
            raise RuntimeError("JSON 数据微服务必须先于物品查询微服务启动")

        by_name: dict[str, list[ItemSummary]] = defaultdict(list)
        by_category: dict[str, list[ItemSummary]] = defaultdict(list)
        entity_by_name: dict[str, list[ItemSummary]] = defaultdict(list)
        for record in self._data.numbered_entities():
            item_id = record.entity_id
            value = record.value
            name = _required_text(value.get("名称"), f"{record.section} {item_id}.名称")
            description = str(value.get("说明") or "").strip()
            _validate_description(description, f"{record.section} {item_id}.说明")
            category = playable_category(record.number_category)
            section = playable_category(record.section)
            selected = _ENTITY_FIELDS.get(section, ())
            detail = ItemDetail(
                item_id=item_id,
                category=category,
                name=name,
                description=description,
                fields=MappingProxyType(
                    {
                        str(key): raw
                        for key in selected
                        if key in value and key not in {"编号", "名称", "说明"}
                        for raw in (value[key],)
                    }
                ),
                section=section,
                picture=str(value.get("图片") or ""),
            )
            if item_id in self._entities:
                raise JsonDataError(f"正式编号重复:{item_id}")
            self._entities[item_id] = detail
            summary = ItemSummary(item_id, category, name, section)
            entity_by_name[_normalize(name)].append(summary)
            if section == ITEM_SECTION:
                self._items[item_id] = detail
                by_name[_normalize(name)].append(summary)
                by_category[category].append(summary)

        self._names = {
            key: tuple(sorted(values, key=lambda item: item.item_id))
            for key, values in by_name.items()
        }
        self._entity_names = {
            key: tuple(sorted(values, key=lambda item: (item.section, item.item_id)))
            for key, values in entity_by_name.items()
        }
        self._categories = {
            key: tuple(sorted(values, key=lambda item: item.item_id))
            for key, values in by_category.items()
        }
        self._initialized = True
        return self.status()

    def status(self) -> ItemCatalogStatus:
        return ItemCatalogStatus(
            initialized=self._initialized,
            item_count=len(self._items),
            category_counts=MappingProxyType(
                {category: len(items) for category, items in sorted(self._categories.items())}
            ),
        )

    def get(self, item_id: str) -> ItemDetail:
        self._require_initialized()
        key = str(item_id or "").strip()
        detail = self._items.get(key)
        if detail is None:
            raise ItemNotFoundError(f"未找到物品编号:{key or '<空>'}")
        return detail

    def find_by_name(self, name: str) -> tuple[ItemSummary, ...]:
        self._require_initialized()
        return self._names.get(_normalize(name), ())

    def inspect(self, identifier: str) -> ItemDetail:
        return self._lookup(
            identifier,
            table=self._items,
            by_name=self.find_by_name,
            empty="物品编号或名称不能为空",
            missing="未找到物品",
        )

    def inspect_entity(self, identifier: str) -> ItemDetail:
        """按正式编号或名称查看任意编号实体。"""

        return self._lookup(
            identifier,
            table=self._entities,
            by_name=self.find_entities_by_name,
            empty="编号或名称不能为空",
            missing="未找到编号或名称",
            collapse_whitespace=True,
        )

    def _lookup(
        self,
        identifier: str,
        *,
        table: Mapping[str, ItemDetail],
        by_name: Callable[[str], tuple[ItemSummary, ...]],
        empty: str,
        missing: str,
        collapse_whitespace: bool = False,
    ) -> ItemDetail:
        """按编号直取，退化为按名称找唯一项；两套表共用这一段。"""

        self._require_initialized()
        query = str(identifier or "").strip()
        if collapse_whitespace:
            query = " ".join(str(identifier or "").split())
        if not query:
            raise ItemNotFoundError(empty)
        if query in table:
            return table[query]
        candidates = by_name(query)
        if not candidates:
            raise ItemNotFoundError(f"{missing}:{query}")
        if len(candidates) > 1:
            raise ItemNameAmbiguousError(query, candidates)
        return table[candidates[0].item_id]

    def find_entities_by_name(self, name: str) -> tuple[ItemSummary, ...]:
        self._require_initialized()
        return self._entity_names.get(_normalize(name), ())

    def category(self, category: str) -> tuple[ItemSummary, ...]:
        self._require_initialized()
        return self._categories.get(str(category or "").strip(), ())


def _normalize(value: object) -> str:
    return "".join(str(value or "").split()).casefold()


def _required_text(value: object, path: str) -> str:
    # 本域文案是“必须是非空文本”，所以走 strict_text；代转口径与原来一致。
    return strict_text(str(value or ""), path, error=JsonDataError)


def _validate_description(value: str, path: str) -> None:
    """说明是玩家可见正文：禁止半句和重复标点，避免查看页出现空泛描述。"""

    if not value:
        raise JsonDataError(f"{path}必须是非空文本")
    if "，，" in value or "，。" in value or value.endswith(("，", "；")):
        raise JsonDataError(f"{path}存在未完成的句子")


__all__ = ["ITEM_SECTION", "ItemCatalogService"]
