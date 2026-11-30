from __future__ import annotations

from plugins.xiuxian.game.core.database import replay_after_race

from collections.abc import Mapping

from plugins.xiuxian.game.core.asset import (
    AssetService, AssetStateError, InventoryAdjustment, InventoryInsufficientError,
)
from plugins.xiuxian.game.core.character import CharacterService, CharacterStateError
from plugins.xiuxian.game.core.data import JsonDataError, JsonDataService, nonempty_text
from plugins.xiuxian.game.core.database import (
    DatabaseService,
    IdempotencyConflictError,
    StateConflictError,
    TransactionCommand,
    LocationMutation,
)
from plugins.xiuxian.game.core.location import LocationError, LocationService
from plugins.xiuxian.game.core.medicine import MedicineService
from plugins.xiuxian.game.core.player_state import PlayerStateService, PlayerStateError
from plugins.xiuxian.game.core.world import LocationQuery, WorldService

from .contracts import YixingConflictError, YixingError, YixingResult
from .failures import MissingMedicine, PlaceLimited, ShapeUnknown, StateChanged, StateLimited


class YixingFeature:
    def __init__(
        self,
        data: JsonDataService,
        medicine: MedicineService,
        character: CharacterService,
        asset: AssetService,
        player_state: PlayerStateService,
        location: LocationService,
        world: WorldService,
        database: DatabaseService,
    ) -> None:
        self._data, self._medicine, self._character, self._asset = (
            data,
            medicine,
            character,
            asset,
        )
        self._player_state, self._location, self._world, self._database = (
            player_state,
            location,
            world,
            database,
        )
        self._medicine_id = ""
        self._medicine_name = ""
        self._location_function = ""
        self._guard_rule = ""

    def initialize(self) -> None:
        if self._medicine_id:
            raise RuntimeError("易形玩法已经初始化")
        rule = self._world.feature_config("易形")
        self._medicine_id = nonempty_text(rule.get("丹药"), "易形.丹药")
        self._medicine_name = nonempty_text(
            self._data.entity("丹药", self._medicine_id).get("名称"), "易形丹药.名称",
        )
        self._location_function = "易形"
        self._guard_rule = nonempty_text(rule.get("状态守卫"), "易形.状态守卫")

    @replay_after_race()
    async def change(self, game_user_id: str, request_id: str) -> YixingResult:
        committed = await self._database.committed_transaction(game_user_id, request_id)
        if committed is not None:
            if committed.receipt.business_type != "两仪易形":
                raise YixingConflictError("请求编号已经用于其他操作")
            return _result(committed.payload, True)
        try:
            guards = await self._player_state.plan_guard(game_user_id, self._guard_rule)
            current = await self._location.current(game_user_id)
            place = self._world.locate(LocationQuery(xy=current.xy))
            if current.space_type != "地表" or self._location_function not in place.available_functions:
                raise PlaceLimited(self._medicine_name)
            plan = await self._character.plan_gender_change(game_user_id)
            profile = await self._character.profile(game_user_id)
            stacks = await self._asset.inventory_stacks(game_user_id, self._medicine_id)
            if not stacks:
                raise MissingMedicine(self._medicine_name)
            stack = min(stacks, key=lambda value: value.grade.order)
            inventory = await self._asset.plan_inventory_changes(
                game_user_id,
                (InventoryAdjustment(self._medicine_id, stack.grade.grade_id, -1),),
            )
            payload = {
                "人物名称": profile.name,
                "原性别": plan.gender_before,
                "新性别": plan.gender_after,
                "丹药名称": self._medicine_name,
            }
            operations = inventory.operations + (plan.operation,)
            if plan.dna_operation is not None:
                operations += (plan.dna_operation,)
            receipt = await self._database.commit(
                TransactionCommand(
                    game_user_id, request_id, "两仪易形",
                    (*self._player_state.merge_guard(guards, operations),
                     LocationMutation(game_user_id, current.xy, current.version, current.space_type, current.space_id, check_only=True)), payload
                )
            )
        except JsonDataError:
            if await self._database.committed_transaction(game_user_id, request_id) is not None:
                return await self.change(game_user_id, request_id)
            raise
        except (
            AssetStateError,
            CharacterStateError,
            LocationError,
            PlayerStateError,
            StateConflictError,
        ) as exc:
            if await self._database.committed_transaction(game_user_id, request_id) is not None:
                return await self.change(game_user_id, request_id)
            if isinstance(exc, InventoryInsufficientError):
                raise MissingMedicine(self._medicine_name) from exc
            if isinstance(exc, StateConflictError):
                raise StateChanged() from exc
            if isinstance(exc, PlayerStateError):
                raise StateLimited() from exc
            raise ShapeUnknown() from exc
        except IdempotencyConflictError as exc:
            if await self._database.committed_transaction(game_user_id, request_id) is not None:
                return await self.change(game_user_id, request_id)
            raise YixingConflictError("请求编号已经用于其他操作") from exc
        return _result(payload, receipt.replayed)



def _result(value: Mapping[str, object], replayed: bool) -> YixingResult:
    return YixingResult(
        nonempty_text(value.get("人物名称"), "事务.人物名称", error=YixingError),
        nonempty_text(value.get("原性别"), "事务.原性别", error=YixingError),
        nonempty_text(value.get("新性别"), "事务.新性别", error=YixingError),
        nonempty_text(value.get("丹药名称"), "事务.丹药名称", error=YixingError),
        replayed,
    )


__all__ = ["YixingFeature"]
