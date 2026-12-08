"""铜雀台地点、修为、道契与纳戒的事务编排。"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from decimal import Decimal

from plugins.xiuxian.game.core.database import replay_after_race
from plugins.xiuxian.game.core.asset import (
    InventoryStack,
    AssetService,
    InventoryAdjustment,
    AssetStateError,
    InventoryInsufficientError,
)
from plugins.xiuxian.game.core.character import CharacterService, CharacterStateError
from plugins.xiuxian.game.core.companion import CompanionError, CompanionService, NoActiveCompanionError
from plugins.xiuxian.game.core.cultivation_transfer import (
    CultivationTransferError,
    CultivationTransferService,
)
from plugins.xiuxian.game.core.data import (
    JsonDataError,
    JsonDataService,
    nonempty_text,
    nonnegative_int,
    number,
)
from plugins.xiuxian.game.core.database import (
    DatabaseService,
    IdempotencyConflictError,
    StateConflictError,
    LocationMutation,
    TransactionCommand,
)
from plugins.xiuxian.game.core.innate_treasure import (
    InnateTreasureService,
)
from plugins.xiuxian.game.core.location import LocationError, LocationMissingError, LocationService
from plugins.xiuxian.game.core.player_state import PlayerStateService, PlayerStateError
from plugins.xiuxian.game.core.world import LocationQuery, WorldService
from plugins.xiuxian.game.features.button_definitions import BUTTON_BEHAVIORS, BUTTON_STYLES, button_command

from .failures import (
    FormatError, MissingMedicine, NoCompanion, PlaceLimited, SeizeRequestConflict, StateChanged, StateLimited,
)
from .contracts import (
    SeveredTreasure,
    TongquetaiConflictError,
    TongquetaiError,
    TongquetaiOutcome,
    TongquetaiPreview,
    TongquetaiRequest,
    TongquetaiSettlement,
)


class TongquetaiFeature:
    """跨核心编排夺元，不持有第二份人物或道侣状态。"""

    def __init__(
        self,
        data: JsonDataService,
        transfer: CultivationTransferService,
        character: CharacterService,
        companion: CompanionService,
        asset: AssetService,
        player_state: PlayerStateService,
        location: LocationService,
        world: WorldService,
        database: DatabaseService,
        innate_treasure: InnateTreasureService,
    ) -> None:
        self._data = data
        self._transfer = transfer
        self._character = character
        self._companion = companion
        self._asset = asset
        self._player_state = player_state
        self._location = location
        self._world = world
        self._database = database
        self._innate_treasure = innate_treasure
        self._buttons: tuple[Mapping[str, object], ...] | None = None

    def initialize(self) -> None:
        if self._buttons is not None:
            raise RuntimeError("铜雀台玩法已经初始化")
        for ready, label in (
            (self._transfer.status().initialized, "修为转移核心"),
            (self._character.status().initialized, "角色核心"),
            (self._companion.status().initialized, "道侣核心"),
            (self._asset.status().initialized, "资产核心"),
            (self._player_state.status().initialized, "人物状态核心"),
            (self._location.status().initialized, "位置核心"),
            (self._world.status().initialized, "世界核心"),
            (self._database.status().initialized, "数据库核心"),
            (self._innate_treasure.status().initialized, "先天灵宝核心"),
        ):
            if not ready:
                raise RuntimeError(f"{label }必须先于铜雀台玩法启动")
        document = self._data.dataset("铜雀台展示").get("文本")
        if not isinstance(document, Mapping):
            raise JsonDataError("铜雀台展示缺少文本.json")
        buttons = document.get("按钮")
        if not isinstance(buttons, Sequence) or isinstance(buttons, (str, bytes)):
            raise JsonDataError("铜雀台展示.按钮必须是数组")
        self._buttons = tuple(_button(raw, index) for index, raw in enumerate(buttons))

    def actions(self, *, has_medicine: bool) -> tuple[Mapping[str, object], ...]:
        return tuple(
            button
            for button in self._buttons or ()
            if button["条件"] == "始终"
            or (button["条件"] == "有护契丹" and has_medicine)
        )

    async def preview(self, game_user_id: str) -> TongquetaiPreview:
        context = await self._context(game_user_id)
        protected = await self._outcome(
            game_user_id, "护契", context["values"].protected_amount
        )
        severed = await self._outcome(
            game_user_id, "离契", context["values"].severed_amount
        )
        stack = await self._medicine_stack(game_user_id)
        return TongquetaiPreview(
            context["location"],
            context["profile"].name,
            context["instance"].companion_id,
            context["definition"].name,
            context["instance"].level,
            context["values"].cultivation,
            protected,
            severed,
            self._transfer.medicine_id,
            context["medicine_name"],
            stack is not None,
            context["treasure_activation"],
        )

    @replay_after_race("request")
    async def settle(self, request: TongquetaiRequest) -> TongquetaiSettlement:
        game_user_id = _require_text(request.game_user_id, "game_user_id")
        request_id = _require_text(request.request_id, "request_id")
        mode = _mode(request.mode)
        committed = await self._database.committed_transaction(game_user_id, request_id)
        if committed is not None:
            if committed.receipt.business_type != "铜雀台夺元":
                raise SeizeRequestConflict()
            if committed.payload.get("模式") != mode:
                raise SeizeRequestConflict()
            return _settlement(committed.payload, game_user_id=game_user_id, replayed=True)
        context = await self._context(game_user_id)
        offered = (
            context["values"].protected_amount
            if mode == "护契"
            else context["values"].severed_amount
        )
        try:
            absorption = await self._character.plan_absorb_experience(
                game_user_id, experience=offered
            )
            reset = await self._companion.plan_cultivation_reset(
                game_user_id, current=context["active"]
            )
        except (CharacterStateError, CompanionError) as exc:
            raise TongquetaiError() from exc
        medicine_grade_name = ""
        character_guard = next(row for row in context["guards"] if row.state_type == "character")
        if absorption.operation.expected_version != character_guard.expected_version:
            raise StateChanged()
        operations = [absorption.operation, reset.operation, context["location_guard"]]
        operations.extend(row for row in context["guards"] if row.state_type != "character")
        affection_before = Decimal(0)
        try:
            if mode == "护契":
                stack = await self._medicine_stack(game_user_id)
                if stack is None:
                    raise MissingMedicine(context["medicine_name"])
                inventory = await self._asset.plan_inventory_changes(
                    game_user_id,
                    (InventoryAdjustment(stack.item_id, stack.grade.grade_id, -1),),
                )
                operations = (
                    list(inventory.operations) + operations + [reset.active_guard]
                )
                medicine_grade_name = stack.grade.name
                # 护契：实例已被重置为初境一级（新的身体），结契时间也刷新——
                # 于是道侣年龄归零、寿元将尽随之解除，这才是那条补救路。
                from datetime import datetime

                contract = await self._companion.refresh_contract_time(
                    game_user_id,
                    context["instance"].companion_id,
                    datetime.now().astimezone().isoformat(timespec="seconds"),
                )
                affection_before = Decimal(str(contract.value["当前好感"]))
                operations.append(contract)
            else:
                severance = await self._companion.plan_severance(
                    game_user_id, current=context["active"]
                )
                operations.extend(severance.operations)
                affection_before = severance.affection_before
            payload = {
                "地点": context["location"],
                "人物名称": context["profile"].name,
                "道侣编号": context["instance"].companion_id,
                "道侣名称": context["definition"].name,
                "道侣故地": context["definition"].location_name,
                "模式": mode,
                "应得修为": absorption.experience_offered,
                "承接修为": absorption.experience_accepted,
                "溢散修为": absorption.experience_discarded,
                "原好感": float(affection_before),
                "丹药编号": self._transfer.medicine_id if mode == "护契" else "",
                "丹药名称": context["medicine_name"] if mode == "护契" else "",
                "丹药品级": medicine_grade_name,
                "先天灵宝": _activation_payload(context["treasure_activation"]),
            }
            receipt = await self._database.commit(
                TransactionCommand(
                    game_user_id,
                    request_id,
                    "铜雀台夺元",
                    tuple(operations),
                    payload,
                )
            )
        except InventoryInsufficientError as exc:
            raise MissingMedicine(context["medicine_name"]) from exc
        except (AssetStateError, CharacterStateError, CompanionError) as exc:
            raise TongquetaiError() from exc
        except StateConflictError as exc:
            raise TongquetaiConflictError(
                "人物,道侣关系或纳戒已经变化,请重新预览"
            ) from exc
        except IdempotencyConflictError as exc:
            raise SeizeRequestConflict() from exc
        return _settlement(payload, game_user_id=game_user_id, replayed=receipt.replayed)

    async def _context(self, game_user_id: str) -> dict[str, object]:
        user = _require_text(game_user_id, "game_user_id")
        try:
            guards = await self._player_state.plan_guard(user, self._transfer.guard_rule)
            current = await self._location.current(user)
            location = self._world.locate(LocationQuery(xy=current.xy))
            if current.space_type != "地表" or self._transfer.location_function not in location.available_functions:
                raise PlaceLimited()
            active = await self._companion.active_instance(user)
            activation: SeveredTreasure | None = None
            severed_rate = None
            treasure, treasure_guard = await self._innate_treasure.plan_active(user)
            guards = (*guards, treasure_guard)
            treasure_effect = (treasure, treasure.effect) if treasure is not None and treasure.effect.node == "铜雀台夺元" else None
            if treasure_effect is not None:
                treasure, effect = treasure_effect
                if effect.ability == "提高转化效率":
                    severed_rate = round(float(effect.values["效率"]) * 100)
                    activation = SeveredTreasure(
                        treasure.treasure_id,
                        treasure.name,
                        treasure.authority,
                        severed_rate,
                    )
            values = self._transfer.values(
                level=active.instance.level,
                experience=active.instance.experience,
                severed_rate=severed_rate,
            )
            profile = await self._character.profile(user)
        except NoActiveCompanionError as exc:
            raise NoCompanion() from exc
        except PlayerStateError as exc:
            raise StateLimited() from exc
        except LocationMissingError:
            raise
        except (LocationError, CompanionError, CharacterStateError, CultivationTransferError) as exc:
            raise TongquetaiError() from exc
        definition = self._companion.definition(active.instance.companion_id)
        medicine = self._data.entity("丹药", self._transfer.medicine_id)
        return {
            "location": location.location_name,
            "instance": active.instance,
            "active": active,
            "guards": guards,
            "location_guard": LocationMutation(user, current.xy, current.version,
                                               current.space_type, current.space_id, check_only=True),
            "definition": definition,
            "values": values,
            "profile": profile,
            "medicine_name": _require_text(medicine.get("名称"), "护契丹.名称"),
            "treasure_activation": activation,
        }

    async def _outcome(
        self, game_user_id: str, mode: str, offered: int
    ) -> TongquetaiOutcome:
        plan = await self._character.plan_absorb_experience(
            game_user_id, experience=offered
        )
        return TongquetaiOutcome(
            mode,
            offered,
            plan.experience_accepted,
            plan.experience_discarded,
        )

    async def _medicine_stack(self, game_user_id: str) -> InventoryStack | None:
        stacks = await self._asset.inventory_stacks(
            game_user_id, self._transfer.medicine_id
        )
        return min(stacks, key=lambda stack: stack.grade.order) if stacks else None


def _settlement(
    value: Mapping[str, object], *, game_user_id: str, replayed: bool,
) -> TongquetaiSettlement:
    required = {"地点", "人物名称", "道侣编号", "道侣名称", "道侣故地", "模式",
                "应得修为", "承接修为", "溢散修为", "原好感", "丹药编号", "丹药名称",
                "丹药品级", "先天灵宝"}
    if not required.issubset(value):
        raise TongquetaiError("夺元事务回执字段不完整")
    for field in ("丹药编号", "丹药名称", "丹药品级"):
        if not isinstance(value[field], str) or (field != "丹药品级" and value["模式"] == "护契" and not value[field]):
            raise TongquetaiError(f"夺元事务.{field}无效")
    return TongquetaiSettlement(
        game_user_id,
        _require_text(value.get("地点"), "夺元事务.地点"),
        _require_text(value.get("人物名称"), "夺元事务.人物名称"),
        _require_text(value.get("道侣编号"), "夺元事务.道侣编号"),
        _require_text(value.get("道侣名称"), "夺元事务.道侣名称"),
        _require_text(value.get("道侣故地"), "夺元事务.道侣故地"),
        _mode(value.get("模式")),
        _nonnegative_int(value.get("应得修为"), "夺元事务.应得修为"),
        _nonnegative_int(value.get("承接修为"), "夺元事务.承接修为"),
        _nonnegative_int(value.get("溢散修为"), "夺元事务.溢散修为"),
        number(value["原好感"], "夺元事务.原好感", error=TongquetaiError),
        value["丹药编号"],
        value["丹药名称"],
        value["丹药品级"],
        replayed,
        _payload_activation(value.get("先天灵宝")),
    )


def _activation_payload(value: SeveredTreasure | None) -> dict[str, str | int] | None:
    if value is None:
        return None
    return {
        "编号": value.treasure_id,
        "名称": value.name,
        "权柄": value.authority,
        "离契转化率": value.rate,
    }


def _payload_activation(value: object) -> SeveredTreasure | None:
    if value is None:
        return None
    if not isinstance(value, Mapping):
        raise TongquetaiError("夺元事务.先天灵宝必须是对象")
    identity = (
        _require_text(value.get("编号"), "夺元事务.先天灵宝.编号"),
        _require_text(value.get("名称"), "夺元事务.先天灵宝.名称"),
        _require_text(value.get("权柄"), "夺元事务.先天灵宝.权柄"),
    )
    if "离契转化率" in value:
        return SeveredTreasure(*identity, _nonnegative_int(value["离契转化率"], "夺元事务.先天灵宝.离契转化率"))
    return SeveredTreasure(*identity, None, _require_text(value.get("结果"), "夺元事务.先天灵宝.结果"))


def _button(value: object, index: int) -> Mapping[str, object]:
    if not isinstance(value, Mapping):
        raise JsonDataError(f"铜雀台按钮[{index }]必须是对象")
    required = {"编号", "条件", "标签", "行为", "样式"}
    if not required <= set(value) <= required | {"命令"}:
        raise JsonDataError(f"铜雀台按钮[{index }]字段不完整")
    result = {
        key: _require_text(value.get(key), f"铜雀台按钮[{index }].{key }")
        for key in required
    }
    result["命令"] = _require_text(
        button_command(value), f"铜雀台按钮[{index }].命令"
    )
    if result["条件"] not in {"始终", "有护契丹", "格式"}:
        raise JsonDataError("铜雀台按钮条件无效")
    if result["行为"] not in BUTTON_BEHAVIORS:
        raise JsonDataError("铜雀台按钮行为无效")
    if result["样式"] not in BUTTON_STYLES:
        raise JsonDataError("铜雀台按钮样式无效")
    return result


def _mode(value: object) -> str:
    result = str(value or "").strip()
    if result not in {"护契", "离契"}:
        raise FormatError()
    return result


def _require_text(value: object, label: str) -> str:
    return nonempty_text(value, label, error=TongquetaiError)


def _nonnegative_int(value: object, label: str) -> int:
    return nonnegative_int(value, label, error=TongquetaiError)


__all__ = ["TongquetaiFeature"]
