"""编排共享纳戒扣减与人物、道侣服丹状态变更。"""

from __future__ import annotations

from plugins.xiuxian.game.core.asset import (
    InventoryStack,
    AssetService,
    AssetStateError,
    InventoryAdjustment,
    InventoryInsufficientError,
)

from collections.abc import Mapping

from plugins.xiuxian.game.core.character import (
    CharacterCultivationError, CharacterMedicineSettingUnchangedError,
    CharacterNotFoundError, CharacterService,
)
from plugins.xiuxian.game.core.companion import (
    CompanionCultivationError, CompanionMedicineSettingUnchangedError,
    CompanionService, NoActiveCompanionError,
)
from plugins.xiuxian.game.core.data import nonempty_text, number
from plugins.xiuxian.game.core.database import (
    DatabaseService,
    IdempotencyConflictError,
    StateConflictError,
    TransactionCommand,
)
from plugins.xiuxian.game.core.innate_treasure import (
    InnateTreasureService,
)
from plugins.xiuxian.game.core.medicine import MedicineError, MedicineService, PreparedBattleMedicine
from plugins.xiuxian.game.core.player_state import PlayerStateService, PlayerStateError

from .contracts import (
    RecoveryTreasure,
    AutoMedicineRequest,
    AutoMedicineResult,
    AutoMedicineSettingError,
    MedicineFeatureConflictError,
    MedicineFeatureError,
    MedicineUseRequest,
    MedicineUseResult,
)

from .failures import AlreadyTarget, MedicineRequestConflict, MedicineStateChanged, NoCompanion, NotCreated


