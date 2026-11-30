from __future__ import annotations

from plugins.xiuxian.game.core.database import replay_after_race

from collections.abc import Mapping

from plugins.xiuxian.game.core.asset import (
    AssetService,
    AssetStateError,
    InventoryAdjustment,
    InventoryChangeError,
    InventoryInsufficientError,
)
from plugins.xiuxian.game.core.character import (
    CharacterService,
    CharacterSpiritStoneInsufficientError,
    CharacterStateError,
)
from plugins.xiuxian.game.core.data import JsonDataError, JsonDataService, nonempty_text, positive_int
from plugins.xiuxian.game.core.database import (
    DatabaseService,
    IdempotencyConflictError,
    StateConflictError,
    TransactionCommand,
)
from plugins.xiuxian.game.core.item_catalog import (
    MATERIAL_CATEGORY_SET,
    ItemCatalogError,
    ItemCatalogService,
)
from plugins.xiuxian.game.core.location import LocationService

from .contracts import GiftError, GiftResult, GiftSendCommand
from .failures import (
    CategoryForbidden, CharacterMissing, DifferentPlaces, GiftAssetChanged, GiftRequestConflict, GiftSelf, GiftSyntax, GiftUnknown, GradeInvalid, GradeMissing, InvalidQuantity, ItemAmbiguous, ItemMissing, ItemShort, QuantityLimit, StonesShort, TargetAmbiguous, TargetMissing,
)


