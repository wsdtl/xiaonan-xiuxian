"""道侣使用的独立解析与转发：只读道侣使用档案，不读玩家使用档案。"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Protocol

from game.core.data import JsonDataError, JsonDataService, require_mapping, sequence
from game.core.item_catalog import ItemCatalogError, ItemCatalogService

from .contracts import (
    DaolvShiyongAction,
    DaolvShiyongError,
    DaolvShiyongResult,
)


class DaolvUsePorts(Protocol):
    """组合根注入的两个端口；本玩法不 import 别的 feature。"""

    async def medicine(
        self, game_user_id: str, request_id: str, medicine: str, grade: str
    ) -> object: ...

    async def law(
        self, game_user_id: str, request_id: str, law: str, slot: int
    ) -> object: ...


_TEXT_KEYS = (
    "标题",
    "错误标题",
    "错误状态",
    "写法",
    "不能使用",
    "突破提示",
    "不需要品级",
)

_EXECUTE_PREFIXES = {"10", "12", "70"}
_REDIRECT_PREFIX = "14"


class DaolvShiyongFeature:
    """道侣使用的一次解析与路由。"""

    def __init__(
        self, data: JsonDataService, items: ItemCatalogService, ports: DaolvUsePorts
    ) -> None:
        self._data = data
        self._items = items
        self._ports = ports
        self._text: dict[str, str] = {}
        self._rules: dict[str, Mapping[str, object]] = {}
        self._initialized = False

    def initialize(self) -> None:
        if self._initialized:
            raise RuntimeError("道侣使用玩法已经初始化")
        if not self._data.status().loaded:
            raise RuntimeError("JSON 数据微服务必须先于道侣使用玩法启动")
        if not self._items.status().initialized:
            raise RuntimeError("物品查询微服务必须先于道侣使用玩法启动")
        dataset = self._data.dataset("道侣使用规则")
        if not isinstance(dataset, Mapping) or len(dataset) != 1:
            raise JsonDataError("道侣使用规则必须是单份文档")
        document = require_mapping(next(iter(dataset.values())), "道侣使用规则")
        text = require_mapping(document.get("文本"), "道侣使用规则.文本")
        self._text = {}
        for key in _TEXT_KEYS:
            value = str(text.get(key) or "").strip()
            if not value:
                raise JsonDataError(f"道侣使用规则.文本缺少：{key }")
            self._text[key] = value
        rows = sequence(document.get("使用方式"), "道侣使用规则.使用方式")
        if not rows:
            raise JsonDataError("道侣使用规则.使用方式不能为空")
        rules: dict[str, Mapping[str, object]] = {}
        for index, raw in enumerate(rows):
            row = require_mapping(raw, f"道侣使用规则.使用方式[{index }]")
            prefix = str(row.get("前缀") or "").strip()
            mode = str(row.get("方式") or "").strip()
            if prefix not in _EXECUTE_PREFIXES | {_REDIRECT_PREFIX}:
                raise JsonDataError(f"道侣使用规则不能登记该前缀：{prefix }")
            if prefix in rules:
                raise JsonDataError(f"道侣使用规则前缀重复：{prefix }")
            if mode not in {"执行", "重定向"}:
                raise JsonDataError(f"道侣使用规则方式不合法：{prefix } {mode }")
            if mode == "执行":
                result = str(row.get("结果") or "").strip()
                if prefix in {"10", "12"} and result != "medicine":
                    raise JsonDataError(f"道侣使用规则 {prefix } 只能是丹药")
                if prefix == "70" and result != "law":
                    raise JsonDataError("道侣使用规则 70 只能是器律")
                grade = str(row.get("品级") or "").strip()
                if prefix in {"10", "12"} and grade != "可选":
                    raise JsonDataError(f"道侣使用规则 {prefix } 品级必须是可选")
                if prefix == "70" and grade != "不需要":
                    raise JsonDataError("道侣使用规则 70 品级必须是不需要")
            else:
                title = str(row.get("标题") or "").strip()
                message = str(row.get("提示") or "").strip()
                actions = []
                for action in sequence(row.get("帮助"), f"道侣使用规则.{prefix }.帮助"):
                    entry = require_mapping(action, f"道侣使用规则.{prefix }.帮助[]")
                    label = str(entry.get("名称") or "").strip()
                    command = str(entry.get("命令") or "").strip()
                    if not label or not command:
                        raise JsonDataError(f"道侣使用规则 {prefix } 帮助动作不完整")
                    actions.append(DaolvShiyongAction(label, command))
                if not title or not message or not actions:
                    raise JsonDataError(f"道侣使用规则 {prefix } 重定向不完整")
                row = dict(row)
                row["_标题"] = title
                row["_提示"] = message
                row["_帮助"] = tuple(actions)
            rules[prefix] = row
        self._rules = rules
        self._initialized = True

    def status(self) -> bool:
        return self._initialized

    def copy(self, key: str) -> str:
        self._require_initialized()
        value = self._text.get(key)
        if not value:
            raise RuntimeError(f"道侣使用规则缺少文本：{key }")
        return value

    async def use(
        self, game_user_id: str, request_id: str, raw_message: str
    ) -> DaolvShiyongResult:
        self._require_initialized()
        parts = str(raw_message or "").split()
        if not parts or len(parts) > 2:
            raise DaolvShiyongError(self.copy("写法"))
        ref = _parse_ref(parts[0])
        try:
            detail = self._items.inspect_entity(ref.item)
        except ItemCatalogError as exc:
            raise DaolvShiyongError(str(exc)) from exc
        item_id = detail.item_id
        rule = self._rules.get(item_id[:2])
        if rule is None:
            raise DaolvShiyongError(self.copy("不能使用"))
        mode = str(rule.get("方式") or "")
        if mode == "重定向":
            if len(parts) != 1:
                raise DaolvShiyongError(self.copy("写法"))
            return DaolvShiyongResult(
                "redirect",
                title=str(rule.get("_标题") or ""),
                message=str(rule.get("_提示") or ""),
                actions=tuple(rule.get("_帮助") or ()),
            )
        prefix = item_id[:2]
        if prefix in {"10", "12"}:
            if len(parts) != 1:
                raise DaolvShiyongError(self.copy("写法"))
            try:
                result = await self._ports.medicine(
                    game_user_id, request_id, item_id, ref.grade
                )
            except (ValueError, RuntimeError) as exc:
                raise DaolvShiyongError(str(exc)) from exc
            return DaolvShiyongResult("medicine", medicine=result)
        if len(parts) != 2 or not parts[1].isdecimal() or int(parts[1]) < 1:
            raise DaolvShiyongError(self.copy("写法"))
        if ref.grade:
            raise DaolvShiyongError(self.copy("不需要品级"))
        try:
            result = await self._ports.law(
                game_user_id, request_id, item_id, int(parts[1])
            )
        except (ValueError, RuntimeError) as exc:
            raise DaolvShiyongError(str(exc)) from exc
        return DaolvShiyongResult("law", law=result)

    def _require_initialized(self) -> None:
        if not self._initialized:
            raise RuntimeError("道侣使用玩法尚未初始化")


def _parse_ref(value: str):
    from game.features.presentation import parse_item_ref

    try:
        return parse_item_ref(value)
    except ValueError as exc:
        raise DaolvShiyongError("物品写法不可用") from exc


__all__ = ["DaolvShiyongFeature", "DaolvUsePorts"]