class MedicineFeature:
    """只编排正式核心服务，不拥有角色或物品状态。"""

    def __init__(
        self,
        medicine: MedicineService,
        character: CharacterService,
        companion: CompanionService,
        asset: AssetService,
        player_state: PlayerStateService,
        database: DatabaseService,
        innate_treasure: InnateTreasureService,
    ) -> None:
        self._medicine = medicine
        self._character = character
        self._companion = companion
        self._asset = asset
        self._player_state = player_state
        self._database = database
        self._innate_treasure = innate_treasure
        self._initialized = False

    def initialize(self) -> None:
        if self._initialized:
            raise RuntimeError("服丹玩法已经初始化")
        for ready, label in (
            (self._medicine.status().initialized, "丹药核心"),
            (self._character.status().initialized, "角色核心"),
            (self._companion.status().initialized, "道侣核心"),
            (self._asset.status().initialized, "资产核心"),
            (self._player_state.status().initialized, "人物状态核心"),
            (self._database.status().initialized, "数据库核心"),
            (self._innate_treasure.status().initialized, "先天灵宝核心"),
        ):
            if not ready:
                raise RuntimeError(f"{label }必须先于服丹玩法启动")
        self._initialized = True

    async def use(self, request: MedicineUseRequest) -> MedicineUseResult:
        target = _target(request.target)
        game_user_id = _require_text(request.game_user_id, "game_user_id")
        request_id = _require_text(request.request_id, "request_id")
        query = _require_text(request.medicine, "丹药编号或名称")
        requested_grade = str(request.grade or "").strip()
        try:
            medicine_id = self._medicine.resolve(query)
        except MedicineError as exc:
            raise MedicineFeatureError(str(exc)) from exc
        committed = await self._database.committed_transaction(game_user_id, request_id)
        if committed is not None:
            if committed.receipt.business_type != "服丹":
                raise MedicineFeatureConflictError("请求编号已经用于其他操作")
            return self._replayed_use(target, query, requested_grade, committed.payload)
        try:
            guards = await self._player_state.plan_guard(game_user_id, self._medicine.active_guard_rule)
        except PlayerStateError as exc:
            raise MedicineFeatureError(str(exc)) from exc
        stack = await self._inventory_stack(game_user_id, medicine_id, requested_grade)
        return await self._apply_medicine(
            game_user_id, request_id, target, stack, medicine_id, query, requested_grade, guards
        )

    async def _apply_medicine(
        self,
        game_user_id: str,
        request_id: str,
        target,
        stack,
        medicine_id: str,
        query: str,
        requested_grade: str,
        guards,
    ) -> MedicineUseResult:
        """服丹的落库那一段：算增量、写库、把域错误翻成玩法错误。""",

        try:
            inventory = await self._asset.plan_inventory_changes(
                game_user_id,
                (InventoryAdjustment(medicine_id, stack.grade.grade_id, -1),),
            )
            if self._medicine.is_recovery(medicine_id):
                definition = self._medicine.recovery(medicine_id, stack.grade.grade_id)
                activation: dict[str, object] | None = None
                recovery_percent = definition.recovery_percent
                soul_percent = definition.soul_percent
                if target == "人物":
                    effect_value, treasure_guard = await self._innate_treasure.plan_effect(game_user_id, "恢复丹生效")
                    if effect_value is not None:
                        treasure = self._innate_treasure.resolve(treasure_guard.value["当前执掌"])
                        if effect_value.ability == "提高恢复量":
                            ratio = float(effect_value.values["比例"])
                            recovery_percent *= 1 + ratio
                            soul_percent *= 1 + ratio
                            activation = {
                                "编号": treasure.treasure_id,
                                "名称": treasure.name,
                                "权柄": treasure.authority,
                                "恢复增幅": ratio,
                            }
                    profile = await self._character.profile(game_user_id)
                    plan = await self._character.plan_recovery(
                        game_user_id,
                        resource=definition.resource,
                        recovery_percent=recovery_percent,
                        soul_percent=soul_percent,
                    )
                    operations = inventory.operations + (plan.operation, treasure_guard) + plan.source_operations
                    target_name = profile.name
                else:
                    plan = await self._companion.plan_recovery(
                        game_user_id,
                        resource=definition.resource,
                        recovery_percent=definition.recovery_percent,
                        soul_percent=definition.soul_percent,
                    )
                    operations = inventory.operations + plan.operations
                    target_name = self._companion.definition(
                        plan.companion_id
                    ).name
                effect = "恢复"
                resource = plan.resource
                before, after, recovered = plan.before, plan.after, plan.recovered
                secondary_resource = plan.secondary_resource
                secondary_recovered = plan.secondary_recovered
            elif self._medicine.is_battle(medicine_id):
                activation = None
                definition = self._medicine.battle(medicine_id, stack.grade.grade_id)
                prepared = PreparedBattleMedicine(
                    definition.medicine_id, definition.grade_id
                )
                if target == "人物":
                    profile = await self._character.profile(game_user_id)
                    plan = await self._character.plan_battle_medicine(
                        game_user_id, medicine=prepared, require_empty=True
                    )
                    operations = inventory.operations + (plan.operation,)
                    target_name = profile.name
                else:
                    plan = await self._companion.plan_battle_medicine(
                        game_user_id, medicine=prepared, require_empty=True
                    )
                    operations = inventory.operations + plan.operations
                    target_name = self._companion.definition(
                        plan.companion_id
                    ).name
                effect, resource = "寄存战丹", ""
                before = after = recovered = 0.0
                secondary_resource, secondary_recovered = "", 0.0
            else:
                raise MedicineFeatureError("该丹药必须通过对应的专属功能使用")
            payload = {
                "目标": target,
                "目标名称": target_name,
                "目标编号": game_user_id if target == "人物" else plan.companion_id,
                "请求丹药": query,
                "请求品级": requested_grade,
                "丹药编号": definition.medicine_id,
                "丹药名称": definition.name,
                "品级": definition.grade_id,
                "品级名称": definition.grade_name,
                "效果": effect,
                "资源": resource,
                "变化前": before,
                "变化后": after,
                "实际恢复": recovered,
                "附加资源": secondary_resource,
                "附加恢复": secondary_recovered,
                "先天灵宝": activation,
            }
            receipt = await self._database.commit(
                TransactionCommand(
                    game_user_id, request_id, "服丹", self._player_state.merge_guard(guards, operations), payload
                )
            )
        except StateConflictError as exc:
            if await self._database.committed_transaction(game_user_id, request_id) is not None:
                return await self.use(MedicineUseRequest(game_user_id, request_id, target, query, requested_grade))
            raise MedicineFeatureConflictError("角色或纳戒已经变化,请重试") from exc
        except IdempotencyConflictError as exc:
            if await self._database.committed_transaction(game_user_id, request_id) is not None:
                return await self.use(MedicineUseRequest(game_user_id, request_id, target, query, requested_grade))
            raise MedicineFeatureConflictError("请求编号已经用于其他操作") from exc
        except (
            AssetStateError,
            CharacterCultivationError,
            CompanionCultivationError,
            MedicineError,
            PlayerStateError,
        ) as exc:
            if await self._database.committed_transaction(game_user_id, request_id) is not None:
                return await self.use(MedicineUseRequest(game_user_id, request_id, target, query, requested_grade))
            if isinstance(exc, NoActiveCompanionError):
                code = "no_companion"
            elif isinstance(exc, InventoryInsufficientError):
                code = "no_medicine"
            elif isinstance(exc, (CharacterCultivationError, CompanionCultivationError)) and exc.reason == "资源已满":
                code = "resource_full"
            else:
                code = ""
            raise MedicineFeatureError(str(exc), code=code) from exc
        return _use_result(payload, replayed=receipt.replayed)

    async def set_automatic(self, request: AutoMedicineRequest) -> AutoMedicineResult:
        target = _target(request.target)
        game_user_id = _require_text(request.game_user_id, "game_user_id")
        request_id = _require_text(request.request_id, "request_id")
        if not isinstance(request.enabled, bool):
            raise MedicineFeatureError("自动用药开关必须是开或关")
        committed = await self._database.committed_transaction(game_user_id, request_id)
        if committed is not None:
            if committed.receipt.business_type != "设置自动用药":
                raise MedicineRequestConflict()
            return self._replayed_setting(target, request.enabled, committed.payload)
        try:
            guards = await self._player_state.plan_guard(game_user_id, self._medicine.setting_guard_rule)
            if target == "人物":
                profile = await self._character.profile(game_user_id)
                plan = await self._character.plan_medicine_setting(
                    game_user_id, enabled=request.enabled
                )
                target_name = profile.name
                operations = (plan.operation,)
            else:
                plan = await self._companion.plan_medicine_setting(
                    game_user_id, enabled=request.enabled
                )
                target_name = self._companion.definition(
                    plan.companion_id
                ).name
                operations = plan.operations
            payload = {
                "目标": target,
                "目标名称": target_name,
                "目标编号": game_user_id if target == "人物" else plan.companion_id,
                "开启": request.enabled,
            }
            receipt = await self._database.commit(
                TransactionCommand(
                    game_user_id,
                    request_id,
                    "设置自动用药",
                    self._player_state.merge_guard(guards, operations),
                    payload,
                )
            )
        except StateConflictError as exc:
            if await self._database.committed_transaction(game_user_id, request_id) is not None:
                return await self.set_automatic(request)
            raise MedicineStateChanged() from exc
        except IdempotencyConflictError as exc:
            if await self._database.committed_transaction(game_user_id, request_id) is not None:
                return await self.set_automatic(request)
            raise MedicineRequestConflict() from exc
        except (
            CharacterMedicineSettingUnchangedError, CompanionMedicineSettingUnchangedError,
            NoActiveCompanionError, CharacterNotFoundError,
        ) as exc:
            if await self._database.committed_transaction(game_user_id, request_id) is not None:
                return await self.set_automatic(request)
            if isinstance(exc, NoActiveCompanionError):
                raise NoCompanion() from exc
            if isinstance(exc, CharacterNotFoundError):
                raise NotCreated() from exc
            raise AlreadyTarget(request.enabled) from exc
        return AutoMedicineResult(
            target, target_name, request.enabled, receipt.replayed
        )

    async def _inventory_stack(
        self, game_user_id: str, medicine_id: str, grade: str
    ) -> InventoryStack:
        stacks = await self._asset.inventory_stacks(game_user_id, medicine_id)
        if grade:
            try:
                grade_id = self._asset.grade(grade).grade_id
            except AssetStateError as exc:
                raise MedicineFeatureError(str(exc), code="invalid_grade") from exc
            stacks = tuple(
                stack for stack in stacks if stack.grade.grade_id == grade_id
            )
        if not stacks:
            suffix = f" {grade }" if grade else ""
            raise MedicineFeatureError(f"纳戒中没有该丹药{suffix }", code="no_medicine")
        return min(stacks, key=lambda value: value.grade.order)

    def _replayed_use(
        self,
        target: str,
        medicine: str,
        grade: str,
        payload: Mapping[str, object],
    ) -> MedicineUseResult:
        if (
            _require_text(payload.get("目标"), "服丹事务.目标") != target
            or _require_text(payload.get("请求丹药"), "服丹事务.请求丹药") != medicine
            or _receipt_text(payload, "请求品级") != grade
        ):
            raise MedicineFeatureConflictError("服丹请求与已提交事务不一致")
        return _use_result(payload, replayed=True)

    @staticmethod
    def _replayed_setting(
        target: str, enabled: bool, payload: Mapping[str, object]
    ) -> AutoMedicineResult:
        if (
            _require_text(payload.get("目标"), "自动用药事务.目标") != target
            or payload.get("开启") is not enabled
        ):
            raise MedicineRequestConflict()
        _require_text(payload.get("目标编号"), "自动用药事务.目标编号")
        return AutoMedicineResult(
            target,
            _require_text(payload.get("目标名称"), "自动用药事务.目标名称"),
            enabled,
            True,
        )


