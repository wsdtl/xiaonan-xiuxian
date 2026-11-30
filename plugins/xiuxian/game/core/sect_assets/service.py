"""由宗门 JSON 驱动的万珍殿成品账本与炼制贡献。

双份设定：本注释 + 文档/设计/基础玩法规则.md。
宗门公共资产、藏经阁、炼制设施、资源生产、贡献等级和宗门战由各自领域规则管理。
"""

from __future__ import annotations

from collections.abc import Sequence, Mapping
from dataclasses import asdict, replace
from plugins.xiuxian.game.core.database import (
    DatabaseMutation,
    StateAddress,
    SharedMemberMutation,
    LocationMutation,
    DatabaseService,
    IdempotencyConflictError,
    SharedConstraintError,
    SharedEntityMutation,
    StateConflictError,
    StateMutation,
    TransactionCommand,
)

from plugins.xiuxian.game.core.sect import SectMember, SectService
from plugins.xiuxian.game.core.location import LocationService
from plugins.xiuxian.game.core.item_catalog import MATERIAL_CATEGORIES, MATERIAL_CATEGORY_SET
from plugins.xiuxian.game.core.player_state import PlayerStateService, PlayerStateError

from decimal import ROUND_FLOOR, Decimal
from math import ceil

from plugins.xiuxian.game.core.asset import (
    InventoryInsufficientError,
    LawReserveMissingError,
    AssetEntry,
    AssetService,
    AssetStateError,
    InventoryAdjustment,
    ItemRef,
    format_item_ref,
)
from plugins.xiuxian.game.core.character import (
    CharacterCultivationError,
    CharacterSpiritStoneInsufficientError,
    CharacterService,
    CharacterStateError,
)
from plugins.xiuxian.game.core.data import (
    JsonDataError,
    JsonDataService,
    require_mapping,
    positive_int,
    nonnegative_int,
    nonempty_text,
)
from plugins.xiuxian.game.core.innate_treasure import (
    InnateTreasureService,
)

from .contracts import (
    SectAssetEntry,
    SectAssetError,
    SectAssetStatus,
    SectAssetTransfer,
    SectAssetVault,
    ContributionTreasure,
    SectCraftAssetPlan,
    SectFormationConsumptionPlan,
    ProductTakePlan,
    ContributionBoostPlan,
    ChangeEntryRequest,
    DonateProductRequest,
    CraftAssetRequest,
    GrantProductRequest,
    TransferRequest,
)
from .failures import (
    CategoryInvalid, ExtraGrade, FormationLimitOne, FormationMismatch, HoldingShort, MedicineInvalid, MembersOnly, NoEntry, NoSupply, NotMember, ParkOnly, PermissionDenied, QuantityShort, ReceiverNotCreated, StateLimited, WanzhenRequestConflict, WanzhenStateChanged,
)

WANZHEN_TYPE = "宗门万珍殿"


