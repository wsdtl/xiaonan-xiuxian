"""道侣使用的独立解析与转发：只读道侣使用档案，不读玩家使用档案。"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Protocol

from plugins.xiuxian.game.core.data import JsonDataError, JsonDataService, require_mapping, sequence, strict_text
from plugins.xiuxian.game.core.item_catalog import ItemCatalogService, ItemNameAmbiguousError, ItemNotFoundError

from .failures import (
    ItemAmbiguous, CompanionUseRequestConflict, CompanionUseUnknown, ExtraGrade, InvalidGrade, InvalidSlot, ItemMissing, NoCompanion, NoLaw, NoMedicine, ResourceFull, Syntax, Unsupported,
)
from .contracts import (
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
        grades = tuple(str(value).strip() for value in sequence(document.get("品级取值"), "道侣使用规则.品级取值"))
        if not grades or any(not value for value in grades):
            raise JsonDataError("道侣使用规则.品级取值不能为空")
        rows = sequence(document.get("使用方式"), "道侣使用规则.使用方式")
        if not rows:
            raise JsonDataError("道侣使用规则.使用方式不能为空")
        rules: dict[str, Mapping[str, object]] = {}
        for index, raw in enumerate(rows):
            row = require_mapping(raw, f"道侣使用规则.使用方式[{index }]")
            prefix = str(row.get("前缀") or "").strip()
            mode = str(row.get("方式") or "").strip()
            if prefix not in _EXECUTE_PREFIXES | {_REDIRECT_PREFIX}:
                raise JsonDataError(f"道侣使用规则不能登记该前缀:{prefix }")
            if prefix in rules:
                raise JsonDataError(f"道侣使用规则前缀重复:{prefix }")
            expected_mode = "执行" if prefix in _EXECUTE_PREFIXES else "重定向"
            if mode != expected_mode:
                raise JsonDataError(f"道侣使用规则 {prefix} 只能是{expected_mode}")
            if mode == "执行":
                grade = str(row.get("品级") or "").strip()
                if grade not in grades:
                    raise JsonDataError(f"道侣使用规则 {prefix } 品级不合法:{grade }")
            else:
                help_field = f"道侣使用规则.{prefix}.帮助"
                commands = tuple(
                    strict_text(command, f"{help_field}[]")
                    for command in sequence(row.get("帮助"), help_field)
                )
                if not commands:
                    raise JsonDataError(f"道侣使用规则 {prefix} 重定向不完整")
                row = {**row, "帮助": commands}
            rules[prefix] = row
        self._rules = rules
        self._initialized = True

    def status(self) -> bool:
        return self._initialized

    async def use(
        self, game_user_id: str, request_id: str, raw_message: str
    ) -> DaolvShiyongResult:
        self._require_initialized()
        parts = str(raw_message or "").split()
        if not parts or len(parts) > 2:
            raise DaolvShiyongError("道侣使用参数不合法", code="syntax")
        ref = _parse_ref(parts[0])
        try:
            detail = self._items.inspect_entity(ref.item)
        except ItemNotFoundError as exc:
            raise DaolvShiyongError(str(exc), code="unknown_item") from exc
        except ItemNameAmbiguousError as exc:
            raise DaolvShiyongError(str(exc), code="ambiguous_item") from exc
        item_id = detail.item_id
        rule = self._rules.get(item_id[:2])
        if rule is None:
            raise DaolvShiyongError("物品不适用于道侣", code="unsupported")
        mode = str(rule.get("方式") or "")
        if mode == "重定向":
            if len(parts) != 1:
                raise DaolvShiyongError("道侣使用参数不合法", code="syntax")
            return DaolvShiyongResult(
                "redirect",
                commands=tuple(rule["帮助"]),
            )
        prefix = item_id[:2]
        if prefix in {"10", "12"}:
            if len(parts) != 1:
                raise DaolvShiyongError("道侣使用参数不合法", code="syntax")
            result = await self._ports.medicine(game_user_id, request_id, item_id, ref.grade)
            return DaolvShiyongResult("medicine", medicine=result)
        if len(parts) != 2 or not parts[1].isdecimal():
            raise DaolvShiyongError("道侣使用参数不合法", code="syntax")
        try:
            slot = int(parts[1])
        except ValueError as exc:
            raise DaolvShiyongError("道侣使用参数不合法", code="syntax") from exc
        if slot < 1:
            raise DaolvShiyongError("道侣使用参数不合法", code="syntax")
        if ref.grade:
            raise DaolvShiyongError("器律不接受品级", code="extra_grade")
        result = await self._ports.law(game_user_id, request_id, item_id, slot)
        return DaolvShiyongResult("law", law=result)

    def _require_initialized(self) -> None:
        if not self._initialized:
            raise RuntimeError("道侣使用玩法尚未初始化")


def _parse_ref(value: str):
    from plugins.xiuxian.game.features.presentation import parse_item_ref

    try:
        return parse_item_ref(value)
    except ValueError as exc:
        raise DaolvShiyongError("物品写法不可用", code="syntax") from exc


__all__ = ["DaolvShiyongFeature", "DaolvUsePorts"]
