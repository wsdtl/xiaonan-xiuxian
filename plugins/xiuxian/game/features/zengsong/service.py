from __future__ import annotations

from dataclasses import dataclass


from plugins.xiuxian.game.core.asset import AssetService
from plugins.xiuxian.game.core.character import CharacterService, CharacterStateError
from plugins.xiuxian.game.core.gift import GiftError, GiftResult, GiftSendCommand, GiftService
from plugins.xiuxian.game.core.gift.failures import (
    CategoryForbidden, CharacterMissing, DifferentPlaces, GiftAssetChanged, GiftRequestConflict, GiftSelf, GiftSyntax, GiftUnknown, GradeInvalid, GradeMissing, InvalidQuantity, ItemAmbiguous, ItemMissing, ItemShort, QuantityLimit, StonesShort, TargetAmbiguous, TargetMissing,
)
from plugins.xiuxian.game.core.item_catalog import (
    ItemCatalogService,
    ItemNameAmbiguousError,
    ItemNotFoundError,
)
from plugins.xiuxian.game.core.location import LocationError
from plugins.xiuxian.game.features.presentation import ItemRefError, parse_item_ref


@dataclass(frozen=True)
class GiftEntry:
    """一次赠送根命令的结果；分支与参数合规由玩法判定。"""

    kind: str
    target_user_id: str
    target_name: str
    result: GiftResult | None
    grades: tuple[tuple[str, str], ...] = ()
    item_id: str = ""
    item_name: str = ""
    quantity: int = 0


class GiftFeature:
    def __init__(
        self,
        gift: GiftService,
        item_catalog: ItemCatalogService,
        character: CharacterService,
        asset: AssetService,
    ) -> None:
        self._gift = gift
        self._items = item_catalog
        self._character = character
        self._asset = asset

    async def enter(
        self, game_user_id: str, request_id: str, raw_message: str
    ) -> GiftEntry:
        """解析赠送根命令；分支与参数合规只由本玩法判定。"""

        parts = str(raw_message or "").split()
        if len(parts) == 3 and parts[1] == "灵石":
            target = await self.resolve_target(game_user_id, parts[0])
            target_name = await self.target_name(target)
            result = await self.send(
                GiftSendCommand(
                    game_user_id=game_user_id,
                    target_user_id=target,
                    request_id=request_id,
                    spirit_stones=self._positive(parts[2]),
                )
            )
            return GiftEntry("stones", result.target_user_id, target_name, result)
        if len(parts) not in {3, 4}:
            raise GiftSyntax()
        if len(parts) == 4:
            item_word, grade = parts[1], parts[2]
            quantity = self._positive(parts[3])
        else:
            try:
                ref = parse_item_ref(parts[1])
            except ItemRefError as exc:
                raise GiftSyntax() from exc
            item_word, grade = ref.item, ref.grade
            quantity = self._positive(parts[2])
        target = await self.resolve_target(game_user_id, parts[0])
        target_name = await self.target_name(target)
        try:
            item = self._items.inspect(item_word)
        except ItemNotFoundError as exc:
            raise ItemMissing() from exc
        except ItemNameAmbiguousError as exc:
            raise ItemAmbiguous() from exc
        item_id = item.item_id
        if not grade:
            candidates = tuple(
                (stack.name, stack.grade_id) for stack in self._asset.grades()
            )
            return GiftEntry(
                "grades",
                target,
                target_name,
                None,
                grades=candidates,
                item_id=item_id,
                item_name=item.name,
                quantity=quantity,
            )
        result = await self.send(
            GiftSendCommand(
                game_user_id=game_user_id,
                target_user_id=target,
                request_id=request_id,
                item_id=item_id,
                grade_id=grade,
                quantity=quantity,
            )
        )
        return GiftEntry("item", result.target_user_id, target_name, result)

    def _positive(self, value: str) -> int:
        if not value.isdecimal():
            raise InvalidQuantity()
        try:
            quantity = int(value)
        except ValueError as exc:
            raise InvalidQuantity() from exc
        if quantity < 1:
            raise InvalidQuantity()
        return quantity

    async def resolve_target(self, game_user_id: str, query: str) -> str:
        try:
            return await self._gift.resolve_target(game_user_id, query)
        except (CharacterStateError, LocationError) as exc:
            raise GiftUnknown() from exc

    async def target_name(self, target_user_id: str) -> str:
        try:
            profiles = await self._character.public_profiles((target_user_id,))
        except CharacterStateError as exc:
            raise GiftUnknown() from exc
        if not profiles:
            raise CharacterMissing()
        return profiles[0].name

    async def send(self, command: GiftSendCommand) -> GiftResult:
        try:
            return await self._gift.send(command)
        except LocationError as exc:
            raise GiftUnknown() from exc