class SectAssetService:
    """保存宗门公共资源，不拥有成员关系或个人资产。"""

    def __init__(
        self,
        data: JsonDataService,
        database: DatabaseService,
        sect: SectService,
        asset: AssetService,
        character: CharacterService,
        innate_treasure: InnateTreasureService,
        location: LocationService,
        player_state: PlayerStateService,
    ) -> None:
        self._data = data
        self._database = database
        self._sect = sect
        self._asset = asset
        self._character = character
        self._innate_treasure = innate_treasure
        self._location = location
        self._player_state = player_state
        self._guard_rule = ""
        self._initialized = False
        self._products: tuple[str, ...] = ()
        self._contribution_price_field = ""
        self._contribution_divisor = 0

    def initialize(self) -> SectAssetStatus:
        if self._initialized:
            raise RuntimeError("宗门公共资产核心已经初始化")
        if not self._innate_treasure.status().initialized:
            raise RuntimeError("先天灵宝核心必须先于宗门公共资产核心启动")
        wanzhen = require_mapping(
            self._data.dataset("万珍殿存储规则").get("万珍殿"), "宗门/万珍殿.json"
        )
        storing = require_mapping(wanzhen.get("存入"), "万珍殿.存入")
        distribution = require_mapping(wanzhen.get("发放"), "万珍殿.发放")
        self._guard_rule = nonempty_text(storing.get("状态守卫"), "万珍殿.存入.状态守卫")
        if distribution.get("状态守卫") != self._guard_rule or storing.get("成员") != "本宗成员" or distribution.get("目标") != "本宗成员":
            raise JsonDataError("万珍殿成员及状态守卫声明无效")
        self._products = _require_texts(wanzhen.get("成品类别"), "万珍殿.成品类别")
        if self._products != ("丹药", "器律", "阵法"):
            raise JsonDataError("万珍殿成品类别与正式资产分类不一致")
        sect_rule = require_mapping(
            self._data.dataset("宗门创造规则").get("宗门"), "宗门事务/宗门.json"
        )
        contribution = require_mapping(sect_rule.get("贡献"), "宗门.贡献")
        sources = require_mapping(contribution.get("来源"), "宗门.贡献.来源")
        craft = require_mapping(sources.get("炼制"), "宗门.贡献.来源.炼制")
        self._contribution_price_field = nonempty_text(
            craft.get("计价字段"), "宗门.贡献.来源.炼制.计价字段"
        )
        if craft.get("使用品级价格系数") is not True:
            raise JsonDataError("炼制贡献必须使用品级价格系数")
        self._contribution_divisor = positive_int(
            craft.get("贡献除数"), "宗门.贡献.来源.炼制.贡献除数"
        )
        if craft.get("取整") != "向下取整":
            raise JsonDataError("炼制贡献取整必须是向下取整")
        declared = _require_texts(
            craft.get("类别"), "宗门.贡献.来源.炼制.类别"
        )
        # 数据里的顺序不作要求：只校验「恰好是这三类」且不重复（长度相等 + 集合相等）。
        if (
            len(declared) != len(MATERIAL_CATEGORIES)
            or set(declared) != MATERIAL_CATEGORY_SET
        ):
            raise JsonDataError("炼制贡献类别必须是灵植,灵矿,兽宝")
        self._initialized = True
        return self.status()

    def status(self) -> SectAssetStatus:
        return SectAssetStatus(self._initialized, self._products)

    @property
    def craft_contribution_divisor(self) -> int:
        self._require_initialized()
        return self._contribution_divisor

    async def wanzhen(self, game_user_id: str) -> SectAssetVault:
        member = await self._member(game_user_id)
        return await self._vault(member.sect_id, "万珍殿")

    async def _boost_contribution(
        self, game_user_id: str, base: int
    ) -> ContributionBoostPlan:
        treasure, guard = await self._innate_treasure.plan_active(game_user_id)
        if base <= 0:
            return ContributionBoostPlan(base, None, guard)
        treasure_effect = (treasure, treasure.effect) if treasure is not None and treasure.effect.node == "宗门贡献入账" else None
        if treasure_effect is None:
            return ContributionBoostPlan(base, None, guard)
        treasure, effect = treasure_effect
        if effect.ability != "提高贡献":
            return ContributionBoostPlan(base, None, guard)
        added = max(
            int(effect.values["最低数量"]),
            ceil(base * float(effect.values["比例"])),
        )
        return ContributionBoostPlan(
            base + added,
            ContributionTreasure(
                treasure.treasure_id,
                treasure.name,
                treasure.authority,
                contribution_before=base,
                contribution_after=base + added,
            ),
            guard,
        )

    async def replay_transfer(
        self, user: str, request: str, spec: Mapping[str, object],
    ) -> SectAssetTransfer | None:
        self._require_initialized()
        request = nonempty_text(request, "请求编号", error=SectAssetError)
        committed = await self._database.committed_transaction(user, request)
        if committed is None:
            return None
        if committed.receipt.business_type != "万珍殿流转" or committed.payload.get("请求") != spec:
            raise WanzhenRequestConflict()
        return _transfer_result(committed.payload, True)

    async def donate_product(self, donate: DonateProductRequest) -> SectAssetTransfer:
        game_user_id, request_id = donate.game_user_id, donate.request_id
        category, content_id = donate.category, donate.content_id
        grade_or_key, quantity = donate.grade_or_key, donate.quantity
        request_spec = donate.request_spec
        quantity = _require_positive_int(quantity, "流转数量")
        spec = request_spec if request_spec is not None else {
            "操作": "捐入", "类别": category, "编号": content_id,
            "品级或条目": grade_or_key, "数量": quantity,
        }
        return await self._transfer(TransferRequest(
            user=game_user_id,
            request=request_id,
            spec=spec,
            action="捐入",
            category=category,
            content_id=content_id,
            grade_or_key=grade_or_key,
            quantity=quantity,
            target="",
        ))

    async def grant_product(self, grant: GrantProductRequest) -> SectAssetTransfer:
        game_user_id, request_id = grant.game_user_id, grant.request_id
        target_user_id, entry_key = grant.target_user_id, grant.entry_key
        quantity, action = grant.quantity, grant.action
        request_spec = grant.request_spec
        if action not in ("发放", "领取") or (action == "领取" and target_user_id != game_user_id):
            raise SectAssetError("万珍殿流转操作与接收者不符")
        quantity = _require_positive_int(quantity, "流转数量")
        spec = request_spec if request_spec is not None else {
            "操作": action, "目标": target_user_id, "条目": entry_key, "数量": quantity,
        }
        return await self._transfer(TransferRequest(
            user=game_user_id,
            request=request_id,
            spec=spec,
            action=action,
            category="",
            content_id="",
            grade_or_key=entry_key,
            quantity=quantity,
            target=target_user_id,
        ))

    async def _transfer(self, transfer: TransferRequest) -> SectAssetTransfer:
        user, request, spec = transfer.user, transfer.request, transfer.spec
        action, category = transfer.action, transfer.category
        content_id, grade_or_key = transfer.content_id, transfer.grade_or_key
        quantity, target = transfer.quantity, transfer.target
        replay = await self.replay_transfer(user, request, spec)
        if replay is not None:
            return replay
        try:
            quantity = _require_positive_int(quantity, "流转数量")
            actor, guards = await self._transfer_guards(user, target, action)
            target_name = ""
            if action == "捐入":
                category = _required_category(category, self._products)
                take = await self._product_take(
                    user, category, content_id, grade_or_key, quantity,
                )
                personal = take.mutation
                mutation, entry = await self._change_entry(ChangeEntryRequest(
                    entity_type=WANZHEN_TYPE,
                    sect_id=actor.sect_id,
                    name="万珍殿",
                    category=category,
                    content_id=take.content_id,
                    grade_id=take.grade_id,
                    quantity_delta=quantity,
                    materials=take.materials,
                    instance_key=take.instance_key,
                    treasure_id=take.treasure_id,
                    modifiers=take.modifiers,
                ))
            else:
                record = await self._database.get_shared_entity(WANZHEN_TYPE, actor.sect_id)
                if record is None:
                    raise NoSupply()
                value = dict(_vault_value(record.value, actor.sect_id))
                entries = dict(value["条目"])
                raw = entries.get(grade_or_key)
                if not isinstance(raw, Mapping):
                    raise NoEntry()
                entry = self._entry(grade_or_key, raw)
                if entry.quantity < quantity:
                    raise QuantityShort()
                personal = await self._product_give(target, entry, quantity)
                after = entry.quantity - quantity
                if after:
                    entries[grade_or_key] = {**raw, "数量": after}
                else:
                    entries.pop(grade_or_key)
                value["条目"] = entries
                mutation = SharedEntityMutation(WANZHEN_TYPE, actor.sect_id, value, record.version)
                target_name = (await self._character.profile(target)).name
            result = SectAssetTransfer(
                "万珍殿", action, replace(entry, quantity=quantity), False,
                target_user_id=target, target_name=target_name,
            )
            payload = {"请求": dict(spec), "宗门编号": actor.sect_id, "结果": asdict(result)}
            payload["结果"].pop("replayed")
            state_guards = tuple(row for row in guards if isinstance(row, StateMutation))
            others = tuple(row for row in guards if not isinstance(row, StateMutation))
            operations = self._player_state.merge_guard(state_guards, (personal, mutation))
            receipt = await self._database.commit(TransactionCommand(
                user, request, "万珍殿流转", (*operations, *others), payload,
            ))
            if receipt.replayed:
                replay = await self.replay_transfer(user, request, spec)
                if replay is None:
                    raise SectAssetError("万珍殿回放缺少成功回执")
                return replay
            return result
        except (SectAssetError, StateConflictError, SharedConstraintError,
                IdempotencyConflictError, AssetStateError, CharacterCultivationError,
                CharacterStateError, PlayerStateError) as exc:
            replay = await self.replay_transfer(user, request, spec)
            if replay is not None:
                return replay
            if isinstance(exc, SectAssetError):
                raise
            if isinstance(exc, IdempotencyConflictError):
                raise WanzhenRequestConflict() from exc
            if isinstance(exc, (SharedConstraintError, StateConflictError)):
                raise WanzhenStateChanged() from exc
            if isinstance(exc, (InventoryInsufficientError, LawReserveMissingError)):
                raise HoldingShort() from exc
            if isinstance(exc, PlayerStateError):
                raise StateLimited() from exc
            raise SectAssetError(str(exc)) from exc

    async def _transfer_guards(
        self, user: str, target: str, action: str,
    ) -> tuple[SectMember, tuple[DatabaseMutation, ...]]:
        admission = await self._player_state.plan_guard(user, self._guard_rule)
        location = await self._location.current(user)
        actor = await self._member(user)
        sect = await self._database.get_shared_entity("宗门", actor.sect_id)
        snapshot = await self._sect.sect(actor.sect_id)
        if sect is None or snapshot is None or sect.version != snapshot.version:
            raise WanzhenStateChanged()
        if location.space_type != "芥子空间" or location.space_id != snapshot.space_id:
            raise ParkOnly()
        if action != "捐入" and not self._sect.is_officer(actor.role):
            raise PermissionDenied()
        members = {actor.game_user_id: actor}
        guards = [replace(row, check_only=True) for row in admission]
        if target:
            receiver = await self._member(target)
            if receiver.sect_id != actor.sect_id:
                raise MembersOnly()
            members[target] = receiver
            if target != user:
                character = await self._database.get(StateAddress(target, "character", "main"))
                if character is None:
                    raise ReceiverNotCreated()
                guards.append(StateMutation(target, "character", "main", character.value,
                                            character.version, check_only=True))
        guards.append(SharedEntityMutation("宗门", actor.sect_id, sect.value, sect.version, check_only=True))
        guards.extend(SharedMemberMutation("宗门", row.game_user_id, row.sect_id,
                                          row.role, row.join_order, row.version, check_only=True)
                      for row in members.values())
        guards.append(LocationMutation(user, location.xy, location.version,
                                       location.space_type, location.space_id, check_only=True))
        return actor, tuple(guards)

    def material_value(self, materials: Sequence[object]) -> int:
        """按实付材料折算价值；单件先取整，再求和。"""

        total = 0
        for entry in materials:
            content_id = getattr(entry, "content_id", None) or getattr(
                entry, "item_id", None
            )
            if not content_id:
                raise SectAssetError("炼制材料缺少物品编号")
            record = self._data.entity_record("基础物品", str(content_id))
            total += _material_value(
                record.value,
                self._asset.grade(str(getattr(entry, "grade_id", ""))).price_multiplier,
                int(getattr(entry, "quantity", 0)),
                self._contribution_price_field,
            )
        return total

    async def plan_leader_gain(
        self,
        sect_id: str,
        spirit_stones: int,
        materials: Sequence[AssetEntry],
    ) -> tuple[tuple[object, ...], int]:
        """把灵脉/灵田产出直接给宗主个人。"""

        self._require_initialized()
        sect = await self._sect.sect(str(sect_id or "").strip())
        if sect is None:
            raise SectAssetError("宗门不存在")
        leader = sect.leader_user_id
        operations: list[object] = []
        if materials:
            plan = await self._asset.plan_inventory_changes(
                leader,
                tuple(
                    InventoryAdjustment(
                        entry.content_id, entry.grade_id, entry.quantity
                    )
                    for entry in materials
                ),
            )
            operations.extend(plan.operations)
        if spirit_stones:
            try:
                stones = await self._character.plan_spirit_stone_change(
                    leader, delta=spirit_stones
                )
            except (CharacterCultivationError, CharacterStateError) as exc:
                raise SectAssetError(str(exc)) from exc
            operations.extend(stones.operations)
            after = stones.after
        else:
            after = await self._asset.spirit_stone_balance(leader)
        return tuple(operations), after

    async def plan_craft(self, craft: CraftAssetRequest) -> SectCraftAssetPlan:
        """规划一次捐炼：扣个人灵石、加万珍殿成品、记个人贡献。"""

        game_user_id, sect_id = craft.game_user_id, craft.sect_id
        spirit_stones, materials = craft.spirit_stones, craft.materials
        product = craft.product
        self._require_initialized()
        cost = nonnegative_int(spirit_stones, "炼制灵石消耗", error=SectAssetError)
        normalized_sect_id = str(sect_id or "").strip()
        if not normalized_sect_id:
            raise SectAssetError("宗门编号不能为空")
        base_contribution = (
            self.material_value(materials) + cost
        ) // self._contribution_divisor
        boost = await self._boost_contribution(game_user_id, base_contribution)
        contribution, activation, treasure_guard = (
            boost.contribution, boost.treasure, boost.guard,
        )
        try:
            if cost:
                stones = await self._character.plan_spirit_stone_change(
                    game_user_id, delta=-cost, contribution_delta=contribution
                )
                operations = stones.operations
                before, after = stones.before, stones.after
            else:
                if product.category != "丹药" or product.grade_id or self._data.entity("丹药", product.content_id).get("无品级") is not True:
                    raise SectAssetError("只有无品级特殊丹可免灵石炼制")
                before = after = await self._asset.spirit_stone_balance(game_user_id)
                if contribution:
                    plan = await self._character.plan_contribution_change(game_user_id, delta=contribution)
                    operations = (plan.operation,)
                else:
                    operations = ()
        except CharacterSpiritStoneInsufficientError as exc:
            raise SectAssetError(
                str(exc), reason="灵石不足", available=exc.available, required=exc.required,
            ) from exc
        except CharacterStateError as exc:
            raise SectAssetError(str(exc)) from exc
        if product.category not in self._products:
            raise SectAssetError("宗门炼制产出了万珍殿不支持的类别")
        mutation, product_entry = await self._change_entry(ChangeEntryRequest(
            entity_type=WANZHEN_TYPE,
            sect_id=normalized_sect_id,
            name="万珍殿",
            category=product.category,
            content_id=product.content_id,
            grade_id=product.grade_id,
            quantity_delta=_require_positive_int(product.quantity, "宗门产出数量"),
            materials=product.materials,
            instance_key=product.instance_key,
        ))
        return SectCraftAssetPlan(
            (*operations, mutation, treasure_guard),
            product_entry,
            contribution,
            activation,
            before,
            after,
        )

    async def plan_formation_consumption(
        self, sect_id: str, entry_key: str
    ) -> SectFormationConsumptionPlan:
        """规划消耗万珍殿中的一座阵法，供正式宗门玩法并入自身事务。"""

        self._require_initialized()
        normalized_sect_id = nonempty_text(sect_id, "宗门编号")
        normalized_key = nonempty_text(entry_key, "万珍殿阵法条目")
        record = await self._database.get_shared_entity(
            WANZHEN_TYPE, normalized_sect_id
        )
        if record is None:
            raise SectAssetError("万珍殿中没有可用阵法")
        value = dict(require_mapping(record.value, "万珍殿"))
        entries = dict(require_mapping(value.get("条目", {}), "万珍殿.条目"))
        raw = entries.get(normalized_key)
        if raw is None:
            raise SectAssetError("万珍殿中没有这座阵法")
        entry = self._entry(normalized_key, raw)
        if entry.category != "阵法":
            raise SectAssetError("指定的万珍殿条目不是阵法")
        if entry.quantity < 1:
            raise SectAssetError("万珍殿中的阵法数量不足")
        if entry.quantity == 1:
            entries.pop(normalized_key)
        else:
            updated = dict(require_mapping(raw, "万珍殿.阵法条目"))
            updated["数量"] = entry.quantity - 1
            entries[normalized_key] = updated
        value["条目"] = entries
        return SectFormationConsumptionPlan(
            entry,
            SharedEntityMutation(
                WANZHEN_TYPE,
                normalized_sect_id,
                value,
                record.version,
            ),
        )

    async def has_assets(self, sect_id: str) -> bool:
        record = await self._database.get_shared_entity(WANZHEN_TYPE, sect_id)
        return bool(
            record is not None
            and require_mapping(record.value, WANZHEN_TYPE).get("条目")
        )

    async def _product_take(
        self,
        game_user_id: str,
        category: str,
        content_id: str,
        grade_or_key: str,
        quantity: int,
    ) -> ProductTakePlan:
        if category == "丹药":
            record = self._data.entity_record("丹药", content_id)
            if record.number_category != "丹药":
                raise MedicineInvalid()
            special = record.value.get("无品级") is True
            if special and grade_or_key:
                raise ExtraGrade()
            grade_id = "" if special else self._asset.grade(grade_or_key).grade_id
            plan = await self._asset.plan_inventory_changes(
                game_user_id,
                (InventoryAdjustment(content_id, grade_id, -quantity),),
            )
            return ProductTakePlan(
                plan.operations[0], content_id, grade_id, (), "", "", (),
            )
        if category == "器律":
            stack = await self._asset.law_reserve_stack(game_user_id, content_id)
            if stack.quantity < quantity:
                raise HoldingShort()
            after = stack.quantity - quantity
            return ProductTakePlan(
                StateMutation(
                    game_user_id,
                    "law_reserve",
                    stack.law_id,
                    {"编号": stack.law_id, "数量": after} if after else None,
                    stack.version,
                ),
                stack.law_id,
                "",
                (),
                "",
                "",
                (),
            )
        if category == "阵法":
            if quantity != 1:
                raise FormationLimitOne()
            stack = await self._asset.formation_reserve_stack(
                game_user_id, grade_or_key
            )
            if content_id and stack.formation_id != content_id:
                raise FormationMismatch()
            plan = await self._asset.plan_formation_reserve_consumption(
                game_user_id, stack.state_key
            )
            materials = tuple((key, int(value)) for key, value in stack.materials)
            return ProductTakePlan(
                plan.operation,
                stack.formation_id,
                stack.grade_id,
                materials,
                (
                    (stack.treasure_id or stack.state_key)
                    if (stack.grade_id == "05" or stack.treasure_id)
                    else ""
                ),
                stack.treasure_id,
                tuple(stack.modifiers),
            )
        raise CategoryInvalid()

    async def _product_give(
        self, game_user_id: str, entry: SectAssetEntry, quantity: int
    ) -> StateMutation:
        if entry.category == "丹药":
            plan = await self._asset.plan_inventory_changes(
                game_user_id,
                (InventoryAdjustment(entry.content_id, entry.grade_id, quantity),),
            )
            return plan.operations[0]
        if entry.category == "器律":
            plan = await self._asset.plan_law_reserve_acquisition(
                game_user_id, entry.content_id, quantity
            )
            return plan.operation
        if entry.category == "阵法":
            if quantity != 1:
                raise FormationLimitOne()
            plan = await self._asset.plan_formation_reserve_acquisition(
                game_user_id,
                entry.content_id,
                entry.grade_id,
                materials=(
                    {key: str(value) for key, value in entry.materials}
                    if entry.grade_id == "05"
                    else None
                ),
                treasure_id=entry.treasure_id,
                modifiers=dict(entry.modifiers) or None,
            )
            return plan.operation
        raise SectAssetError("万珍殿条目类别无效")

    async def _change_entry(
        self, request: ChangeEntryRequest,
    ) -> tuple[SharedEntityMutation, SectAssetEntry]:
        entity_type, sect_id, name = request.entity_type, request.sect_id, request.name
        category, content_id, grade_id = (
            request.category, request.content_id, request.grade_id,
        )
        quantity_delta, materials = request.quantity_delta, request.materials
        instance_key, treasure_id, modifiers = (
            request.instance_key, request.treasure_id, request.modifiers,
        )
        record = await self._database.get_shared_entity(entity_type, sect_id)
        value = (
            dict(_vault_value(record.value, sect_id))
            if record is not None
            else {
                "名称": f"{name }-{sect_id }",
                "宗门编号": sect_id,
                "条目": {},
            }
        )
        entries = dict(require_mapping(value["条目"], f"{name }.条目"))
        grade = self._asset.grade(grade_id) if grade_id else None
        # 阵法里「圣品」与「带先天灵宝的固定品」都是独立实例：一份实例一个条目，
        # 不能按品级并成一条——否则两座不同灵宝的阵法会互相盖住，发放回去也就丢了加成。
        instanced = category == "阵法" and (
            grade_id == "05" or bool(str(instance_key or "").strip())
        )
        if (
            category == "阵法"
            and grade_id == "05"
            and not str(instance_key or "").strip()
        ):
            raise SectAssetError("圣品阵法产出必须具有独立实例编号")
        key = (
            # 圣品走独立实例：身份进扩展位（实际投入），**不用请求编号**——
            # 请求编号不在资产库里，光看它解析不出这一件东西。
            format_item_ref(
                ItemRef(
                    item=content_id,
                    grade=grade_id,
                    treasure=treasure_id,
                    extra=tuple(
                        (str(name), str(amount))
                        for name, amount in sorted(materials)
                    ),
                )
            )
            if instanced
            else format_item_ref(ItemRef(item=content_id, grade=grade_id))
        )
        before_raw = entries.get(key)
        before = 0
        if before_raw is not None:
            existing = self._entry(key, before_raw)
            if (existing.category, existing.content_id, existing.grade_id,
                tuple(sorted(existing.materials)), existing.treasure_id, tuple(sorted(existing.modifiers))) != (
                category, content_id, grade_id, tuple(sorted(materials)), treasure_id, tuple(sorted(modifiers))):
                raise SectAssetError("公共条目身份或灵宝效果不一致")
            before = existing.quantity
        after = before + quantity_delta
        entry_value = {
            "类别": category,
            "编号": content_id,
            "名称": _entity_name(self._data, category, content_id),
            "品级": grade_id,
            "数量": after,
            "实际投入": dict(materials),
            "灵宝编号": treasure_id,
            "灵宝效果": dict(modifiers),
        }
        entries[key] = entry_value
        value["条目"] = entries
        entry = SectAssetEntry(
            key,
            category,
            content_id,
            str(entry_value["名称"]),
            grade_id,
            grade.name if grade is not None else "",
            after,
            materials,
            treasure_id,
            modifiers,
        )
        return (
            SharedEntityMutation(
                entity_type, sect_id, value, record.version if record is not None else 0
            ),
            entry,
        )

    async def _vault(self, sect_id: str, name: str) -> SectAssetVault:
        record = await self._database.get_shared_entity(WANZHEN_TYPE, sect_id)
        if record is None:
            return SectAssetVault(sect_id, name, 0, ())
        value = _vault_value(record.value, sect_id)
        entries = require_mapping(value["条目"], f"{name }.条目")
        return SectAssetVault(
            sect_id,
            name,
            0,
            tuple(
                sorted(
                    (self._entry(key, raw) for key, raw in entries.items()),
                    key=lambda item: (
                        item.category,
                        item.grade_id,
                        item.content_id,
                        item.entry_key,
                    ),
                )
            ),
        )

    def _entry(self, key: str, raw: object) -> SectAssetEntry:
        value = require_mapping(raw, f"宗门资产.{key}", error=SectAssetError)
        if set(value) != {"类别", "编号", "名称", "品级", "数量", "实际投入", "灵宝编号", "灵宝效果"}:
            raise SectAssetError("万珍殿条目字段不完整")
        category = _required_category(value["类别"], self._products)
        content_id = nonempty_text(value["编号"], "条目编号", error=SectAssetError)
        name = nonempty_text(value["名称"], "条目名称", error=SectAssetError)
        grade_id = value["品级"]
        if not isinstance(grade_id, str):
            raise SectAssetError("条目品级必须为文本")
        special = category == "丹药" and self._data.entity("丹药", content_id).get("无品级") is True
        if category == "器律" or special:
            if grade_id:
                raise SectAssetError("器律及特殊丹药没有品级")
            grade_name = ""
        else:
            grade_name = self._asset.grade(grade_id).name
        materials = tuple(sorted((key, _require_positive_int(amount, "实际投入"))
            for key, amount in require_mapping(value["实际投入"], "实际投入", error=SectAssetError).items()))
        treasure_id = value["灵宝编号"]
        modifiers = tuple(sorted(require_mapping(value["灵宝效果"], "灵宝效果", error=SectAssetError).items()))
        if not isinstance(treasure_id, str) or bool(treasure_id) != bool(modifiers):
            raise SectAssetError("条目灵宝编号与效果不完整")
        if category != "阵法" and (materials or treasure_id or modifiers):
            raise SectAssetError("只有阵法可以携带投入与灵宝")
        if category == "阵法" and grade_id != "05" and materials:
            raise SectAssetError("固定品阵法不能保存额外投入")
        expected = format_item_ref(ItemRef(content_id, grade_id, treasure_id,
                                         tuple((k, str(v)) for k, v in materials)))
        if expected != key:
            raise SectAssetError("万珍殿条目键与内容身份不一致")
        return SectAssetEntry(key, category, content_id, name, grade_id, grade_name,
                              _require_positive_int(value["数量"], "条目数量"),
                              materials, treasure_id, modifiers)

    async def _member(self, game_user_id: str) -> SectMember:
        self._require_initialized()
        member = await self._sect.membership(game_user_id)
        if member is None:
            raise NotMember()
        return member

    def _require_initialized(self) -> None:
        if not self._initialized:
            raise RuntimeError("宗门公共资产核心尚未初始化")


