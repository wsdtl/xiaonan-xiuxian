"""人物培养的事务编排。"""

from __future__ import annotations

from plugins.xiuxian.game.core.database import replay_after_race

from plugins.xiuxian.game.core.asset import (
    InventoryStack,
    AssetService,
    AssetStateError,
    InventoryAdjustment,
    InventoryChangeError,
    LawReserveMissingError,
)

from collections.abc import Mapping

from plugins.xiuxian.game.core.character import (
    CharacterCultivationError,
    CharacterService,
    CharacterStateError,
    WeaponRetentionError,
)
from plugins.xiuxian.game.core.data import JsonDataError, JsonDataService, positive_int
from plugins.xiuxian.game.core.database import (
    DatabaseService,
    IdempotencyConflictError,
    StateConflictError,
    TransactionCommand,
)
from plugins.xiuxian.game.core.player_state import PlayerStateService, PlayerStateError
from plugins.xiuxian.game.core.forging import ForgingService
from plugins.xiuxian.game.core.growth import GrowthService, GrowthError
from plugins.xiuxian.game.core.innate_treasure import (
    InnateTreasureActivation,
    InnateTreasureService,
)
from plugins.xiuxian.game.core.item_catalog import ItemCatalogError, ItemCatalogService
from plugins.xiuxian.game.core.medicine import MedicineError, MedicineService
from plugins.xiuxian.game.features.presentation import require_mapping

from .failures import (
    GiftSelf, KeepWeapon, MissingWeapon, StateLimited, TargetMissing, WeaponAmbiguous, WeaponRequestConflict, WeaponStateChanged, WeaponUnknown,
)
from .contracts import (
    BreakthroughCandidate,
    BreakthroughOffer,
    CharacterBreakthroughRequest,
    CharacterBreakthroughResult,
    CharacterCultivationConflictError,
    CharacterCultivationFeatureError,
    CharacterEquipRequest,
    CharacterEquipResult,
    CharacterLawRequest,
    CharacterLawResult,
    WeaponGiftResult,
    CharacterUseTarget,
)
from plugins.xiuxian.game.features.peiyang_failures import FormatError, BreakthroughRequestConflict, BreakthroughStateChanged, MedicineMissing, MedicineNotInRing, WrongMedicine


