"""返本还元：在太素坊服用返本还元丹，把人物换成地点配置里指定的种族。

**为什么走地点而不是服丹**：特殊丹一律绑定对应地点使用（委托方口径，也是既有约定）——
太素坊的说明就是「两仪泉可引易形丹药力重塑玩家形体」，「易形」管性别、「返本」管种族，
两者同属「重塑形体」，所以共用一处地点、各自一个功能。绑定写在 `data/世界/.../太素坊.json` 的
`功能配置.返本.丹药` 里，本服务只读它，不硬编码编号。
"""

from __future__ import annotations

from plugins.xiuxian.game.core.database import replay_after_race

from collections.abc import Mapping

from plugins.xiuxian.game.core.asset import (
    AssetService, AssetStateError, InventoryAdjustment, InventoryInsufficientError,
)
from plugins.xiuxian.game.core.character import CharacterCultivationError, CharacterService, CharacterStateError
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

from .contracts import FanbenConflictError, FanbenError, FanbenResult

FUNCTION = "化形"


class FanbenFeature:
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
        self._candidates: tuple[str, ...] = ()
        self._medicine_name = ""
        self._guard_rule = ""

    def initialize(self) -> None:
        if self._medicine_id:
            raise RuntimeError("返本玩法已经初始化")
        rule = self._world.feature_config(FUNCTION)
        self._medicine_id = nonempty_text(rule.get("丹药"), "返本.丹药")
        # 候选来自登记表（与「易形」的性别取值同构，只是这里整张表都可选）。
        source = nonempty_text(rule.get("候选来源"), "化形.候选来源")
        if source != "种族登记表":
            raise JsonDataError(f"化形.候选来源 只支持[种族登记表]:{source }")
        self._candidates = tuple(sorted(self._character.races()))
        # 丹名从数据读，别在代码里硬编码——改名时这里要跟着走才对。
        self._medicine_name = nonempty_text(
            self._data.entity("丹药", self._medicine_id).get("名称"), "化形丹药.名称",
        )
        self._guard_rule = nonempty_text(rule.get("状态守卫"), "返本.状态守卫")

    @replay_after_race()
    async def change(
        self, game_user_id: str, request_id: str, race: str
    ) -> FanbenResult:
        committed = await self._database.committed_transaction(game_user_id, request_id)
        if committed is not None:
            if committed.receipt.business_type != "返本还元":
                raise FanbenConflictError("请求编号已经用于其他操作")
            if committed.payload.get("请求种族") != str(race or "").strip():
                raise FanbenConflictError("化形请求与已提交事务不一致")
            return _result(committed.payload, True)
        try:
            guards = await self._player_state.plan_guard(game_user_id, self._guard_rule)
            current = await self._location.current(game_user_id)
            place = self._world.locate(LocationQuery(xy=current.xy))
            if current.space_type != "地表" or FUNCTION not in place.available_functions:
                raise FanbenError(reason="地点限制", medicine_name=self._medicine_name)
            profile = await self._character.profile(game_user_id)
            wanted = str(race or "").strip()
            if wanted not in self._candidates:
                raise FanbenError(reason="种族未知" if wanted else "缺少种族")
            plan = await self._character.plan_identity_change(game_user_id, race=wanted)
            stacks = await self._asset.inventory_stacks(game_user_id, self._medicine_id)
            if not stacks:
                raise FanbenError(reason="缺少丹药", medicine_name=self._medicine_name)
            stack = min(stacks, key=lambda value: value.grade.order)
            inventory = await self._asset.plan_inventory_changes(
                game_user_id,
                (InventoryAdjustment(self._medicine_id, stack.grade.grade_id, -1),),
            )
            payload = {
                "请求种族": wanted,
                "人物名称": profile.name,
                "原种族": plan.before_race,
                "新种族": plan.after_race,
                "丹药名称": self._medicine_name,
            }
            receipt = await self._database.commit(
                TransactionCommand(
                    game_user_id,
                    request_id,
                    "返本还元",
                    (*self._player_state.merge_guard(guards, inventory.operations + (plan.mutation,)),
                     LocationMutation(game_user_id, current.xy, current.version, current.space_type, current.space_id, check_only=True)),
                    payload,
                )
            )
        except (
            AssetStateError,
            CharacterStateError,
            LocationError,
            PlayerStateError,
            StateConflictError,
        ) as exc:
            if await self._database.committed_transaction(game_user_id, request_id) is not None:
                return await self.change(game_user_id, request_id, race)
            if isinstance(exc, InventoryInsufficientError):
                raise FanbenError(reason="缺少丹药", medicine_name=self._medicine_name) from exc
            if isinstance(exc, StateConflictError):
                raise FanbenError(reason="状态变化") from exc
            if isinstance(exc, PlayerStateError):
                raise FanbenError(reason="状态限制") from exc
            if isinstance(exc, CharacterCultivationError) and exc.reason == "种族相同":
                raise FanbenError(reason="种族相同") from exc
            raise FanbenError() from exc
        except IdempotencyConflictError as exc:
            if await self._database.committed_transaction(game_user_id, request_id) is not None:
                return await self.change(game_user_id, request_id, race)
            raise FanbenConflictError("请求编号已经用于其他操作") from exc
        return _result(payload, receipt.replayed)



def _result(value: Mapping[str, object], replayed: bool) -> FanbenResult:
    return FanbenResult(
        nonempty_text(value.get("人物名称"), "事务.人物名称", error=FanbenError),
        nonempty_text(value.get("原种族"), "事务.原种族", error=FanbenError),
        nonempty_text(value.get("新种族"), "事务.新种族", error=FanbenError),
        nonempty_text(value.get("丹药名称"), "事务.丹药名称", error=FanbenError),
        replayed,
    )


__all__ = ["FanbenFeature"]
