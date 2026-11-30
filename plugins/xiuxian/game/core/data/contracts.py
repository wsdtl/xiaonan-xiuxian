"""JSON 数据微服务的稳定公共契约。"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import TypeAlias

JsonScalar: TypeAlias = None | bool | int | float | str
JsonValue: TypeAlias = JsonScalar | tuple["JsonValue", ...] | Mapping[str, "JsonValue"]

#: 允许为空的高阶敌人池：池名先登记、内容后写入（其余池为空即报错）。
ALLOWED_EMPTY_ENEMY_POOLS = frozenset(
    {
        "入微修士",
        "入微灵兽",
        "圆融修士",
        "圆融灵兽",
        "镇域修士",
        "镇域灵兽",
        "天灾修士",
        "天灾灵兽",
    }
)


class JsonDataError(ValueError):
    """正式数据不存在、越界或不符合 JSON 数据契约。"""


@dataclass(frozen=True)
class JsonDataStatus:
    root: Path
    loaded: bool
    document_count: int
    content_document_count: int
    entity_count: int
    pool_count: int


@dataclass(frozen=True)
class JsonEntity:
    """数据服务交付的稳定实体身份、来源和不可变正文。"""

    entity_id: str
    section: str
    number_category: str
    source_file: str
    directory_owner: str
    value: Mapping[str, JsonValue]


@dataclass(frozen=True)
class NumberPrefix:
    """编号前缀表的一行：分类成员、展示顺序与万珍殿上架的唯一来源。"""

    prefix: str
    subject: str
    category: str
    display_order: int | None
    wanzhen_listed: bool | None


__all__ = [
    "ALLOWED_EMPTY_ENEMY_POOLS",
    "JsonDataError",
    "JsonDataStatus",
    "JsonEntity",
    "JsonValue",
    "NumberPrefix",
]
