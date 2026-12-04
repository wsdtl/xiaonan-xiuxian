from __future__ import annotations

from collections.abc import Mapping

from launch import logger
from plugins.xiuxian.game.core.database import replay_after_race
from plugins.xiuxian.game.core.asset import (
    InventoryStack,
    AssetService,
    InventoryAdjustment,
    AssetStateError,
    InventoryInsufficientError,
)
from plugins.xiuxian.game.core.character import CharacterCultivationError, CharacterService, CharacterStateError
from plugins.xiuxian.game.core.companion import (
    CompanionCultivationError,
    CompanionError,
    CompanionService,
    NoActiveCompanionError,
)
from plugins.xiuxian.game.core.data import JsonDataService, nonempty_text, number
from plugins.xiuxian.game.core.database import (
    DatabaseService,
    IdempotencyConflictError,
    StateConflictError,
    TransactionCommand,
    LocationMutation,
)
from plugins.xiuxian.game.core.location import LocationError, LocationService
from plugins.xiuxian.game.core.medicine import MedicineError, MedicineService
from plugins.xiuxian.game.core.player_state import PlayerStateService, PlayerStateError
from plugins.xiuxian.game.core.world import LocationQuery, WorldService
from ...core.service_base import InitializedService

from .contracts import ButianError, ButianResult
from .failures import (
    FormatError, InvalidTarget, MedicineMissing, MendRequestConflict, MendUnknown, MissingMedicine, MissingRealm, NoCompanion, PlaceLimited, RealmMismatch, SourceMismatch, StateChanged,
)