def _use_result(value: Mapping[str, object], *, replayed: bool) -> MedicineUseResult:
    _require_text(value.get("目标编号"), "服丹事务.目标编号")
    if "先天灵宝" not in value:
        raise MedicineFeatureError("服丹事务缺少先天灵宝事实")
    return MedicineUseResult(
        _require_text(value.get("目标"), "服丹事务.目标"),
        _require_text(value.get("目标名称"), "服丹事务.目标名称"),
        _require_text(value.get("丹药编号"), "服丹事务.丹药编号"),
        _require_text(value.get("丹药名称"), "服丹事务.丹药名称"),
        _require_text(value.get("品级"), "服丹事务.品级"),
        _require_text(value.get("品级名称"), "服丹事务.品级名称"),
        _require_text(value.get("效果"), "服丹事务.效果"),
        _receipt_text(value, "资源"),
        _require_number(value.get("变化前"), "服丹事务.变化前"),
        _require_number(value.get("变化后"), "服丹事务.变化后"),
        _require_number(value.get("实际恢复"), "服丹事务.实际恢复"),
        replayed,
        _payload_activation(value.get("先天灵宝")),
        _receipt_text(value, "附加资源"),
        _require_number(value.get("附加恢复"), "服丹事务.附加恢复"),
    )


def _payload_activation(value: object) -> RecoveryTreasure | None:
    if value is None:
        return None
    if not isinstance(value, Mapping):
        raise MedicineFeatureError("服丹事务.先天灵宝必须是对象")
    name = _require_text(value.get("名称"), "服丹事务.先天灵宝.名称")
    _require_text(value.get("编号"), "服丹事务.先天灵宝.编号")
    _require_text(value.get("权柄"), "服丹事务.先天灵宝.权柄")
    if "恢复增幅" in value:
        ratio = _require_number(value["恢复增幅"], "服丹事务.先天灵宝.恢复增幅")
        if ratio < 0:
            raise MedicineFeatureError("服丹事务.先天灵宝.恢复增幅无效")
        return RecoveryTreasure(name, bonus_ratio=ratio)
    return RecoveryTreasure(
        name, historical_summary=_require_text(value.get("结果"), "服丹事务.先天灵宝.结果"),
    )


def _receipt_text(value: Mapping[str, object], key: str) -> str:
    result = value.get(key)
    if not isinstance(result, str):
        raise MedicineFeatureError(f"服丹事务.{key}必须是文本")
    return result


def _target(value: object) -> str:
    result = str(value or "").strip()
    if result not in {"人物", "道侣"}:
        raise MedicineFeatureError("服丹目标只能是人物或道侣")
    return result


def _require_text(value: object, label: str) -> str:
    return nonempty_text(value, label, error=MedicineFeatureError)


def _require_number(value: object, label: str) -> float:
    return number(value, label, error=MedicineFeatureError)


__all__ = ["MedicineFeature"]
