"""战斗展示文本的公共词表：事件短语与基础属性。

唯一来源是正式数据：事件短语读 `战斗/展示/事件短语.json`，基础属性读
`角色/规则/主体/人物.json` 的 `基础属性`。战斗核心启动时按数据集读入并
`configure`，卡面渲染器（`card_text`）与武器卡面（`item_catalog.weapon_text`）
都只查这里，不再各自维护一份。

渲染器本身不读文件：没接线时词表为空，认不出的措辞由各自的未支持留痕照旧暴露。
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from types import MappingProxyType

_EVENT_PHRASES: Mapping[str, str] = MappingProxyType({})
_BASE_ATTRIBUTES: frozenset[str] = frozenset()
_TAG_PHRASES: Mapping[str, str] = MappingProxyType({})


def configure(
    *,
    event_phrases: Mapping[str, object],
    base_attributes: Iterable[object],
    tag_phrases: Mapping[str, object] | None = None,
) -> None:
    """装入展示词表；只接受非空字符串键值。

    `tag_phrases` 是事件标签的玩家说法（如 `炎帝回尺` -> 「这一下出自焰分噬浪尺」）。
    它可缺省：缺省时标签按原名加方括号显示，行为与加词表前一致。
    """

    if not isinstance(event_phrases, Mapping) or not event_phrases:
        raise ValueError("展示.事件短语必须是非空对象")
    phrases: dict[str, str] = {}
    for event, phrase in event_phrases.items():
        name = str(event or "")
        text = str(phrase or "")
        if not name or not text:
            raise ValueError("展示.事件短语的键和值必须是非空字符串")
        phrases[name] = text

    names: list[str] = []
    for raw in base_attributes:
        name = str(raw or "")
        if not name:
            raise ValueError("展示.基础属性必须是非空字符串")
        if name in names:
            raise ValueError(f"展示.基础属性重复:{name}")
        names.append(name)
    if not names:
        raise ValueError("展示.基础属性不能为空")

    tags: dict[str, str] = {}
    for tag, phrase in (tag_phrases or {}).items():
        name = str(tag or "")
        text = str(phrase or "")
        if name and text:
            tags[name] = text

    global _EVENT_PHRASES, _BASE_ATTRIBUTES, _TAG_PHRASES
    _EVENT_PHRASES = MappingProxyType(phrases)
    _BASE_ATTRIBUTES = frozenset(names)
    _TAG_PHRASES = MappingProxyType(tags)


def tag_phrase(tag: object) -> str | None:
    """事件标签 -> 玩家说法；未登记返回 None（由调用方保留原标签名）。"""

    return _TAG_PHRASES.get(str(tag or ""))


def event_phrase(event: object) -> str | None:
    """事件名 -> 玩家读的时机短语；未登记返回 None（由调用方留痕）。"""

    return _EVENT_PHRASES.get(str(event or ""))


def is_base_attribute(name: object) -> bool:
    """是否六项基础属性之一；非基础属性在卡面写百分点。"""

    return str(name) in _BASE_ATTRIBUTES


__all__ = ["configure", "event_phrase", "is_base_attribute"]