class ButianFeature(InitializedService):
    def __init__(
        self,
        data: JsonDataService,
        medicine: MedicineService,
        character: CharacterService,
        companion: CompanionService,
        asset: AssetService,
        player_state: PlayerStateService,
        location: LocationService,
        world: WorldService,
        database: DatabaseService,
    ) -> None:
        super().__init__(
            "补天玩法尚未初始化",
            "补天玩法已经初始化",
        )
        self._data, self._medicine, self._character, self._companion, self._asset = (
            data,
            medicine,
            character,
            companion,
            asset,
        )
        self._player_state, self._location, self._world, self._database = (
            player_state,
            location,
            world,
            database,
        )
        self._medicine_id = ""
        self._location_function = ""
        self._guard_rule = ""

    def initialize(self) -> None:
        self._require_uninitialized()
        rule = self._world.feature_config("补天")
        self._medicine_id = nonempty_text(rule.get("丹药"), "补天.丹药")
        self._location_function = "补天"
        self._guard_rule = nonempty_text(rule.get("状态守卫"), "补天.状态守卫")
        self._initialized = True

    async def apply_from_text(
        self, game_user_id: str, request_id: str, raw_message: str
    ) -> ButianResult:
        parts = str(raw_message or "").split()
        if len(parts) != 3:
            raise FormatError()
        return await self.apply(game_user_id, request_id, parts[0], parts[1], parts[2])

    @replay_after_race()
    async def apply(
        self,
        game_user_id: str,
        request_id: str,
        target: str,
        realm: str,
        source_medicine_id: str,
    ) -> ButianResult:
        target = str(target or "").strip()
        if target not in {"人物", "道侣"}:
            raise InvalidTarget()
        source_query = str(source_medicine_id or "").strip()
        requested_realm = str(realm or "").strip()
        if not requested_realm:
            raise MissingRealm()
        if not source_query:
            raise SourceMismatch()
        try:
            source = self._medicine.resolve(source_query)
        except MedicineError as exc:
            raise MedicineMissing() from exc
        committed = await self._database.committed_transaction(game_user_id, request_id)
        if committed is not None:
            if committed.receipt.business_type != "九霄补天":
                raise MendRequestConflict()
            if (
                committed.payload.get("请求目标") != target
                or committed.payload.get("请求境界") != requested_realm
                or committed.payload.get("请求来源丹药") != source
            ):
                raise MendRequestConflict()
            return _result(committed.payload, True)
        try:
            guards, current = await self._context(game_user_id)
            if target == "人物":
                plan = await self._character.plan_breakthrough_correction(
                    game_user_id, source_medicine_id=source
                )
                target_name = (await self._character.profile(game_user_id)).name
                operations = (plan.operation,)
                attrs = plan.attributes
                realm = plan.target_realm
            else:
                plan = await self._companion.plan_breakthrough_correction(
                    game_user_id, source_medicine_id=source
                )
                target_name = self._companion.definition(plan.companion_id).name
                operations = plan.operations
                attrs = plan.attributes
                realm = plan.target_realm
            realm_raw = self._data.entity("境界", realm)
            realm_name = str(realm_raw.get("名称") or realm)
            if requested_realm not in {realm, realm_name}:
                raise RealmMismatch(realm_name)
            medicine_name = nonempty_text(
                self._data.entity("丹药", self._medicine_id).get("名称"), "补天丹药.名称",
            )
            stack = await self._lowest_stack(game_user_id, self._medicine_id)
            if stack is None:
                raise MissingMedicine(medicine_name)
            inventory = await self._asset.plan_inventory_changes(
                game_user_id,
                (InventoryAdjustment(self._medicine_id, stack.grade.grade_id, -1),),
            )
            attribute, value = attrs[0]
            payload = {
                "请求目标": target,
                "请求境界": requested_realm,
                "请求来源丹药": source,
                "目标": target,
                "目标名称": target_name,
                "目标编号": game_user_id if target == "人物" else plan.companion_id,
                "境界": realm_name,
                "属性": attribute,
                "数值": value,
                "丹药名称": medicine_name,
            }
            receipt = await self._database.commit(
                TransactionCommand(
                    game_user_id,
                    request_id,
                    "九霄补天",
                    (*self._player_state.merge_guard(guards, inventory.operations + operations),
                     LocationMutation(game_user_id, current.xy, current.version, current.space_type, current.space_id, check_only=True)),
                    payload,
                )
            )
        except (
            AssetStateError,
            CharacterStateError,
            CompanionError,
            LocationError,
            PlayerStateError,
            StateConflictError,
        ) as exc:
            if await self._database.committed_transaction(game_user_id, request_id) is not None:
                return await self.apply(game_user_id, request_id, target, requested_realm, source)
            if isinstance(exc, InventoryInsufficientError):
                raise MissingMedicine(medicine_name) from exc
            if isinstance(exc, StateConflictError):
                raise StateChanged() from exc
            if isinstance(exc, NoActiveCompanionError):
                raise NoCompanion() from exc
            if isinstance(exc, (CharacterCultivationError, CompanionCultivationError)):
                raise SourceMismatch() from exc
            raise MendUnknown() from exc
        except IdempotencyConflictError as exc:
            if await self._database.committed_transaction(game_user_id, request_id) is not None:
                return await self.apply(game_user_id, request_id, target, requested_realm, source)
            raise MendRequestConflict() from exc
        return _result(payload, receipt.replayed)

    async def page(self, game_user_id: str) -> dict:
        """页面用的只读视图：当前可补正的节点与正式属性来源丹。

        补正资格和候选丹由核心规划结果决定。
        """

        if not self._initialized:
            raise RuntimeError("补天玩法尚未初始化")
        candidates = tuple(
            entry for entry in self._data.entities("丹药").values()
            if entry["效果"]["类型"] == "境界突破"
            and len(entry["效果"]["永久属性"]) == 1
        )
        profile = await self._character.profile(game_user_id)
        targets = [
            await self._target("人物", profile.realm_name, game_user_id, candidates, realm_id=profile.realm_id)
        ]
        try:
            instance = await self._companion.active_instance(game_user_id)
        except CompanionError:
            instance = None
        if instance is not None:
            name = self._companion.definition(instance.instance.companion_id).name
            realm_raw = self._data.entity("境界", instance.instance.realm_id)
            realm_name = str(realm_raw.get("名称") or instance.instance.realm_id)
            targets.append(
                await self._target(
                    "道侣", realm_name, game_user_id, candidates, realm_id=instance.instance.realm_id, name=name
                )
            )
        return {
            # 每次补天另扣的那枚丹：编号一直有发但页面没用；把名字也带上，页面才好照印。
            "medicine_id": self._medicine_id,
            "medicine_name": str(
                self._data.entity("丹药", self._medicine_id).get("名称") or ""
            ),
            "targets": targets,
            "candidates": [
                {
                    "id": entry["编号"],
                    "name": entry["名称"],
                    "permanent": dict(entry["效果"]["永久属性"]),
                }
                for entry in candidates
            ],
        }

    async def _target(
        self, kind: str, realm_name: str, game_user_id: str, candidates, *, realm_id: str, name: str = ""
    ) -> dict:
        """根据核心规划核对节点和候选丹。"""

        legal: list[dict[str, str]] = []
        reason = ""
        matching = tuple(
            entry for entry in candidates
            if entry["效果"]["目标境界"] == realm_id
        )
        # 无对应来源时仍向核心询问节点限制，保留核心给出的不可补正原因。
        for entry in matching or candidates[:1]:
            try:
                if kind == "人物":
                    plan = await self._character.plan_breakthrough_correction(
                        game_user_id, source_medicine_id=entry["编号"]
                    )
                else:
                    plan = await self._companion.plan_breakthrough_correction(
                        game_user_id, source_medicine_id=entry["编号"]
                    )
            except (CharacterCultivationError, CompanionCultivationError) as exc:
                reason = exc.reason
                if reason not in {"缺少节点", "已经补正", "非纯突破", "来源不符"}:
                    logger.exception("补天网页节点查询失败: 用户 {} 目标 {}", game_user_id, kind)
                    reason = "节点查询失败"
                continue
            legal.append({"id": entry["编号"]})
            del plan
        return {
            "kind": kind,
            "name": name or "",
            "realm": realm_name,
            "realm_id": realm_id,
            "correctable": bool(legal),
            "legal": legal,
            "reason": "" if legal else reason,
        }

    async def _context(self, game_user_id: str):
        guards = await self._player_state.plan_guard(game_user_id, self._guard_rule)
        current = await self._location.current(game_user_id)
        place = self._world.locate(LocationQuery(xy=current.xy))
        if current.space_type != "地表" or self._location_function not in place.available_functions:
            raise PlaceLimited()
        return guards, current

    async def _lowest_stack(
        self, game_user_id: str, item_id: str
    ) -> InventoryStack | None:
        stacks = await self._asset.inventory_stacks(game_user_id, item_id)
        return min(stacks, key=lambda value: value.grade.order) if stacks else None


def _result(value: Mapping[str, object], replayed: bool) -> ButianResult:
    nonempty_text(value.get("目标编号"), "补天事务.目标编号", error=ButianError)
    return ButianResult(
        nonempty_text(value.get("目标"), "补天事务.目标", error=ButianError),
        nonempty_text(value.get("目标名称"), "补天事务.目标名称", error=ButianError),
        nonempty_text(value.get("境界"), "补天事务.境界", error=ButianError),
        nonempty_text(value.get("属性"), "补天事务.属性", error=ButianError),
        number(value.get("数值"), "补天事务.数值", error=ButianError),
        nonempty_text(value.get("丹药名称"), "补天事务.丹药名称", error=ButianError),
        replayed,
    )


__all__ = ["ButianFeature"]