class GiftService:

    def __init__(
        self,
        data: JsonDataService,
        database: DatabaseService,
        location: LocationService,
        character: CharacterService,
        asset: AssetService,
        item_catalog: ItemCatalogService,
    ) -> None:
        self._data = data
        self._database = database
        self._location = location
        self._character = character
        self._asset = asset
        self._item_catalog = item_catalog
        self._initialized = False
        self._allowed: frozenset[str] = frozenset()
        self._maximum_quantity = 0

    def initialize(self) -> None:
        if self._initialized:
            raise RuntimeError("玩家赠送核心已经初始化")
        rules = self._data.dataset("赠送规则").get("玩家赠送")
        if not isinstance(rules, Mapping):
            raise JsonDataError("玩法/关系/赠送/规则/玩家赠送.json 必须是对象")
        allowed = rules.get("允许物品类别")
        if not isinstance(allowed, (list, tuple)) or not allowed:
            raise JsonDataError("玩家赠送.允许物品类别不能为空")
        self._allowed = frozenset(str(value) for value in allowed)
        self._maximum_quantity = _require_positive_int(
            rules.get("单次数量上限"), "玩家赠送.单次数量上限"
        )
        self._same_location_required = bool(rules.get("双方必须同地", True))
        self._initialized = True

    async def resolve_target(self, game_user_id: str, query: str) -> str:
        candidates = await self._location.nearby_players(game_user_id)
        ids = tuple(value.game_user_id for value in candidates.values)
        query = _require_text(query, "赠送目标")
        if query in ids:
            return query
        profiles = await self._character.public_profiles(ids)
        matches = tuple(value.game_user_id for value in profiles if value.name == query)
        if not matches:
            # 赠送不受距离限制：先按全局姓名找，也支持按用户编号点名。
            found = await self._character.find_by_name(query)
            if found:
                return found
            profiles = await self._character.public_profiles((query,))
            if profiles and profiles[0].name:
                return query
            raise TargetMissing()
        if len(matches) > 1:
            raise TargetAmbiguous()
        return matches[0]

    @replay_after_race("command")
    async def send(self, command: GiftSendCommand) -> GiftResult:
        self._require_initialized()
        sender = _require_text(command.game_user_id, "赠送者")
        target = _require_text(command.target_user_id, "接收者")
        request_id = _require_text(command.request_id, "请求编号")
        if sender == target:
            raise GiftSelf()
        if isinstance(command.spirit_stones, bool) or not isinstance(command.spirit_stones, int):
            raise InvalidQuantity()
        committed = await self._database.committed_transaction(sender, request_id)
        if committed is not None and committed.receipt.business_type != "玩家赠送":
            raise GiftRequestConflict()
        if committed is not None:
            self._check_replay(command, committed.payload)
            return self._result(committed.payload, replayed=True)
        try:
            profiles = await self._character.public_profiles((sender, target))
        except CharacterStateError as exc:
            raise GiftUnknown() from exc
        if {profile.game_user_id for profile in profiles} != {sender, target}:
            raise CharacterMissing()
        if self._same_location_required:
            first = await self._location.current(sender)
            second = await self._location.current(target)
            if not self._location.same_place(first, second):
                raise DifferentPlaces()
        if command.spirit_stones < 0:
            raise InvalidQuantity()
        if command.spirit_stones > 0:
            if command.item_id or command.grade_id or command.quantity:
                raise GiftSyntax()
            quantity = _bounded(command.spirit_stones, self._maximum_quantity)
            try:
                plan = await self._character.plan_spirit_stone_change(
                    sender, delta=-quantity
                )
                receive = await self._character.plan_spirit_stone_change(
                    target, delta=quantity
                )
            except CharacterSpiritStoneInsufficientError as exc:
                raise StonesShort(exc.available, exc.required) from exc
            except (CharacterStateError, AssetStateError) as exc:
                raise GiftUnknown() from exc
            kind, item_id, grade_id = "灵石", "", ""
            operations = (*plan.operations, *receive.operations)
        else:
            try:
                item = self._item_catalog.inspect(command.item_id)
            except ItemCatalogError as exc:
                raise ItemMissing() from exc
            if not (
                item.category in self._allowed
                or "基础物品" in self._allowed
                and item.category in MATERIAL_CATEGORY_SET
            ):
                raise CategoryForbidden()
            if not command.grade_id:
                raise GradeMissing()
            try:
                grade = self._asset.grade(command.grade_id)
            except InventoryChangeError as exc:
                raise GradeInvalid() from exc
            quantity = _bounded(command.quantity, self._maximum_quantity)
            try:
                outgoing = await self._asset.plan_inventory_changes(
                    sender,
                    (InventoryAdjustment(item.item_id, grade.grade_id, -quantity),),
                )
                incoming = await self._asset.plan_inventory_changes(
                    target,
                    (InventoryAdjustment(item.item_id, grade.grade_id, quantity),),
                )
            except InventoryInsufficientError as exc:
                raise ItemShort(exc.available, exc.required) from exc
            except AssetStateError as exc:
                raise GiftUnknown() from exc
            kind, item_id, grade_id = item.category, item.item_id, grade.grade_id
            operations = (*outgoing.operations, *incoming.operations)
        value = {
            "请求编号": request_id,
            "赠送者": sender,
            "接收者": target,
            "类别": kind,
            "数量": quantity,
            "物品编号": item_id,
            "品级": grade_id,
        }
        try:
            receipt = await self._database.commit(
                TransactionCommand(
                    sender,
                    request_id,
                    "玩家赠送",
                    tuple(operations),
                    value,
                )
            )
        except StateConflictError as exc:
            raise GiftAssetChanged() from exc
        except IdempotencyConflictError as exc:
            raise GiftRequestConflict() from exc
        return self._result(value, replayed=receipt.replayed)

    def _check_replay(self, command: GiftSendCommand, value: Mapping[str, object]) -> None:
        """只回放同一赠送意图；换接收者或内容不能冒用旧成功结果。"""
        if command.spirit_stones > 0:
            matches = (
                value.get("类别") == "灵石"
                and command.spirit_stones == value.get("数量")
                and not (command.item_id or command.grade_id or command.quantity)
            )
        else:
            try:
                item = self._item_catalog.inspect(command.item_id)
                grade = self._asset.grade(command.grade_id)
            except (ItemCatalogError, AssetStateError) as exc:
                raise GiftRequestConflict() from exc
            matches = (
                command.spirit_stones == 0
                and not isinstance(command.quantity, bool)
                and isinstance(command.quantity, int)
                and command.quantity == value.get("数量")
                and item.item_id == value.get("物品编号")
                and grade.grade_id == value.get("品级")
            )
        if command.target_user_id.strip() != value.get("接收者") or not matches:
            raise GiftRequestConflict()

    def _require_initialized(self) -> None:
        if not self._initialized:
            raise RuntimeError("玩家赠送核心尚未初始化")

    def _result(self, value: Mapping[str, object], *, replayed: bool) -> GiftResult:
        """把落库的赠送事实转成公共结果，并补上展示用的两个名字。

        物品名与品级名只由编号现取（不写进状态载荷）：载荷存事实，名字是投影。
        """

        item_id = str(value.get("物品编号") or "")
        grade_id = str(value.get("品级") or "")
        item_name = ""
        grade_name = ""
        try:
            item_name = self._item_catalog.inspect(item_id).name if item_id else ""
            grade_name = self._asset.grade(grade_id).name if grade_id else ""
        except (ItemCatalogError, AssetStateError, KeyError):
            pass
        return GiftResult(
            str(value["请求编号"]),
            str(value["赠送者"]),
            str(value["接收者"]),
            str(value["类别"]),
            int(value["数量"]),
            item_id,
            grade_id,
            replayed,
            item_name,
            grade_name,
        )


def _bounded(value: object, maximum: int) -> int:
    if (
        isinstance(value, bool)
        or not isinstance(value, int)
        or value < 1
        or value > maximum
    ):
        raise QuantityLimit(maximum)
    return value


def _require_positive_int(value: object, label: str) -> int:
    return positive_int(value, label, error=GiftError)


def _require_text(value: object, label: str) -> str:
    return nonempty_text(value, label, error=GiftError)