def _require_texts(value: object, label: str) -> tuple[str, ...]:
    if (
        not isinstance(value, Sequence)
        or isinstance(value, (str, bytes))
        or not all(isinstance(item, str) and item for item in value)
    ):
        raise JsonDataError(f"{label }必须是非空字符串数组")
    return tuple(value)


def _require_positive_int(value: object, label: str) -> int:
    return positive_int(value, label, error=SectAssetError)


def _required_category(value: str, allowed: tuple[str, ...]) -> str:
    normalized = str(value or "").strip()
    if normalized not in allowed:
        raise SectAssetError(f"不支持的类别:{normalized or '<空>'}")
    return normalized


def _material_value(
    value: Mapping[str, object],
    price_multiplier: Decimal,
    quantity: int,
    reference_field: str,
) -> int:
    reference = value.get(reference_field)
    if isinstance(reference, bool) or not isinstance(reference, (int, float, str)):
        raise SectAssetError(f"物品缺少有效{reference_field }")
    amount = Decimal(str(reference)) * price_multiplier
    return int(amount.to_integral_value(rounding=ROUND_FLOOR)) * quantity


def _entity_name(data: JsonDataService, category: str, content_id: str) -> str:
    # 灵植、灵矿和兽宝查基础物品表；丹药查独立丹药表。
    section = "基础物品" if category in MATERIAL_CATEGORY_SET else category
    value = data.entity(section, content_id)
    name = str(value.get("名称") or "").strip()
    if not name:
        raise SectAssetError(f"{category }缺少名称:{content_id }")
    return name


