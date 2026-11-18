"""道侣交谈、赠礼、邀约与暂别的事务编排。"""

from __future__ import annotations

from game.core.companion import (
    CompanionDefinition,
    CompanionFarewellError,
    CompanionGiftError,
    CompanionInvitationError,
    CompanionNotFoundError,
    CompanionService,
    CompanionStateError,
)
from game.core.item_catalog import (
    ItemCatalogError,
    ItemDetail,
    ItemCatalogService,
    ItemNameAmbiguousError,
    ItemNotFoundError,
)

from game.core.asset import (
    AssetGrade,
    AssetService,
    InventoryAdjustment,
    InventoryChangeError,
)

from collections.abc import Iterable, Mapping
import random
from datetime import datetime
from decimal import ROUND_HALF_UP, Decimal

from game.core.character import CharacterService
from game.core.data import JsonDataService
from game.core.database import (
    DatabaseService,
    IdempotencyConflictError,
    StateConflictError,
    StateMutation,
    LocationMutation,
    TransactionCommand,
)
from game.core.innate_treasure import (
    InnateTreasureActivation,
    InnateTreasureService,
    activation_payload,
)
from game.core.player_state import PlayerStateService, PlayerStateError
from game.core.location import LocationService
from game.core.world import LocationQuery, WorldService
from game.features.presentation import ItemRefError, parse_item_ref

from .contracts import (
    CompanionAccessError,
    CompanionAction,
    CompanionConflictError,
    CompanionConversation,
    CompanionCopy,
    CompanionFarewellRequest,
    CompanionFarewellResult,
    CompanionGiftRequest,
    CompanionGiftResult,
    CompanionInvitationRequest,
    CompanionInvitationResult,
    CompanionQueryError,
    CompanionRosterView,
    CompanionView,
)
from .presentation import (
    CompanionButton,
    load_companion_presentation,
    render_action,
)

_AFFECTION_QUANTUM = Decimal("0.1")