class CharacterCultivationFeature:
    """组合核心服务完成人物培养，不拥有角色状态。"""

    def __init__(
        self,
        data: JsonDataService,
        character: CharacterService,
        assets: AssetService,
        items: ItemCatalogService,
        medicine: MedicineService,
        growth: GrowthService,
        forging: ForgingService,
        database: DatabaseService,
        innate_treasure: InnateTreasureService,
        player_state: PlayerStateService,
    ) -> None:
        self._data = data
        self._character = character
        self._assets = assets
        self._items = items
        self._medicine = medicine
        self._growth = growth
        self._forging = forging
        self._database = database
        self._innate_treasure = innate_treasure
        self._player_state = player_state
        self._initialized = False

    def initialize(self) -> None:
        if self._initialized:
            raise RuntimeError("人物培养玩法微服务已经初始化")
        for ready, label in (
            (self._character.status().initialized, "角色核心"),
            (self._assets.status().initialized, "资产核心"),
            (self._items.status().initialized, "物品核心"),
            (self._medicine.status().initialized, "丹药核心"),
            (self._growth.status().initialized, "成长核心"),
            (self._forging.status().initialized, "炼器核心"),
            (self._database.status().initialized, "数据库核心"),
            (self._innate_treasure.status().initialized, "先天灵宝核心"),
        ):
            if not ready:
                raise RuntimeError(f"{label }必须先于人物培养玩法启动")
        self._initialized = True

    async def breakthrough_offer(self, game_user_id: str) -> BreakthroughOffer:
        """能不能突破、下一境界是什么、本境界有哪些突破丹可用。

        规则（满级／下一境界／是否已突破）问角色核心，候选丹药问丹药核心——两边都是数据驱动，
        这一层只把两半拼成一份给卡片，不写死任何编号或境界名。
        """

        try:
            preview = await self._character.breakthrough_preview(game_user_id)
        except (CharacterStateError, CharacterCultivationError, ValueError) as exc:
            raise WeaponUnknown() from exc
        if not preview.can_breakthrough:
            return BreakthroughOffer(preview)
        medicines = self._medicine.breakthrough_medicines(preview.next_realm_id)
        return BreakthroughOffer(
            preview,
            tuple(
                BreakthroughCandidate(one.medicine_id, one.name, one.permanent)
                for one in medicines
            ),
        )

    async def resolve_use_target(
        self, game_user_id: str, identifier: str, *, request_id: str | None = None
    ) -> CharacterUseTarget:
        """把玩家写的名字/编号解析成一件可使用的构筑与可用位置。"""

        self._require_initialized()
        try:
            detail = self._items.inspect_entity(identifier)
        except ItemCatalogError as exc:
            raise WeaponUnknown() from exc
        if detail.category not in {"功法", "真意", "器律"}:
            raise CharacterCultivationFeatureError(
                code="unsupported_item", subject=detail.name
            )
        if request_id is not None:
            committed = await self._database.committed_transaction(game_user_id, request_id)
            if committed is not None:
                payload = committed.payload
                if detail.category == "器律":
                    business, content, position = "人物覆炼", "器律编号", "孔位"
                else:
                    business, content, position = "人物装配", "编号", "槽位"
                if (committed.receipt.business_type != business
                        or payload.get(content) != detail.item_id
                        or (business == "人物装配" and payload.get("类别") != detail.category)):
                    raise CharacterCultivationConflictError("请求编号已经用于其他使用意图")
                slot = positive_int(payload.get(position), "原使用位置", error=CharacterCultivationFeatureError)
                return CharacterUseTarget(detail.item_id, detail.name, detail.category, (slot,))
        try:
            profile = await self._character.profile(game_user_id)
        except (CharacterStateError, CharacterCultivationError) as exc:
            raise WeaponUnknown() from exc
        if detail.category == "器律":
            slots = tuple(range(1, profile.weapon.open_law_slots + 1))
        else:
            counts = dict(profile.cultivation_slots)
            slots = tuple(range(1, counts.get(detail.category, 0) + 1))
        if not slots:
            raise CharacterCultivationFeatureError(
                code="no_slot", subject=detail.category
            )
        return CharacterUseTarget(detail.item_id, detail.name, detail.category, slots)

    async def use(
        self,
        game_user_id: str,
        request_id: str,
        target: CharacterUseTarget,
        grade: str,
        slot: int,
    ) -> CharacterEquipResult | CharacterLawResult:
        """按构筑类别执行使用；位置校验只在这里做一次。"""

        if slot not in target.slots:
            raise CharacterCultivationFeatureError(
                code="invalid_slot", subject=str(slot)
            )
        if target.category == "器律":
            return await self.forge_law(
                CharacterLawRequest(game_user_id, request_id, target.item_id, slot)
            )
        if not str(grade or "").strip():
            raise CharacterCultivationFeatureError(code="grade_missing")
        return await self.equip(
            CharacterEquipRequest(
                game_user_id,
                request_id,
                target.category,
                target.item_id,
                grade,
                slot,
            )
        )

    @replay_after_race("request")
    async def equip(self, request: CharacterEquipRequest) -> CharacterEquipResult:
        self._require_initialized()
        content_id = self._resolve_entity(request.category, request.content)
        committed = await self._database.committed_transaction(
            request.game_user_id, request.request_id
        )
        if committed is not None:
            if committed.receipt.business_type != "人物装配":
                raise CharacterCultivationConflictError("请求编号已经用于其他操作")
            payload = require_mapping(committed.payload, "人物装配回执")
            try:
                grade_id = self._assets.grade(request.grade).grade_id
            except AssetStateError as exc:
                raise CharacterCultivationConflictError("请求编号已经用于其他装配") from exc
            if (
                str(payload.get("类别") or "") != request.category
                or str(payload.get("编号") or "") != content_id
                or str(payload.get("品级") or "") != grade_id
                or int(payload.get("槽位") or 0) != request.slot
            ):
                raise CharacterCultivationConflictError("请求编号已经用于其他装配")
            try:
                profile = await self._character.profile(request.game_user_id)
            except CharacterStateError as exc:
                raise WeaponUnknown() from exc
            content_name = str(payload.get("名称") or "").strip()
            if not content_name:
                content_name = self._entity_name(request.category, content_id)
            return CharacterEquipResult(
                profile,
                request.category,
                request.slot,
                content_name,
                True,
                _activation_from(payload.get("灵宝")),
            )
        try:
            plan = await self._character.plan_equip(
                request.game_user_id,
                category=request.category,
                content_id=content_id,
                grade_id=request.grade,
                slot=request.slot,
            )
            operations = list(
                ((plan.reserve_operation,) if plan.reserve_operation else ())
                + (plan.operation,)
            )
            receipt = await self._database.commit(
                TransactionCommand(
                    request.game_user_id,
                    request.request_id,
                    "人物装配",
                    tuple(operations),
                    {
                        "类别": plan.category,
                        "编号": plan.content_id,
                        "品级": plan.grade_id,
                        "槽位": plan.slot,
                        "名称": plan.content_name,
                    },
                )
            )
            profile = await self._character.profile(request.game_user_id)
        except StateConflictError as exc:
            raise CharacterCultivationConflictError(
                "人物修行槽或道藏已经变化,请重试"
            ) from exc
        except IdempotencyConflictError as exc:
            raise CharacterCultivationConflictError("请求编号已经用于其他操作") from exc
        except (AssetStateError, CharacterCultivationError, CharacterStateError) as exc:
            raise WeaponUnknown() from exc
        return CharacterEquipResult(
            profile,
            plan.category,
            plan.slot,
            plan.content_name,
            receipt.replayed,
        )

    @replay_after_race("request")
    async def breakthrough(
        self, request: CharacterBreakthroughRequest
    ) -> CharacterBreakthroughResult:
        self._require_initialized()
        if not isinstance(request.medicine, str):
            raise FormatError()
        medicine_id = self._resolve_medicine(request.medicine) if request.medicine.strip() else ""
        committed = await self._database.committed_transaction(
            request.game_user_id, request.request_id
        )
        if committed is not None:
            if committed.receipt.business_type != "人物突破":
                raise BreakthroughRequestConflict()
            payload = require_mapping(committed.payload, "人物突破回执")
            if not ("丹药编号" in payload and "丹药名称" in payload and "丹药品级" in payload and "突破后境界" in payload and "灵宝" in payload):
                raise CharacterCultivationConflictError("人物突破回执字段不完整")
            if payload["丹药编号"] != medicine_id:
                raise BreakthroughRequestConflict()
            try:
                profile = await self._character.profile(request.game_user_id)
            except CharacterStateError as exc:
                raise WeaponUnknown() from exc
            saved_treasure = payload.get("灵宝")
            treasure_minimum = saved_treasure.get("最低数量", 1) if isinstance(saved_treasure, Mapping) else 1
            if type(treasure_minimum) is not int or treasure_minimum < 1:
                raise CharacterCultivationConflictError("人物突破回执灵宝最低数量无效")
            return CharacterBreakthroughResult(
                profile,
                str(payload["丹药名称"]),
                str(payload["丹药品级"]),
                str(payload["突破后境界"]),
                True,
                str(saved_treasure.get("名称") or "") if isinstance(saved_treasure, Mapping) else "",
                treasure_minimum,
            )
        try:
            stack = await self._lowest_inventory_stack(request.game_user_id, medicine_id) if medicine_id else None
            medicine_name = self._medicine_name(medicine_id) if medicine_id else ""
            medicine_grade = stack.grade.name if stack is not None else ""
            activated_treasure = None
            permanent_ratio = 0.0
            permanent_minimum = 1
            treasure, treasure_guard = await self._innate_treasure.plan_active(request.game_user_id)
            treasure_effect = (treasure, treasure.effect) if treasure is not None and treasure.effect.node == "人物突破" else None
            if treasure_effect is not None:
                treasure, effect = treasure_effect
                if effect.ability == "提高永久属性":
                    permanent_ratio = float(effect.values["比例"])
                    permanent_minimum = int(effect.values["最低数量"])
            character_plan = await self._character.plan_breakthrough(
                request.game_user_id,
                medicine_id=medicine_id,
                permanent_attribute_ratio=permanent_ratio,
                permanent_attribute_minimum=permanent_minimum,
                permanent_attribute_multiplier=float(stack.grade.ability_multiplier) if stack is not None else 1.0,
            )
            if permanent_ratio and character_plan.permanent_attributes:
                activated_treasure = treasure
            inventory_operations = ()
            if stack is not None:
                inventory_plan = await self._assets.plan_inventory_changes(
                    request.game_user_id, (InventoryAdjustment(medicine_id, stack.grade.grade_id, -1),),
                )
                inventory_operations = inventory_plan.operations
            receipt = await self._database.commit(
                TransactionCommand(
                    request.game_user_id,
                    request.request_id,
                    "人物突破",
                    inventory_operations + (character_plan.operation, treasure_guard),
                    {
                        "丹药编号": medicine_id,
                        "丹药名称": medicine_name,
                        "丹药品级": medicine_grade,
                        "突破后境界": character_plan.realm_name_after,
                        "灵宝": {
                            "编号": activated_treasure.treasure_id,
                            "名称": activated_treasure.name,
                            "权柄": activated_treasure.authority,
                            "最低数量": permanent_minimum,
                        } if activated_treasure is not None else None,
                    },
                )
            )
            profile = await self._character.profile(request.game_user_id)
        except StateConflictError as exc:
            if await self._database.committed_transaction(request.game_user_id, request.request_id) is not None:
                return await self.breakthrough(request)
            raise CharacterCultivationConflictError(
                "人物或纳戒已经变化,请重试", code="状态变化",
            ) from exc
        except IdempotencyConflictError as exc:
            if await self._database.committed_transaction(request.game_user_id, request.request_id) is not None:
                return await self.breakthrough(request)
            raise BreakthroughRequestConflict() from exc
        except (
            AssetStateError,
            CharacterCultivationError,
            CharacterStateError,
            InventoryChangeError,
            GrowthError,
        ) as exc:
            if await self._database.committed_transaction(request.game_user_id, request.request_id) is not None:
                return await self.breakthrough(request)
            code = exc.reason if isinstance(exc, CharacterCultivationError) else ""
            raise CharacterCultivationFeatureError(str(exc), code=code) from exc
        return CharacterBreakthroughResult(
            profile,
            medicine_name,
            medicine_grade,
            character_plan.realm_name_after,
            receipt.replayed,
            activated_treasure.name if activated_treasure is not None else "",
            permanent_minimum,
        )

    @replay_after_race("request")
    async def forge_law(self, request: CharacterLawRequest) -> CharacterLawResult:
        self._require_initialized()
        positive_int(request.slot, "器律孔位", error=CharacterCultivationFeatureError)
        law_id = self._resolve_entity("器律", request.law)
        committed = await self._database.committed_transaction(
            request.game_user_id, request.request_id
        )
        if committed is not None:
            if committed.receipt.business_type != "人物覆炼":
                raise CharacterCultivationConflictError("请求编号已经用于其他操作")
            payload = require_mapping(committed.payload, "人物覆炼回执")
            if not ("器律名称" in payload and "武器实例" in payload):
                raise CharacterCultivationConflictError("人物覆炼回执字段不完整")
            if (
                str(payload.get("器律编号") or "") != law_id
                or int(payload.get("孔位") or 0) != request.slot
            ):
                raise CharacterCultivationConflictError("请求编号已经用于其他覆炼")
            try:
                profile = await self._character.profile(request.game_user_id)
            except CharacterStateError as exc:
                raise WeaponUnknown() from exc
            law_name = str(payload["器律名称"])
            return CharacterLawResult(
                profile, law_name, request.slot, True,
                str(payload["武器实例"]),
            )
        try:
            character_plan = await self._character.plan_weapon_law(
                request.game_user_id, law_id=law_id, slot=request.slot
            )
            reserve_plan = await self._assets.plan_law_reserve_consumption(
                request.game_user_id, law_id
            )
            receipt = await self._database.commit(
                TransactionCommand(
                    request.game_user_id,
                    request.request_id,
                    "人物覆炼",
                    (reserve_plan.operation, character_plan.operation),
                    {
                        "器律编号": law_id,
                        "器律名称": character_plan.law_name,
                        "孔位": request.slot,
                        "武器实例": character_plan.operation.value["装备"],
                    },
                )
            )
            profile = await self._character.profile(request.game_user_id)
        except StateConflictError as exc:
            raise CharacterCultivationConflictError(
                "武器或器藏已经变化,请重试"
            ) from exc
        except IdempotencyConflictError as exc:
            raise CharacterCultivationConflictError("请求编号已经用于其他操作") from exc
        except (AssetStateError, CharacterCultivationError, CharacterStateError) as exc:
            code = "no_law" if isinstance(exc, LawReserveMissingError) else ""
            raise CharacterCultivationFeatureError(str(exc), code=code) from exc
        return CharacterLawResult(
            profile, character_plan.law_name, character_plan.slot, receipt.replayed,
            str(character_plan.operation.value["装备"]),
        )

    async def _lowest_inventory_stack(
        self, game_user_id: str, item_id: str
    ) -> InventoryStack:
        stacks = await self._assets.inventory_stacks(game_user_id, item_id)
        if not stacks:
            raise MedicineNotInRing()
        return stacks[0]

    def _resolve_medicine(self, identifier: str) -> str:
        """突破丹按丹药核心解析：基础物品目录里没有丹药这一类。"""

        try:
            return self._medicine.resolve(identifier)
        except MedicineError as exc:
            raise MedicineMissing() from exc

    def _medicine_name(self, medicine_id: str) -> str:
        value = self._data.entity("丹药", medicine_id)
        name = value.get("名称")
        return str(name).strip() if name else medicine_id

    async def weapon_inventory(self, game_user_id: str):
        self._require_initialized()
        try:
            profile = await self._character.profile(game_user_id)
            return await self._character.weapon_instances(game_user_id), profile.weapon.uid
        except CharacterStateError as exc:
            raise WeaponUnknown() from exc

    async def equip_weapon(self, game_user_id: str, request_id: str, token: str):
        """切换实例与准入守卫同事务；重放只读原目标与结果。"""
        self._require_initialized()
        token = str(token or "").strip()
        if not token:
            raise MissingWeapon()
        def replay(committed):
            if (committed.receipt.business_type != "装备武器"
                    or committed.payload.get("请求武器") != token):
                raise CharacterCultivationConflictError("请求编号已经用于不同操作", code="请求冲突")
            return committed.payload
        committed = await self._database.committed_transaction(game_user_id, request_id)
        if committed is not None:
            return replay(committed)
        try:
            guards = await self._player_state.plan_guard(game_user_id, "自主空闲或休息且可行动")
            chosen = await self._select_weapon(game_user_id, token)
            mutation = await self._character.plan_weapon_equip(
                game_user_id, weapon_uid=str(chosen["唯一编号"]))
            payload = {"请求武器": token, "武器": chosen["唯一编号"],
                       "编号": chosen["编号"], "名称": chosen["名称"]}
            await self._database.commit(TransactionCommand(
                game_user_id, request_id, "装备武器",
                self._player_state.merge_guard(guards, (mutation,)), payload))
        except (StateConflictError, IdempotencyConflictError) as exc:
            committed = await self._database.committed_transaction(game_user_id, request_id)
            if committed is not None:
                return replay(committed)
            code = "请求冲突" if isinstance(exc, IdempotencyConflictError) else "状态变化"
            raise CharacterCultivationConflictError("人物状态或武器库已经变化,请重试", code=code) from exc
        except PlayerStateError as exc:
            raise StateLimited() from exc
        except CharacterStateError as exc:
            raise WeaponUnknown() from exc
        return payload

    async def _select_weapon(self, game_user_id: str, token: str) -> Mapping[str, object]:
        instances = await self._character.weapon_instances(game_user_id)
        matches = [row for row in instances if token in {
            str(row.get("唯一编号") or ""), str(row.get("编号") or ""), str(row.get("名称") or ""),
        }]
        if len(matches) != 1:
            raise WeaponAmbiguous()
        return matches[0]

    @replay_after_race()
    async def gift_weapon(
        self, game_user_id: str, request_id: str, target_name: str, token: str
    ) -> WeaponGiftResult:
        """按原请求回放或原子转赠；命令层只负责输入与回执。"""
        self._require_initialized()
        user, request = str(game_user_id or "").strip(), str(request_id or "").strip()
        target_name, token = str(target_name or "").strip(), str(token or "").strip()
        if not all((user, request, target_name, token)):
            raise CharacterCultivationFeatureError("赠送者,请求编号,目标及武器不能为空")
        committed = await self._database.committed_transaction(user, request)
        if committed is not None:
            if committed.receipt.business_type != "赠送武器":
                raise BreakthroughRequestConflict()
            payload = committed.payload
            required = {"请求目标", "请求武器", "目标", "目标名称", "武器", "编号", "名称"}
            if not required <= payload.keys():
                raise CharacterCultivationConflictError("赠送武器回执字段不完整")
            matches = payload["请求目标"] == target_name and payload["请求武器"] == token
            if not matches:
                raise CharacterCultivationConflictError("赠送请求与已提交事务不一致", code="请求冲突")
            return WeaponGiftResult(
                str(payload["目标"]), str(payload["目标名称"]),
                str(payload["武器"]), str(payload["编号"]),
                str(payload["名称"]), True,
            )
        target_game_user_id = await self._character.find_by_name(target_name)
        if target_game_user_id is None:
            raise TargetMissing()
        if target_game_user_id == user:
            raise GiftSelf()
        try:
            guards = await self._player_state.plan_guard(user, "自主空闲或休息且可行动")
            chosen = await self._select_weapon(user, token)
            uid = str(chosen["唯一编号"])
            left, right = await self._character.plan_weapon_transfer(user, target_game_user_id, weapon_uid=uid)
            receipt = await self._database.commit(TransactionCommand(
                user, request, "赠送武器", self._player_state.merge_guard(guards, (left, right)), {
                    "目标": target_game_user_id, "武器": uid, "编号": chosen["编号"],
                    "名称": chosen["名称"], "目标名称": target_name,
                    "请求目标": target_name, "请求武器": token,
                },
            ))
        except WeaponRetentionError as exc:
            raise KeepWeapon(exc.minimum) from exc
        except PlayerStateError as exc:
            raise StateLimited() from exc
        except CharacterStateError as exc:
            raise WeaponUnknown() from exc
        except StateConflictError as exc:
            raise CharacterCultivationConflictError("双方武器库已经变化,请重试", code="状态变化") from exc
        except IdempotencyConflictError as exc:
            raise BreakthroughRequestConflict() from exc
        return WeaponGiftResult(target_game_user_id, target_name, uid, str(chosen["编号"]),
                                str(chosen["名称"]), receipt.replayed)

    def _entity_name(self, section: str, entity_id: str) -> str:
        try:
            value = self._data.entity(section, entity_id)
        except JsonDataError:
            return entity_id
        return str(value.get("名称") or entity_id).strip()

    def _resolve_entity(self, section: str, identifier: str) -> str:
        query = str(identifier or "").strip()
        if not query:
            raise CharacterCultivationFeatureError(f"{section }编号或名称不能为空")
        try:
            self._data.entity(section, query)
        except JsonDataError:
            try:
                table = self._data.entities(section)
            except JsonDataError:
                raise CharacterCultivationFeatureError(
                    code="unsupported_category", subject=section
                ) from None
            matches = tuple(
                entity_id
                for entity_id, value in table.items()
                if str(value.get("名称") or "").strip() == query
            )
            if len(matches) != 1:
                raise CharacterCultivationFeatureError(
                    f"未找到唯一{section }:{query }"
                ) from None
            return matches[0]
        return query

    def _require_initialized(self) -> None:
        if not self._initialized:
            raise RuntimeError("人物培养玩法微服务尚未初始化")


def _activation_from(value: object) -> InnateTreasureActivation | None:
    if not isinstance(value, Mapping):
        return None
    treasure_id = str(value.get("编号") or "").strip()
    name = str(value.get("名称") or "").strip()
    authority = str(value.get("权柄") or "").strip()
    summary = str(value.get("说明") or "").strip()
    if not all((treasure_id, name, authority, summary)):
        return None
    return InnateTreasureActivation(treasure_id, name, authority, summary)


__all__ = ["CharacterCultivationFeature"]