def _vault_value(raw, sect_id):
    value = require_mapping(raw, "万珍殿", error=SectAssetError)
    if set(value) != {"名称", "宗门编号", "条目"} or value["宗门编号"] != sect_id:
        raise SectAssetError("万珍殿字段或归属不完整")
    require_mapping(value["条目"], "万珍殿条目", error=SectAssetError)
    return value


def _transfer_result(payload, replayed):
    if set(payload) != {"请求", "宗门编号", "结果"}:
        raise SectAssetError("万珍殿回执字段不完整")
    try:
        value = dict(payload["结果"])
        fields = {"vault", "action", "entry", "target_user_id", "target_name"}
        legacy = {"spirit_stones": 0, "contribution": 0, "treasure_activation": None}
        if set(value) == fields | legacy.keys():
            if any(value.pop(key) != expected for key, expected in legacy.items()):
                raise ValueError("流转不可附加贡献或灵石")
        elif set(value) != fields:
            raise ValueError("结果字段")
        entry = dict(value.pop("entry"))
        if set(entry) != {"entry_key", "category", "content_id", "name", "grade_id", "grade_name", "quantity", "materials", "treasure_id", "modifiers"}:
            raise ValueError("条目字段")
        for text in (entry["entry_key"], entry["content_id"], entry["name"]):
            if not isinstance(text, str) or not text:
                raise ValueError("条目文本")
        for key in ("materials", "modifiers"):
            entry[key] = tuple(tuple(row) for row in entry[key])
        entry = SectAssetEntry(**entry)
        if value["vault"] != "万珍殿" or value["action"] not in ("捐入", "发放", "领取"):
            raise ValueError("流转类型")
        _require_positive_int(entry.quantity, "回执流转数量")
        for key in ("target_user_id", "target_name"):
            if not isinstance(value[key], str):
                raise ValueError("目标字段")
        return SectAssetTransfer(entry=entry, replayed=replayed, **value)
    except (TypeError, KeyError, ValueError) as exc:
        raise SectAssetError("万珍殿回执结果不完整或无效") from exc


__all__ = ["WANZHEN_TYPE", "SectAssetService"]
