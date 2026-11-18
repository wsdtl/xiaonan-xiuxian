"""由宗门 JSON 驱动的万珍殿成品账本与炼制贡献。

双份设定：本注释 + 文档/设计/基础玩法规则.md。
宗门公共资产、藏经阁、炼制设施、资源生产、贡献等级和宗门战由各自领域规则管理。
"""

from __future__ import annotations

from collections.abc import Sequence, Mapping
from game.core.database import (
    DatabaseMutation,
    TransactionReceipt,
    DatabaseService,
    IdempotencyConflictError,
    SharedConstraintError,
    SharedEntityMutation,
    StateConflictError,
    StateMutation,
    TransactionCommand,
)

from game.core.sect import SectMember, SectService

from decimal import ROUND_FLOOR, Decimal
from math import ceil

from game.core.asset import (
    AssetEntry,
    AssetService,
    AssetStateError,
    InventoryAdjustment,
    ItemRef,
    format_item_ref,
)
from game.core.character import (
    CharacterCultivationError,
    CharacterService,
    CharacterStateError,
)
from game.core.data import (
    JsonDataError,
    JsonDataService,
    require_mapping,
    positive_int,
    nonnegative_int,
    nonempty_text,
)
from game.core.innate_treasure import (
    InnateTreasureActivation,
    InnateTreasureService,
)