class CompanionInteractionFeature:
    """组合核心服务完成道侣结交，不持有第二份关系状态。"""

    def __init__(
        self,
        data: JsonDataService,
        companion: CompanionService,
        item_catalog: ItemCatalogService,
        asset: AssetService,
        character: CharacterService,
        location: LocationService,
        world: WorldService,
        database: DatabaseService,
        innate_treasure: InnateTreasureService,
        player_state: PlayerStateService,
    ) -> None:
        self._data = data
        self._companion = companion
        self._item_catalog = item_catalog
        self._asset = asset
        self._character = character
        self._location = location
        self._world = world
        self._database = database
        self._innate_treasure = innate_treasure
        self._player_state = player_state
        self._initialized = False
        self._copy: CompanionCopy | None = None
        self._buttons: tuple[CompanionButton, ...] = ()
        self._random = random.SystemRandom()

    def initialize(self) -> None:
        if self._initialized:
            raise RuntimeError("道侣结交玩法微服务已经初始化")
        for status, label in (
            (self._companion.status().initialized, "道侣核心"),
            (self._item_catalog.status().initialized, "物品查询核心"),
            (self._asset.status().initialized, "资产核心"),
            (self._character.status().initialized, "角色核心"),
            (self._location.status().initialized, "位置核心"),
            (self._world.status().initialized, "世界核心"),
            (self._database.status().initialized, "数据库核心"),
            (self._innate_treasure.status().initialized, "先天灵宝核心"),
            (self._player_state.status().initialized, "人物状态核心"),
        ):
            if not status:
                raise RuntimeError(f"{label }必须先于道侣结交玩法启动")
        self._copy, self._buttons = load_companion_presentation(
            self._data.dataset("道侣展示")
        )
        self._initialized = True

    def copy(self) -> CompanionCopy:
        self._require_initialized()
        if self._copy is None:
            raise RuntimeError("道侣展示契约尚未完成初始化")
        return self._copy

    async def converse_from_text(
        self, game_user_id: str, raw_message: str
    ) -> CompanionConversation:
        query = str(raw_message or "").strip()
        if not query:
            raise CompanionQueryError(self._command_text("交谈格式"))
        return await self.converse(game_user_id, query)

    async def gift_from_text(
        self, game_user_id: str, request_id: str, raw_message: str
    ) -> CompanionGiftResult:
        parts = str(raw_message or "").split()
        if len(parts) < 2 or len(parts) > 4:
            raise CompanionQueryError(self._command_text("赠予格式"))
        companion, item = parts[:2]
        grade = ""
        quantity = 1
        try:
            ref = parse_item_ref(item)
        except ItemRefError:
            ref = None
        if ref is not None and ref.grade:
            item, grade = ref.item, ref.grade
        rest = parts[2:]
        if len(rest) == 1:
            if rest[0].isdecimal():
                quantity = int(rest[0])
            elif grade:
                raise CompanionQueryError(self._command_text("赠予格式"))
            else:
                grade = rest[0]
        elif len(rest) == 2:
            if grade:
                raise CompanionQueryError(self._command_text("赠予格式"))
            grade = rest[0]
            if not rest[1].isdecimal():
                raise CompanionQueryError(self._command_text("赠礼数量"))
            quantity = int(rest[1])
        if quantity < 1:
            raise CompanionQueryError(self._command_text("赠礼数量"))
        return await self.gift(
            CompanionGiftRequest(
                game_user_id, request_id, companion, item, grade, quantity
            )
        )

    async def invite_from_text(
        self, game_user_id: str, request_id: str, raw_message: str
    ) -> CompanionInvitationResult:
        query = str(raw_message or "").strip()
        if not query:
            raise CompanionQueryError(self._command_text("邀约格式"))
        return await self.invite(
            CompanionInvitationRequest(game_user_id, request_id, query)
        )

    async def farewell_from_text(
        self, game_user_id: str, request_id: str, raw_message: str
    ) -> CompanionFarewellResult:
        query = str(raw_message or "").strip()
        if not query:
            raise CompanionQueryError(self._command_text("暂别格式"))
        return await self.farewell(
            CompanionFarewellRequest(game_user_id, request_id, query)
        )

    def _command_text(self, key: str) -> str:
        return str(self.copy().text["命令"].get(key, "写法"))

    async def inspect(self, game_user_id: str, companion: str) -> CompanionView:
        self._require_initialized()
        definition = self._resolve_companion(companion)
        return await self._view(game_user_id, definition.companion_id)

    async def converse(
        self, game_user_id: str, companion: str
    ) -> CompanionConversation:
        self._require_initialized()
        definition = self._resolve_companion(companion)
        view = await self._view(game_user_id, definition.companion_id)
        return CompanionConversation(view, self._choice(definition.dialogue.daily))

    def _reward_detail(self, item_id: str) -> ItemDetail:
        """圆满回礼的明细：可能是丹药，而物品目录只收基础物品。

        丹药有自己的实体表——照 core 里其它地方的做法取「名称」，
        别让玩家看到「未找到物品编号：100002」这种机器编号。
        """
        try:
            return self._item_catalog.get(item_id)
        except ItemCatalogError:
            value = self._data.entity("丹药", item_id)
            return ItemDetail(
                item_id=item_id,
                category="丹药",
                name=str(value.get("名称") or "").strip() or item_id,
                description=str(value.get("说明") or "").strip(),
                fields={},
                section="丹药",
            )

    async def gift(self, request: CompanionGiftRequest) -> CompanionGiftResult:
        self._require_initialized()
        definition = self._resolve_companion(request.companion)
        if type(request.quantity) is not int or request.quantity < 1:
            raise CompanionQueryError("赠礼数量必须是正整数")
        item = self._resolve_item(request.item)
        grade_query = str(request.grade or "").strip()
        if grade_query:
            try:
                grade_query = self._asset.grade(grade_query).grade_id
            except InventoryChangeError as exc:
                raise CompanionQueryError(str(exc)) from exc
        parameters = {"道侣编号": definition.companion_id, "物品编号": item.item_id,
                      "指定品级": grade_query, "数量": request.quantity}
        payload = await self._committed(request.game_user_id, request.request_id, "道侣赠礼", parameters)
        if payload is not None:
            return await self._gift_result(request.game_user_id, payload, replayed=True)
        guards = await self._interaction_guard(request.game_user_id, definition.companion_id)
        view = await self._view(
            request.game_user_id,
            definition.companion_id,
        )
        preference = (
            self._companion.gift_preference(definition.companion_id, item.item_id)
            if item.category == "灵植"
            else "拒绝"
        )
        if preference == "拒绝":
            return CompanionGiftResult(
                view,
                item,
                None,
                request.quantity,
                Decimal(0),
                False,
                "拒绝",
                Decimal(0),
                self._choice(definition.dialogue.refuse_gift),
                Decimal(0),
                view.relation.current_affection,
                view.relation.current_affection,
                None,
                None,
                0,
                False,
                False,
            )
        grade = await self._gift_grade(
            request.game_user_id,
            item.item_id,
            request.grade,
        )
        preference_multiplier = (
            self._companion.rules().favorite_gift_multiplier
            if preference == "偏爱"
            else self._companion.rules().acceptable_gift_multiplier
        )
        affection_gain = (
            self._companion.rules().base_affection_per_item
            * preference_multiplier
            * grade.ability_multiplier
            * request.quantity
        ).quantize(_AFFECTION_QUANTUM, rounding=ROUND_HALF_UP)
        activation: InnateTreasureActivation | None = None
        if preference == "偏爱":
            treasure_effect = await self._innate_treasure.effect(
                request.game_user_id, "道侣赠礼"
            )
            if treasure_effect is not None:
                treasure, effect = treasure_effect
                if effect.ability == "提高偏爱好感":
                    ratio = Decimal(str(effect.values["比例"]))
                    before_treasure = affection_gain
                    affection_gain = (affection_gain * (Decimal(1) + ratio)).quantize(
                        _AFFECTION_QUANTUM, rounding=ROUND_HALF_UP
                    )
                    activation = InnateTreasureActivation(
                        treasure.treasure_id,
                        treasure.name,
                        treasure.authority,
                        f"偏爱好感 {before_treasure } → {affection_gain }",
                    )
        base_affection = (
            self._companion.rules().base_affection_per_item * request.quantity
        )
        occurred_at = _now()
        try:
            relation_plan = await self._companion.plan_gift(
                request.game_user_id,
                definition.companion_id,
                item_id=item.item_id,
                grade_id=grade.grade_id,
                quantity=request.quantity,
                affection_gain=affection_gain,
                occurred_at=occurred_at,
            )
        except (CompanionGiftError, CompanionStateError) as exc:
            raise CompanionQueryError(str(exc)) from exc
        adjustments = [
            InventoryAdjustment(item.item_id, grade.grade_id, -request.quantity)
        ]
        reward_item = None
        reward_grade = None
        reward_quantity = 0
        if relation_plan.first_full:
            reward = definition.reward
            reward_item = self._reward_detail(reward.item_id)
            reward_grade = self._asset.grade(reward.grade_id)
            reward_quantity = reward.quantity
            adjustments.append(
                InventoryAdjustment(
                    reward.item_id,
                    reward.grade_id,
                    reward.quantity,
                )
            )
        dialogue = self._gift_dialogue(definition, preference)
        payload = {
            **parameters, "品级": grade.grade_id, "基础好感": str(base_affection),
            "喜好": preference, "喜好倍率": str(preference_multiplier), "话语": dialogue,
            "好感": str(affection_gain),
            "原好感": str(relation_plan.relation_before.current_affection),
            "现好感": str(relation_plan.relation_after.current_affection),
            "回礼编号": reward_item.item_id if reward_item else "",
            "回礼品级": reward_grade.grade_id if reward_grade else "",
            "回礼数量": reward_quantity, "首次圆满": relation_plan.first_full,
            "先天灵宝": activation_payload(activation) if activation else None,
        }
        try:
            inventory_plan = await self._asset.plan_inventory_changes(
                request.game_user_id,
                adjustments,
            )
            receipt = await self._database.commit(
                TransactionCommand(
                    request.game_user_id,
                    request.request_id,
                    "道侣赠礼",
                    inventory_plan.operations + (relation_plan.operation,) + tuple(
                        row for row in guards if not (isinstance(row, StateMutation)
                        and row.state_type == "companion_active" and row.value is None)),
                    payload,
                )
            )
        except InventoryChangeError as exc:
            raise CompanionQueryError(str(exc)) from exc
        except StateConflictError as exc:
            raise CompanionConflictError(str(exc)) from exc
        except IdempotencyConflictError as exc:
            raise CompanionConflictError("请求编号已经提交，请按原参数重试") from exc
        return await self._gift_result(request.game_user_id, payload, replayed=receipt.replayed)

    def _gift_dialogue(self, definition: CompanionDefinition, preference: str) -> str:
        if preference == "偏爱":
            return self._choice(definition.dialogue.accept_gift)
        return (
            self.copy().text["赠礼"]["合意话语"].format_map({"名称": definition.name})
        )

    async def invite(
        self, request: CompanionInvitationRequest
    ) -> CompanionInvitationResult:
        self._require_initialized()
        definition = self._resolve_companion(request.companion)
        parameters = {"道侣编号": definition.companion_id}
        payload = await self._committed(request.game_user_id, request.request_id, "邀约道侣", parameters)
        if payload is not None:
            return await self._invitation_result(request.game_user_id, payload, replayed=True)
        guards = await self._interaction_guard(request.game_user_id, definition.companion_id)
        profile = await self._character.profile(request.game_user_id)
        try:
            plan = await self._companion.plan_invitation(
                request.game_user_id,
                definition.companion_id,
                player_gender=profile.gender,
                occurred_at=_now(),
            )
        except (CompanionInvitationError, CompanionStateError) as exc:
            raise CompanionQueryError(str(exc)) from exc
        payload = {**parameters, "首次邀约": plan.first_invitation,
                   "已经同行": plan.already_active, "话语": definition.dialogue.invitation}
        # 同行位由邀约计划写入；守卫持有的同址快照只用于核对计划版本。
        active_guard = next(row for row in guards if isinstance(row, StateMutation) and row.state_type == "companion_active")
        active_operation = next((row for row in plan.operations if row.state_type == "companion_active"), active_guard)
        if active_operation.expected_version != active_guard.expected_version:
            raise CompanionConflictError("同行状态已经变化")
        guards = tuple(row for row in guards if row is not active_guard)
        operations = plan.operations if not plan.already_active else plan.operations + (active_guard,)
        try:
            receipt = await self._database.commit(
                TransactionCommand(
                    request.game_user_id,
                    request.request_id,
                    "邀约道侣",
                    operations + guards,
                    payload,
                )
            )
        except StateConflictError as exc:
            raise CompanionConflictError(str(exc)) from exc
        except IdempotencyConflictError as exc:
            raise CompanionConflictError("请求编号已经提交，请按原参数重试") from exc
        return await self._invitation_result(request.game_user_id, payload, replayed=receipt.replayed)

    async def farewell(
        self, request: CompanionFarewellRequest
    ) -> CompanionFarewellResult:
        self._require_initialized()
        definition = self._resolve_companion(request.companion)
        parameters = {"道侣编号": definition.companion_id}
        payload = await self._committed(request.game_user_id, request.request_id, "暂别道侣", parameters)
        if payload is not None:
            self._require_facts(payload, ("话语",))
            return CompanionFarewellResult(definition, payload["话语"], True)
        guards = await self._interaction_guard(request.game_user_id, definition.companion_id)
        payload = {**parameters, "话语": definition.dialogue.farewell}
        try:
            plan = await self._companion.plan_farewell(
                request.game_user_id,
                definition.companion_id,
            )
            active_guard = next(row for row in guards if isinstance(row, StateMutation) and row.state_type == "companion_active")
            if plan.operation.expected_version != active_guard.expected_version:
                raise CompanionConflictError("同行状态已经变化")
            receipt = await self._database.commit(
                TransactionCommand(
                    request.game_user_id,
                    request.request_id,
                    "暂别道侣",
                    (plan.operation,) + tuple(row for row in guards
                        if not (isinstance(row, StateMutation) and row.state_type == "companion_active")),
                    payload,
                )
            )
        except CompanionFarewellError as exc:
            raise CompanionQueryError(str(exc)) from exc
        except StateConflictError as exc:
            raise CompanionConflictError(str(exc)) from exc
        except IdempotencyConflictError as exc:
            raise CompanionConflictError("请求编号已经提交，请按原参数重试") from exc
        return CompanionFarewellResult(
            definition,
            definition.dialogue.farewell,
            receipt.replayed,
        )

    def actions(self, page: str, view: CompanionView) -> tuple[CompanionAction, ...]:
        self._require_initialized()
        result: list[CompanionAction] = []
        active_here = (
            view.active is not None
            and view.active.companion_id == view.definition.companion_id
        )
        for button in self._buttons:
            if button.page != page:
                continue
            if button.condition == "可邀约" and not view.can_invite:
                continue
            if button.condition == "同行中" and not active_here:
                continue
            result.append(render_action(button, view.definition.companion_id))
        return tuple(result)

    def format_actions(self, page: str) -> tuple[CompanionAction, ...]:
        """格式与提示类回执的动作：只给该命令页面的「查看帮助」。"""

        self._require_initialized()
        return tuple(
            render_action(button, "") for button in self._buttons if button.page == page
        )

    def farewell_actions(self, companion_id: str) -> tuple[CompanionAction, ...]:
        self._require_initialized()
        definition = self._companion.definition(companion_id)
        return tuple(
            render_action(button, definition.companion_id)
            for button in self._buttons
            if button.page == "暂别" and not button.condition
        )

    async def _view(
        self,
        game_user_id: str,
        companion_id: str,
        *, check_access: bool = True,
    ) -> CompanionView:
        definition = self._companion.definition(companion_id)
        relation = await self._companion.relation(game_user_id, definition.companion_id)
        active = await self._companion.active(game_user_id)
        accessible = active is not None and active.companion_id == definition.companion_id
        if not accessible:
            current = await self._location.current(game_user_id)
            place = self._world.locate(LocationQuery(xy=current.xy))
            accessible = current.space_type == "地表" and place.location_name == definition.location_name
        if check_access and not accessible:
            raise CompanionAccessError(
                f"{definition.name}如今不在此处；可前往{definition.location_name}寻访"
            )
        profile = await self._character.profile(game_user_id)
        first_gender_allowed = (
            bool(relation.first_invited_at) or profile.gender != definition.gender
        )
        can_invite = (
            accessible
            and relation.current_affection >= self._companion.rules().invitation_affection
            and active is None
            and first_gender_allowed
        )
        is_active = (
            active is not None and active.companion_id == definition.companion_id
        )
        return CompanionView(
            definition,
            relation,
            active,
            relation.version > 0,
            is_active,
            can_invite,
        )

    async def roster(self, game_user_id: str) -> tuple[CompanionRosterView, ...]:
        """当前同行与已邀约道侣的只读列表；不要求玩家站在对方地点。"""

        entries = await self._companion.invited(game_user_id)
        active = await self._companion.active(game_user_id)
        profile = await self._character.profile(game_user_id)
        current = await self._location.current(game_user_id)
        place = self._world.locate(LocationQuery(xy=current.xy))
        invitation = self._companion.rules().invitation_affection
        views: list[CompanionRosterView] = []
        for entry in entries:
            definition = entry.definition
            relation = entry.relation
            first_gender_allowed = (
                bool(relation.first_invited_at) or profile.gender != definition.gender
            )
            at_location = (
                entry.is_active or (current.space_type == "地表" and place.location_name == definition.location_name)
            )
            can_invite = (
                relation.current_affection >= invitation
                and active is None
                and first_gender_allowed
                and at_location
            )
            views.append(
                CompanionRosterView(
                    definition,
                    relation,
                    entry.is_active,
                    entry.level,
                    entry.realm_name,
                    at_location,
                    can_invite,
                )
            )
        return tuple(views)

    async def _committed(
        self, game_user_id: str, request_id: str, business_type: str,
        parameters: Mapping[str, object],
    ) -> Mapping[str, object] | None:
        committed = await self._database.committed_transaction(game_user_id, request_id)
        if committed is None:
            return None
        if committed.receipt.business_type != business_type:
            raise CompanionConflictError("请求编号已经用于其他操作")
        self._require_facts(committed.payload, parameters)
        if any(committed.payload[key] != value for key, value in parameters.items()):
            raise CompanionConflictError("请求参数与已提交事务不一致")
        return committed.payload

    @staticmethod
    def _require_facts(payload: object, fields: Iterable[str]) -> None:
        if not isinstance(payload, Mapping) or any(key not in payload for key in fields):
            raise CompanionConflictError("道侣事务回执字段不完整")

    async def _gift_result(
        self, game_user_id: str, payload: Mapping[str, object], *, replayed: bool,
    ) -> CompanionGiftResult:
        self._require_facts(payload, ("道侣编号", "物品编号", "品级", "数量", "基础好感", "喜好",
            "喜好倍率", "话语", "好感", "原好感", "现好感", "回礼编号", "回礼品级",
            "回礼数量", "首次圆满", "先天灵宝"))
        activation = payload["先天灵宝"]
        if activation is not None:
            self._require_facts(activation, ("编号", "名称", "权柄", "结果"))
            activation = InnateTreasureActivation(activation["编号"], activation["名称"],
                                                 activation["权柄"], activation["结果"])
        return CompanionGiftResult(
            await self._view(game_user_id, payload["道侣编号"], check_access=False),
            self._resolve_item(payload["物品编号"]), self._asset.grade(payload["品级"]),
            payload["数量"], Decimal(payload["基础好感"]), True, payload["喜好"],
            Decimal(payload["喜好倍率"]), payload["话语"], Decimal(payload["好感"]),
            Decimal(payload["原好感"]), Decimal(payload["现好感"]),
            self._reward_detail(payload["回礼编号"]) if payload["回礼编号"] else None,
            self._asset.grade(payload["回礼品级"]) if payload["回礼品级"] else None,
            payload["回礼数量"], payload["首次圆满"], replayed, activation)

    async def _invitation_result(
        self, game_user_id: str, payload: Mapping[str, object], *, replayed: bool,
    ) -> CompanionInvitationResult:
        self._require_facts(payload, ("道侣编号", "首次邀约", "已经同行", "话语"))
        instance = await self._companion.instance(game_user_id, payload["道侣编号"])
        if instance is None:
            raise CompanionQueryError("曾经邀约的道侣缺少轻实例")
        return CompanionInvitationResult(
            await self._view(game_user_id, payload["道侣编号"], check_access=False),
            instance, payload["话语"], payload["首次邀约"], payload["已经同行"], replayed)

    async def _interaction_guard(
        self, game_user_id: str, companion_id: str,
    ) -> tuple[StateMutation | LocationMutation, ...]:
        try:
            guards = await self._player_state.plan_guard(game_user_id, "自主空闲或休息且可行动")
        except PlayerStateError as exc:
            raise CompanionConflictError(str(exc)) from exc
        active = await self._companion.active(game_user_id)
        active_guard = StateMutation(game_user_id, "companion_active", "main",
            {"道侣编号": active.companion_id} if active else None, active.version if active else 0)
        if active is not None and active.companion_id == companion_id:
            return guards + (active_guard,)
        current = await self._location.current(game_user_id)
        definition = self._companion.definition(companion_id)
        location = self._world.locate(LocationQuery(xy=current.xy))
        if current.space_type != "地表" or location.location_name != definition.location_name:
            raise CompanionAccessError(f"{definition.name}如今不在此处；可前往{definition.location_name}寻访")
        return guards + (active_guard, LocationMutation(game_user_id, current.xy,
            current.version, current.space_type, current.space_id))

    async def _gift_grade(
        self, game_user_id: str, item_id: str, query: str
    ) -> AssetGrade:
        if str(query or "").strip():
            try:
                return self._asset.grade(query)
            except InventoryChangeError as exc:
                raise CompanionQueryError(str(exc)) from exc
        stacks = await self._asset.inventory_stacks(game_user_id, item_id)
        if not stacks:
            raise CompanionQueryError("纳戒中没有这株灵植")
        if len(stacks) > 1:
            choices = "、".join(stack.grade.name for stack in stacks)
            raise CompanionQueryError(f"这株灵植有多个品级，请明确指定：{choices }")
        return stacks[0].grade

    def _resolve_companion(self, value: str) -> CompanionDefinition:
        try:
            return self._companion.definition(value)
        except CompanionNotFoundError as exc:
            raise CompanionQueryError(str(exc)) from exc

    def _resolve_item(self, value: str) -> ItemDetail:
        try:
            return self._item_catalog.inspect(value)
        except ItemNameAmbiguousError as exc:
            choices = "、".join(
                f"{item .name }({item .item_id })" for item in exc.candidates
            )
            raise CompanionQueryError(
                f"物品名称不唯一，请使用编号：{choices }"
            ) from exc
        except ItemNotFoundError as exc:
            raise CompanionQueryError(str(exc)) from exc

    def _choice(self, values: tuple[str, ...]) -> str:
        return self._random.choice(values)

    def _require_initialized(self) -> None:
        if not self._initialized:
            raise RuntimeError("道侣结交玩法微服务尚未初始化")


def _now() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


__all__ = ["CompanionInteractionFeature"]