from .contracts import (
    SectAssetConflictError,
    SectAssetEntry,
    SectAssetError,
    SectAssetStatus,
    SectAssetTransfer,
    SectAssetVault,
    SectCraftAssetPlan,
    SectFormationConsumptionPlan,
    SectProductGain,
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
    ) -> None:
        self._data = data
        self._database = database
        self._sect = sect
        self._asset = asset
        self._character = character
        self._innate_treasure = innate_treasure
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
        if _require_texts(
            craft.get("类别"), "宗门.贡献.来源.炼制.类别"
        ) != _require_texts(("灵植", "灵矿", "兽宝"), "炼制.材料类别"):
            raise JsonDataError("炼制贡献类别必须是灵植、灵矿、兽宝")
        self._initialized = True
        return self.status()

    def status(self) -> SectAssetStatus:
        return SectAssetStatus(self._initialized, self._products)

    async def wanzhen(self, game_user_id: str) -> SectAssetVault:
        member = await self._member(game_user_id)
        return await self._vault(member.sect_id, "万珍殿")

    async def _boost_contribution(
        self, game_user_id: str, base: int
    ) -> tuple[int, InnateTreasureActivation | None]:
        if base <= 0:
            return base, None
        treasure_effect = await self._innate_treasure.effect(
            game_user_id, "宗门贡献入账"
        )
        if treasure_effect is None:
            return base, None
        treasure, effect = treasure_effect
        if effect.ability != "提高贡献":
            return base, None
        added = max(
            int(effect.values["最低数量"]),
            ceil(base * float(effect.values["比例"])),
        )
        return base + added, InnateTreasureActivation(
            treasure.treasure_id,
            treasure.name,
            treasure.authority,
            f"宗门贡献 {base } → {base +added }",
        )

    async def donate_product(
        self,
        game_user_id: str,
        request_id: str,
        category: str,
        content_id: str,
        grade_or_key: str = "",
        quantity: int = 1,
    ) -> SectAssetTransfer:
        member = await self._member(game_user_id)
        normalized_category = _required_category(category, self._products)
        normalized_quantity = _require_positive_int(quantity, "捐献数量")
        try:
            (
                operation,
                actual_id,
                grade_id,
                materials,
                instance_key,
                treasure_id,
                modifiers,
            ) = await self._product_take(
                game_user_id,
                normalized_category,
                content_id,
                grade_or_key,
                normalized_quantity,
            )
        except (AssetStateError, CharacterCultivationError, CharacterStateError) as exc:
            raise SectAssetError(str(exc)) from exc
        mutation, entry = await self._change_entry(
            WANZHEN_TYPE,
            member.sect_id,
            "万珍殿",
            category=normalized_category,
            content_id=actual_id,
            grade_id=grade_id,
            quantity_delta=normalized_quantity,
            materials=materials,
            instance_key=instance_key,
            treasure_id=treasure_id,
            modifiers=modifiers,
        )
        receipt = await self._commit(
            game_user_id,
            request_id,
            "捐入万珍殿",
            (operation, mutation),
            {
                "宗门编号": member.sect_id,
                "条目": entry.entry_key,
                "数量": normalized_quantity,
            },
        )
        return SectAssetTransfer("万珍殿", "捐入", entry, 0, receipt.replayed)

    async def grant_product(
        self,
        game_user_id: str,
        request_id: str,
        target_user_id: str,
        entry_key: str,
        quantity: int = 1,
    ) -> SectAssetTransfer:
        actor = await self._member(game_user_id)
        if not self._sect.is_officer(actor.role):
            raise SectAssetError("只有宗主或长老可以发放万珍殿物资")
        target = await self._member(target_user_id)
        if target.sect_id != actor.sect_id:
            raise SectAssetError("只能向本宗成员发放物资")
        normalized_quantity = _require_positive_int(quantity, "发放数量")
        record = await self._database.get_shared_entity(WANZHEN_TYPE, actor.sect_id)
        if record is None:
            raise SectAssetError("万珍殿中没有可发放物资")
        value = dict(require_mapping(record.value, "万珍殿"))
        entries = dict(require_mapping(value.get("条目", {}), "万珍殿.条目"))
        raw = entries.get(entry_key)
        if not isinstance(raw, Mapping):
            raise SectAssetError("万珍殿中没有该条目")
        entry = self._entry(entry_key, raw)
        if entry.quantity < normalized_quantity:
            raise SectAssetError("万珍殿中的数量不足")
        if (entry.grade_id == "05" or entry.treasure_id) and normalized_quantity != 1:
            raise SectAssetError("阵法实例必须按独立实例发放")
        try:
            personal = await self._product_give(
                target_user_id, entry, normalized_quantity
            )
        except (AssetStateError, CharacterCultivationError, CharacterStateError) as exc:
            raise SectAssetError(str(exc)) from exc
        after = entry.quantity - normalized_quantity
        if after:
            updated = dict(raw)
            updated["数量"] = after
            entries[entry_key] = updated
        else:
            entries.pop(entry_key)
        value["条目"] = entries
        mutation = SharedEntityMutation(
            WANZHEN_TYPE, actor.sect_id, value, record.version
        )
        receipt = await self._commit(
            game_user_id,
            request_id,
            "发放万珍殿",
            (mutation, personal),
            {
                "宗门编号": actor.sect_id,
                "目标": target_user_id,
                "条目": entry_key,
                "数量": normalized_quantity,
            },
        )
        return SectAssetTransfer("万珍殿", "发放", entry, 0, receipt.replayed)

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

    async def plan_craft(
        self,
        game_user_id: str,
        sect_id: str,
        spirit_stones: int,
        materials: Sequence[object],
        product: SectProductGain,
    ) -> SectCraftAssetPlan:
        """规划一次捐炼：扣个人灵石、加万珍殿成品、记个人贡献。"""

        self._require_initialized()
        cost = nonnegative_int(spirit_stones, "炼制灵石消耗", error=SectAssetError)
        normalized_sect_id = str(sect_id or "").strip()
        if not normalized_sect_id:
            raise SectAssetError("宗门编号不能为空")
        base_contribution = (
            self.material_value(materials) + cost
        ) // self._contribution_divisor
        contribution, activation = await self._boost_contribution(
            game_user_id, base_contribution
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
        except (CharacterCultivationError, CharacterStateError) as exc:
            raise SectAssetError(str(exc)) from exc
        if product.category not in self._products:
            raise SectAssetError("宗门炼制产出了万珍殿不支持的类别")
        mutation, product_entry = await self._change_entry(
            WANZHEN_TYPE,
            normalized_sect_id,
            "万珍殿",
            category=product.category,
            content_id=product.content_id,
            grade_id=product.grade_id,
            quantity_delta=_require_positive_int(product.quantity, "宗门产出数量"),
            materials=product.materials,
            instance_key=product.instance_key,
        )
        return SectCraftAssetPlan(
            (*operations, mutation),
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
    ) -> tuple[
        StateMutation,
        str,
        str,
        tuple[tuple[str, int], ...],
        str,
        str,
        tuple[tuple[str, str], ...],
    ]:
        if category == "丹药":
            record = self._data.entity_record("丹药", content_id)
            if record.number_category != "丹药":
                raise SectAssetError("该物品不是丹药")
            grade = self._asset.grade(grade_or_key)
            plan = await self._asset.plan_inventory_changes(
                game_user_id,
                (InventoryAdjustment(content_id, grade.grade_id, -quantity),),
            )
            return plan.operations[0], content_id, grade.grade_id, (), "", "", ()
        if category == "器律":
            stack = await self._asset.law_reserve_stack(game_user_id, content_id)
            if stack.quantity < quantity:
                raise SectAssetError("器藏中的器律数量不足")
            after = stack.quantity - quantity
            return (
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
                raise SectAssetError("阵法每次只能捐入一座")
            stack = await self._asset.formation_reserve_stack(
                game_user_id, grade_or_key
            )
            if content_id and stack.formation_id != content_id:
                raise SectAssetError("阵藏条目与指定阵法不一致")
            plan = await self._asset.plan_formation_reserve_consumption(
                game_user_id, stack.state_key
            )
            materials = tuple((key, int(value)) for key, value in stack.materials)
            return (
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
        raise SectAssetError("万珍殿不支持该成品类别")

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
                raise SectAssetError("阵法每次只能发放一座")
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
        self,
        entity_type: str,
        sect_id: str,
        name: str,
        *,
        category: str,
        content_id: str,
        grade_id: str,
        quantity_delta: int,
        materials: tuple[tuple[str, int], ...] = (),
        instance_key: str = "",
        treasure_id: str = "",
        modifiers: tuple[tuple[str, str], ...] = (),
    ) -> tuple[SharedEntityMutation, SectAssetEntry]:
        record = await self._database.get_shared_entity(entity_type, sect_id)
        value = (
            dict(record.value)
            if record is not None
            else {
                "名称": f"{name }-{sect_id }",
                "宗门编号": sect_id,
                "条目": {},
            }
        )
        entries = dict(require_mapping(value.get("条目", {}), f"{name }.条目"))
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
        before = (
            int(before_raw.get("数量") or 0) if isinstance(before_raw, Mapping) else 0
        )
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
        value = require_mapping(record.value, name)
        entries = require_mapping(value.get("条目", {}), f"{name }.条目")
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
        value = require_mapping(raw, f"宗门资产.{key }")
        grade_id = str(value.get("品级") or "")
        grade_name = self._asset.grade(grade_id).name if grade_id else ""
        materials = tuple(
            (name, int(amount))
            for name, amount in require_mapping(
                value.get("实际投入", {}), "实际投入"
            ).items()
        )
        return SectAssetEntry(
            key,
            str(value.get("类别") or ""),
            str(value.get("编号") or ""),
            str(value.get("名称") or ""),
            grade_id,
            grade_name,
            int(value.get("数量") or 0),
            materials,
            str(value.get("灵宝编号") or ""),
            tuple(
                (str(field), str(raw))
                for field, raw in require_mapping(
                    value.get("灵宝效果", {}), "灵宝效果"
                ).items()
            ),
        )

    async def _member(self, game_user_id: str) -> SectMember:
        self._require_initialized()
        member = await self._sect.membership(game_user_id)
        if member is None:
            raise SectAssetError("尚未加入宗门")
        return member

    async def _commit(
        self,
        game_user_id: str,
        request_id: str,
        business_type: str,
        operations: Sequence[DatabaseMutation],
        payload: Mapping[str, object],
    ) -> TransactionReceipt:
        try:
            return await self._database.commit(
                TransactionCommand(
                    game_user_id, request_id, business_type, tuple(operations), payload
                )
            )
        except IdempotencyConflictError as exc:
            raise SectAssetConflictError("请求编号已经用于其他操作") from exc
        except (StateConflictError, SharedConstraintError) as exc:
            raise SectAssetConflictError("宗门或个人资产刚刚发生变化，请重试") from exc
        except (AssetStateError, CharacterCultivationError, CharacterStateError) as exc:
            raise SectAssetError(str(exc)) from exc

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
        raise SectAssetError(f"不支持的类别：{normalized or '<空>'}")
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
    section = "基础物品" if category in {"灵植", "灵矿", "兽宝"} else category
    value = data.entity(section, content_id)
    name = str(value.get("名称") or "").strip()
    if not name:
        raise SectAssetError(f"{category }缺少名称：{content_id }")
    return name


__all__ = ["WANZHEN_TYPE", "SectAssetService"]
