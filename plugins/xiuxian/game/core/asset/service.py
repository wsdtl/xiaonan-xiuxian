"""从数据库状态和正式 JSON 生成玩家资产只读视图。

双份设定：本注释 + 文档/设计/核心设定.md。
能力倍率与价格系数由品级表解释；品级是实例事实。
"""

from __future__ import annotations

import random
from collections.abc import Mapping, Sequence
from decimal import Decimal, InvalidOperation

from plugins.xiuxian.game.core.data import (
    JsonDataError,
    JsonDataService,
    boolean,
    number_prefixes,
    require_mapping,
    nonempty_text,
    positive_int,
    sequence,
)
from plugins.xiuxian.game.core.database import (
    DatabaseService,
    StateAddress,
    StateMutation,
    StateSnapshot,
)
from plugins.xiuxian.game.core.item_catalog import MATERIAL_CATEGORIES, MATERIAL_CATEGORY_SET

from ..service_base import InitializedService
from ...item_reference import ItemRef, format_item_ref, parse_item_ref
from .contracts import (
    CultivationOwnershipMissingError,
    LawReserveMissingError,
    AssetCategory,
    AssetEntry,
    AssetGrade,
    AssetSnapshot,
    AssetSortRules,
    AssetStateError,
    AssetStatus,
    AssetSubcategory,
    CultivationAcquisition,
    CultivationAcquisitionPlan,
    CultivationAcquisitionResult,
    CultivationOwnership,
    FormationReserveAcquisitionPlan,
    FormationReserveConsumptionPlan,
    FormationReserveStack,
    InventoryAdjustment,
    InventoryChange,
    InventoryChangeError,
    InventoryInsufficientError,
    InventoryMutationPlan,
    InventoryStack,
    LawReserveAcquisitionPlan,
    LawReserveChangePlan,
    LawReserveStack,
)

_STATE_TYPES = frozenset(
    {
        "inventory",
        "cultivation_library",
        "law_reserve",
        "formation_reserve",
    }
)

#: 器藏/阵藏的小类不再由展示数据列清单，改从 owner 派生：
#: 器藏取器阶表 `有器律` 的阶，阵藏取品级表全量（按阶序）。
_DERIVED_SUBCATEGORY_SOURCES = {
    "law_reserve": "器阶",
    "formation_reserve": "品级",
}


class AssetService(InitializedService):
    """解释玩家资产，并为跨领域事务生成普通物品变更计划。"""

    def __init__(self, data: JsonDataService, database: DatabaseService) -> None:
        super().__init__(
            "玩家资产核心微服务尚未初始化",
            "玩家资产核心微服务已经初始化",
        )
        self._data = data
        self._database = database
        self._categories: tuple[AssetCategory, ...] = ()
        self._category_by_state: dict[str, str] = {}
        self._subcategory_rules: dict[tuple[str, str], Mapping[str, object]] = {}
        self._prefixes: dict[str, tuple[str, str]] = {}
        self._grades: dict[str, AssetGrade] = {}
        self._grade_drop_weights: dict[str, float] = {}
        self._grade_names: dict[str, str] = {}
        self._page_limit = 0
        self._sort_rules = AssetSortRules(False, False, False, False)

    def initialize(self) -> AssetStatus:
        self._require_uninitialized()
        if not self._data.status().loaded:
            raise RuntimeError("JSON 数据微服务必须先于玩家资产服务启动")
        if not self._database.status().initialized:
            raise RuntimeError("核心数据库必须先于玩家资产服务启动")

        self._page_limit = self._data.page_limit()
        layout = _require_mapping(
            self._data.dataset("纳戒分类展示").get("分类"),
            "物品/展示/分类.json",
        )
        self._load_prefixes()
        self._load_grades()
        self._validate_cultivation_rules()
        self._load_categories(layout.get("大类"))
        self._sort_rules = _sort_rules(layout.get("排序"))
        self._initialized = True
        return self.status()

    def status(self) -> AssetStatus:
        return AssetStatus(
            initialized=self._initialized,
            category_count=len(self._categories),
            subcategory_count=sum(
                len(category.subcategories) for category in self._categories
            ),
            page_limit=self._page_limit,
        )

    async def snapshot(self, game_user_id: str, *, subcategory: str = "") -> AssetSnapshot:
        self._require_initialized()
        normalized_user_id = str(game_user_id or "").strip()
        if not normalized_user_id:
            raise ValueError("user_id 不能为空")
        if subcategory:
            category_names = {
                category.name for category in self._categories
                if any(item.name == subcategory for item in category.subcategories)
            }
            selected = []
            for kind, category in self._category_by_state.items():
                if category in category_names:
                    selected.extend(await self._database.list_for_user(
                        normalized_user_id, state_type=kind
                    ))
            if "cultivation_library" in self._category_by_state and (
                self._category_by_state["cultivation_library"] in category_names
            ):
                cultivation = await self._database.get(StateAddress(normalized_user_id, "cultivation", "main"))
                if cultivation is not None:
                    selected.append(cultivation)
            snapshots = tuple(selected)
            has_weapons = (await self._database.count_weapon_instances(normalized_user_id)) > 0
        else:
            snapshots = await self._database.list_for_user(normalized_user_id)
            has_weapons = any(row.address.state_type == "weapon_instance" for row in snapshots)
        equipped = _equipped_content(self._data, snapshots)
        entries = tuple(
            self._entry(snapshot, equipped)
            for snapshot in snapshots
            if snapshot.address.state_type in _STATE_TYPES
        )
        weapon_entries = self._weapon_entries(snapshots)
        categories = self._categories
        if has_weapons:
            categories = (
                *categories,
                AssetCategory("武器", "game.dagger", (AssetSubcategory("武器"),)),
            )
        return AssetSnapshot(
            game_user_id=normalized_user_id,
            categories=categories,
            entries=(*entries, *weapon_entries),
            page_limit=self._page_limit,
            sort_rules=self._sort_rules,
        )

    async def weapon_inventory_page(
        self, owner: str, page: int,
    ) -> tuple[int, int, tuple[AssetEntry, ...]]:
        self._require_initialized()
        offset = (page - 1) * self._page_limit
        # SQLite's integer OFFSET is signed 64-bit. Huge page requests are always empty.
        equipped, total, rows = await self._database.weapon_inventory_page(
            owner, offset=min(offset, 2**63 - 1), limit=self._page_limit,
            equipped_first=self._sort_rules.equipped_first,
            content_descending=self._sort_rules.content_id_descending,
        )
        entries = tuple(self._weapon_entry(row, equipped) for row in rows)
        return self._page_limit, total, entries

    def _weapon_entries(self, snapshots: Sequence[StateSnapshot]) -> tuple[AssetEntry, ...]:
        equipped = next((
            snapshot.value["装备"] for snapshot in snapshots
            if snapshot.address.state_type == "weapon_slot"
        ), "")
        return tuple(
            self._weapon_entry(snapshot, equipped)
            for snapshot in snapshots if snapshot.address.state_type == "weapon_instance"
        )

    def _weapon_entry(self, snapshot: StateSnapshot, equipped: str) -> AssetEntry:
        uid = snapshot.address.state_key
        value = snapshot.value
        content = str(value["编号"])
        return AssetEntry(
            category="武器", subcategory="武器", content_id=content, instance_key=uid,
            name=str(value.get("名称") or self._data.entity("武器", content)["名称"]),
            quantity=1, equipped_slots=("装备",) if uid == equipped else (),
            level=int(value["等级"]), stage=str(value["器阶"]),
        )

    def grade(self, grade_id: str) -> AssetGrade:
        self._require_initialized()
        normalized = str(grade_id or "").strip()
        grade = self._grades.get(normalized)
        if grade is None:
            resolved_id = self._grade_names.get(_normalize(normalized))
            grade = self._grades.get(resolved_id or "")
        if grade is None:
            raise InventoryChangeError(f"未知物品品级:{normalized or '<空>'}")
        return grade

    def ability_multiplier(self, grade_id: str) -> float:
        """品级「能力倍率」的 float 取值；结算侧缩放统一从这里拿倍率。

        品级能力倍率进入战斗侧即「威力倍率」，对效果数值逐字段缩放。此前各
        服务各自写 `float(self.grade(x).ability_multiplier)`，散落多处。收口
        到此，`Decimal` 转 `float` 只在这一处做。
        """

        return float(self.grade(grade_id).ability_multiplier)

    def grades(self) -> tuple[AssetGrade, ...]:
        """按品级次序提供公开候选，不泄露内部索引。"""
        self._require_initialized()
        return tuple(sorted(self._grades.values(), key=lambda value: value.order))

    def threshold_grade(self, value: object, label: str) -> AssetGrade:
        """按编号解析品级阈值；名称残留按数据错误回绝。

        品级阈值（材料最低品级、炼制上限等）在数据里只存两位编号，
        名称只在展示层查 `基础/定义/品级.json`。这里不再接受名称与简称，
        免得「存名称、查名称」两套口径悄悄并存。
        """

        self._require_initialized()
        text = str(value or "").strip()
        grade = self._grades.get(text)
        if grade is not None:
            return grade
        if self._grade_names.get(_normalize(text)) is not None:
            raise JsonDataError(f"{label}必须写品级编号,不能写名称:{text}")
        raise JsonDataError(f"{label}不是品级表内的编号:{text or '<空>'}")

    def minimum_grade(self, value: object, label: str) -> AssetGrade:
        """材料门槛：写了按编号解析，没写取品级表最低一档（等同不限品级）。"""

        self._require_initialized()
        text = str(value or "").strip()
        if not text:
            return self.grades()[0]
        return self.threshold_grade(text, label)

        # ── 灵石 ──────────────────────────────────────────────────────────────
        #: 纳戒里灵石的编号；品级在实例上，价值表来自基础定义的品级。

    SPIRIT_STONE_ID = "230001"

    def spirit_stone_units(self) -> dict[str, int]:
        """品级编号 -> 黄品当量（货币面值，与阵法的材料权重分开）。"""

        rows = self._data.dataset("基础定义").get("品级")
        if not isinstance(rows, Sequence) or isinstance(rows, (str, bytes)):
            raise AssetStateError("品级.json 必须是数组")
        units: dict[str, int] = {}
        for row in rows:
            entry = _require_mapping(row, "品级")
            grade_id = _require_text(entry.get("编号"), "品级.编号")
            units[grade_id] = _require_positive_int(
                entry.get("灵石面值"), "品级.灵石面值"
            )
        for grade_id in self._grades:
            if grade_id not in units:
                raise AssetStateError(f"灵石规则缺少品级:{grade_id }")
        return units

    def spirit_stone_unit_grade_name(self) -> str:
        """灵石计价单位：品级表里「灵石面值」最小的品级名。

        面值最小的那一档就是 1 个灵石当量的计价单位；名称与面值都取自
        data/基础/定义/品级.json，改数据自动跟，不在代码里写死。
        """

        self._require_initialized()
        units = self.spirit_stone_units()
        base_id = min(
            units, key=lambda grade_id: (units[grade_id], self._grades[grade_id].order)
        )
        return self._grades[base_id].name

    async def spirit_stone_balance(self, game_user_id: str) -> int:
        """把纳戒里的灵石按品级折成黄品当量。"""

        self._require_initialized()
        units = self.spirit_stone_units()
        total = 0
        for stack in await self.inventory_stacks(game_user_id, self.SPIRIT_STONE_ID):
            total += stack.quantity * units[stack.grade.grade_id]
        return total

    async def plan_spirit_stone_change(
        self, game_user_id: str, delta: int
    ) -> InventoryMutationPlan:
        """加减灵石：先按面值算总额，再重新分品找零；加减都无损。"""

        self._require_initialized()
        if isinstance(delta, bool) or not isinstance(delta, int):
            raise InventoryChangeError("灵石变化必须是整数")
        if delta == 0:
            return InventoryMutationPlan((), ())
        units = self.spirit_stone_units()
        ordered = sorted(units, key=lambda grade_id: self._grades[grade_id].order)
        held = {
            stack.grade.grade_id: stack.quantity
            for stack in await self.inventory_stacks(game_user_id, self.SPIRIT_STONE_ID)
        }
        unknown = set(held) - set(units)
        if unknown:
            raise InventoryChangeError(f"库存里有未登记品级的灵石:{sorted (unknown )}")
        total = sum(held.get(grade_id, 0) * units[grade_id] for grade_id in ordered)
        after = total + delta
        if after < 0:
            raise InventoryChangeError(f"灵石不足:现有{total },需要{-delta }")
            # 先按面值从高到低重新分品；余数一定是黄品，因为最低面值为 1。
        desired = {grade_id: 0 for grade_id in ordered}
        remaining = after
        for grade_id in reversed(ordered):
            unit = units[grade_id]
            count = remaining // unit
            desired[grade_id] = count
            remaining -= count * unit
        if remaining:
            desired[ordered[0]] += remaining
        adjustments = [
            InventoryAdjustment(
                self.SPIRIT_STONE_ID,
                grade_id,
                desired[grade_id] - held.get(grade_id, 0),
            )
            for grade_id in ordered
            if desired[grade_id] != held.get(grade_id, 0)
        ]
        return await self.plan_inventory_changes(game_user_id, tuple(adjustments))

    async def plan_spirit_stone_deposit(
        self, game_user_id: str, amount: int,
    ) -> InventoryMutationPlan:
        """按计价单位入账，只更新最低面值的一档库存。"""
        units = self.spirit_stone_units()
        grade_id = min(units, key=units.__getitem__)
        if units[grade_id] != 1 or isinstance(amount, bool) or not isinstance(amount, int) or amount <= 0:
            raise InventoryChangeError("灵石入账需要面值为 1 的品级及正整数数量")
        return await self.plan_inventory_changes(
            game_user_id, (InventoryAdjustment(self.SPIRIT_STONE_ID, grade_id, amount),),
        )

    def draw_drop_grade(self, *, seed: int) -> AssetGrade:
        """按物品规则的逆权重抽取一次掉落品级。"""

        self._require_initialized()
        source = random.Random(seed)
        grade_ids = tuple(sorted(self._grades, key=lambda key: self._grades[key].order))
        weights = tuple(self._grade_drop_weights[grade_id] for grade_id in grade_ids)
        return self._grades[source.choices(grade_ids, weights=weights, k=1)[0]]

    async def formation_entries(self, game_user_id: str) -> tuple[AssetEntry, ...]:
        """玩家个人阵藏的全部条目，按条目键稳定排序。

        捐入宗门万珍殿时要先把玩家写的阵法名换成条目键；这一步需要「我有哪些阵法」这
        个事实，它属于阵藏（本服务的资产面），所以由这里给，而不是让调用方去筛快照。
        """

        snapshot = await self.snapshot(game_user_id)
        return tuple(
            sorted(
                (entry for entry in snapshot.entries if entry.category == "阵藏"),
                key=lambda entry: entry.instance_key,
            )
        )

    def inventory_names(self, item_id: str, grade_id: str) -> tuple[str, str]:
        """返回库存物品的正式名称与品级名称。"""
        return _inventory_name(self._data, item_id), self.inventory_grade(item_id, grade_id).name

    def inventory_grade(self, item_id: str, grade_id: str) -> AssetGrade:
        """库存品级投影；无品级物品不注册品级、不写品级事实。"""
        _, category = self._number_identity(item_id)
        raw = self._data.entity(category, item_id) if category == "丹药" else {}
        if raw.get("无品级") is True:
            if grade_id != "":
                raise AssetStateError("该物品无品级,不能指定品级")
            return AssetGrade("", "", 0, Decimal(1), Decimal(1), Decimal(1))
        return self.grade(grade_id)

    def inventory_grade_ids(self, item_id: str) -> tuple[str, ...]:
        _, category = self._number_identity(item_id)
        return ("",) if category == "丹药" and self._data.entity(category, item_id).get("无品级") is True else tuple(self._grades)

    def _inventory_value(self, item_id: str, grade_id: str, quantity: int) -> dict:
        self.inventory_grade(item_id, grade_id)
        return {"编号": item_id, **({"品级": grade_id} if grade_id else {}), "数量": quantity}

    async def inventory_stacks(
        self, game_user_id: str, item_id: str
    ) -> tuple[InventoryStack, ...]:
        self._require_initialized()
        normalized_user_id = _required_text(game_user_id, "game_user_id")
        normalized_item_id = _required_text(item_id, "物品编号")
        item_name = _inventory_name(self._data, normalized_item_id)
        addresses = tuple(
            StateAddress(
                normalized_user_id,
                "inventory",
                format_item_ref(ItemRef(item=normalized_item_id, grade=grade_id)),
            )
            for grade_id in self.inventory_grade_ids(normalized_item_id)
        )
        snapshots = await self._database.get_many(addresses)
        result: list[InventoryStack] = []
        for snapshot in snapshots:
            value = _require_mapping(snapshot.value, "普通物品")
            item_id = parse_item_ref(snapshot.address.state_key).item
            if item_id != normalized_item_id:
                raise AssetStateError("普通物品状态键与查询编号不一致")
            grade = self.inventory_grade(normalized_item_id, value.get("品级", ""))
            if set(value) != ({"编号", "数量", "品级"} if grade.grade_id else {"编号", "数量"}) or value["编号"] != normalized_item_id:
                raise AssetStateError("普通物品字段与定义不一致")
            _expect_key(
                snapshot,
                format_item_ref(ItemRef(item=normalized_item_id, grade=grade.grade_id)),
            )
            result.append(
                InventoryStack(
                    normalized_item_id,
                    item_name,
                    grade,
                    _require_positive_int(value.get("数量"), "普通物品.数量"),
                    snapshot.version,
                )
            )
        return tuple(sorted(result, key=lambda stack: stack.grade.order))

    def initial_inventory_mutations(
        self,
        game_user_id: str,
        items: Sequence[tuple[str, str, str, int]],
    ) -> tuple[StateMutation, ...]:
        """为创建人物事务生成由资产核心负责的初始背包状态。"""

        self._require_initialized()
        normalized_user_id = _required_text(game_user_id, "game_user_id")
        result: list[StateMutation] = []
        seen: set[tuple[str, str]] = set()
        for dataset, item_id, grade_id, quantity in items:
            normalized_dataset = _required_text(dataset, "初始物品.数据集")
            normalized_item_id = _required_text(item_id, "初始物品.编号")
            normalized_grade_id = self.inventory_grade(normalized_item_id, grade_id).grade_id
            if (
                isinstance(quantity, bool)
                or not isinstance(quantity, int)
                or quantity < 1
            ):
                raise InventoryChangeError("初始物品数量必须是正整数")
            _entity_name(self._data, normalized_dataset, normalized_item_id)
            key = (normalized_item_id, normalized_grade_id)
            if key in seen:
                raise InventoryChangeError("初始物品重复:同一品级的这份物品已经存在")
            seen.add(key)
            result.append(
                StateMutation(
                    normalized_user_id,
                    "inventory",
                    format_item_ref(
                        ItemRef(item=normalized_item_id, grade=normalized_grade_id)
                    ),
                    self._inventory_value(normalized_item_id, normalized_grade_id, quantity),
                    0,
                )
            )
        return tuple(result)

    async def plan_inventory_changes(
        self,
        game_user_id: str,
        adjustments: Sequence[InventoryAdjustment],
    ) -> InventoryMutationPlan:
        """合并同一库存地址的变化，生成可与其他领域一起提交的操作。"""

        self._require_initialized()
        normalized_user_id = _required_text(game_user_id, "game_user_id")
        totals: dict[tuple[str, str], int] = {}
        for adjustment in adjustments:
            item_id = _required_text(adjustment.item_id, "库存变化.物品编号")
            grade_id = self.inventory_grade(item_id, adjustment.grade_id).grade_id
            delta = adjustment.quantity_delta
            if isinstance(delta, bool) or not isinstance(delta, int) or delta == 0:
                raise InventoryChangeError("库存变化数量必须是非零整数")
            _inventory_name(self._data, item_id)
            key = (item_id, grade_id)
            totals[key] = totals.get(key, 0) + delta
        totals = {key: delta for key, delta in totals.items() if delta}
        if not totals:
            return InventoryMutationPlan((), ())

        addresses = tuple(
            StateAddress(
                normalized_user_id,
                "inventory",
                format_item_ref(ItemRef(item=item_id, grade=grade_id)),
            )
            for item_id, grade_id in totals
        )
        snapshots = await self._database.get_many(addresses)
        snapshot_by_key = {
            snapshot.address.state_key: snapshot for snapshot in snapshots
        }
        changes: list[InventoryChange] = []
        operations: list[StateMutation] = []
        for item_id, grade_id in sorted(
            totals,
            key=lambda key: (key[0], self.inventory_grade(*key).order),
        ):
            state_key = format_item_ref(ItemRef(item=item_id, grade=grade_id))
            snapshot = snapshot_by_key.get(state_key)
            before = 0
            version = 0
            if snapshot is not None:
                value = _require_mapping(snapshot.value, f"inventory/{state_key }")
                if dict(value) != self._inventory_value(item_id, grade_id, value.get("数量")):
                    raise AssetStateError("库存字段与定义不一致")
                before = _require_positive_int(
                    value.get("数量"), f"inventory/{state_key }.数量"
                )
                version = snapshot.version
            after = before + totals[(item_id, grade_id)]
            if after < 0:
                item_name = _inventory_name(self._data, item_id)
                grade_name = self.inventory_grade(item_id, grade_id).name
                required = -totals[(item_id, grade_id)]
                raise InventoryInsufficientError(
                    f"{grade_name}{item_name}数量不足:现有{before},需要{required}",
                    available=before, required=required,
                )
            value = (
                self._inventory_value(item_id, grade_id, after) if after else None
            )
            operations.append(
                StateMutation(
                    normalized_user_id,
                    "inventory",
                    state_key,
                    value,
                    version,
                )
            )
            changes.append(
                InventoryChange(
                    item_id,
                    _inventory_name(self._data, item_id),
                    self.inventory_grade(item_id, grade_id),
                    before,
                    after,
                )
            )
        return InventoryMutationPlan(tuple(changes), tuple(operations))

    async def cultivation_ownership(
        self,
        game_user_id: str,
        category: str,
        content_id: str,
        grade_id: str,
    ) -> CultivationOwnership:
        """精确确认玩家道藏中的一个修行实例。"""

        self._require_initialized()
        normalized_user_id = _required_text(game_user_id, "game_user_id")
        normalized_category = _required_text(category, "修行类别")
        if normalized_category not in self._data.build_card_sections():
            raise AssetStateError(f"不能装配该类别:{normalized_category }")
        normalized_content_id = _required_text(content_id, "修行编号")
        normalized_grade_id = self.grade(grade_id).grade_id
        record = self._data.entity_record(normalized_category, normalized_content_id)
        if record.number_category != normalized_category:
            raise AssetStateError("修行编号类别不匹配")
        snapshot = await self._database.get(
            StateAddress(
                normalized_user_id,
                "cultivation_library",
                _cultivation_state_key(
                    normalized_category, normalized_content_id, normalized_grade_id
                ),
            )
        )
        if snapshot is None:
            # 玩家看得懂的话：别把"道藏"当成"没这东西"的黑话。
            raise CultivationOwnershipMissingError("你的道藏里没有这门功法或真意:先取得它,再来装配")
        value = _require_mapping(snapshot.value, "道藏实例")
        if _require_text(value.get("编号"), "道藏实例.编号") != normalized_content_id:
            raise AssetStateError("道藏状态键与编号不一致")
        stored_grade = self.grade(_require_text(value.get("品级"), "道藏实例.品级"))
        if stored_grade.grade_id != normalized_grade_id:
            raise AssetStateError(
                f"道藏状态键与记录品级不一致:{stored_grade.grade_id}"
            )
        return CultivationOwnership(
            normalized_category,
            normalized_content_id,
            _entity_name(self._data, normalized_category, normalized_content_id),
            stored_grade,
            snapshot.version,
            _cultivation_state_key(
                normalized_category, normalized_content_id, normalized_grade_id
            ),
        )

    async def plan_cultivation_acquisitions(
        self,
        game_user_id: str,
        acquisitions: Sequence[CultivationAcquisition],
    ) -> CultivationAcquisitionPlan:
        """把功法或真意取得结果转换为唯一所有权变更。"""

        self._require_initialized()
        normalized_user_id = _required_text(game_user_id, "game_user_id")
        normalized: list[tuple[str, str, AssetGrade]] = []
        for acquisition in acquisitions:
            category = _required_text(acquisition.category, "修行取得.类别")
            if category not in self._data.build_card_sections():
                raise AssetStateError(f"只有功法与真意可以收入道藏:{category }")
            content_id = _required_text(acquisition.content_id, "修行取得.编号")
            record = self._data.entity_record(category, content_id)
            if record.number_category != category:
                raise AssetStateError("修行取得编号类别不匹配")
            normalized.append((category, content_id, self.grade(acquisition.grade_id)))
        if not normalized:
            return CultivationAcquisitionPlan((), ())

        keys = tuple(
            dict.fromkeys(
                _cultivation_state_key(category, content_id, grade.grade_id)
                for category, content_id, grade in normalized
            )
        )
        snapshots = await self._database.get_many(
            tuple(
                StateAddress(normalized_user_id, "cultivation_library", key)
                for key in keys
            )
        )
        existing = {snapshot.address.state_key: snapshot for snapshot in snapshots}
        pending: dict[str, tuple[str, str, AssetGrade]] = {}
        results: list[CultivationAcquisitionResult] = []
        for category, content_id, grade in normalized:
            key = _cultivation_state_key(category, content_id, grade.grade_id)
            current = pending.get(key)
            if current is None and key in existing:
                value = _require_mapping(
                    existing[key].value, f"cultivation_library/{key }"
                )
                _expect_key(existing[key], key)
                if (set(value) != {"编号", "品级"}
                    or value["编号"] != content_id
                    or value["品级"] != grade.grade_id):
                    raise AssetStateError("修行所有权状态键与编号,品级不一致")
                current = (category, content_id, grade)
            if current is None:
                outcome = "新得"
                pending[key] = (category, content_id, grade)
            else:
                outcome = "复悟"
            results.append(
                CultivationAcquisitionResult(
                    category,
                    content_id,
                    _entity_name(self._data, category, content_id),
                    grade,
                    outcome,
                )
            )
        operations = tuple(
            StateMutation(
                normalized_user_id,
                "cultivation_library",
                key,
                {"编号": content_id, "品级": grade.grade_id},
                existing[key].version if key in existing else 0,
            )
            for key, (_, content_id, grade) in pending.items()
        )
        return CultivationAcquisitionPlan(tuple(results), operations)

    async def law_reserve_stack(
        self, game_user_id: str, law_id: str
    ) -> LawReserveStack:
        """取得玩家器藏中的一类待覆炼器律。"""

        self._require_initialized()
        normalized_user_id = _required_text(game_user_id, "game_user_id")
        normalized_law_id = _required_text(law_id, "器律编号")
        law = self._data.entity("器律", normalized_law_id)
        snapshot = await self._database.get(
            StateAddress(normalized_user_id, "law_reserve", normalized_law_id)
        )
        if snapshot is None:
            raise LawReserveMissingError("器藏中没有该器律")
        value = _require_mapping(snapshot.value, "器藏实例")
        if _require_text(value.get("编号"), "器藏实例.编号") != normalized_law_id:
            raise AssetStateError("器藏状态键与编号不一致")
        return LawReserveStack(
            normalized_law_id,
            _required_entity_text(law, "名称", f"器律 {normalized_law_id }"),
            _required_entity_text(law, "器阶", f"器律 {normalized_law_id }"),
            _require_positive_int(value.get("数量"), "器藏实例.数量"),
            snapshot.version,
        )

    async def plan_law_reserve_consumption(
        self, game_user_id: str, law_id: str, *, quantity: int = 1
    ) -> LawReserveChangePlan:
        """为覆炼事务生成一份共享器藏扣除。"""

        stack = await self.law_reserve_stack(game_user_id, law_id)
        quantity = _require_positive_int(quantity, "器律消耗数量")
        if stack.quantity < quantity:
            raise AssetStateError(
                f"{stack .name }不足:需要{quantity }份,现有{stack .quantity }份"
            )
        after = stack.quantity - quantity
        return LawReserveChangePlan(
            stack,
            after,
            StateMutation(
                _required_text(game_user_id, "game_user_id"),
                "law_reserve",
                stack.law_id,
                {"编号": stack.law_id, "数量": after} if after else None,
                stack.version,
            ),
        )

    async def plan_law_reserve_acquisition(
        self, game_user_id: str, law_id: str, quantity: int = 1
    ) -> LawReserveAcquisitionPlan:
        """为炼器事务生成一类器律的器藏增量。"""

        self._require_initialized()
        normalized_user_id = _required_text(game_user_id, "game_user_id")
        normalized_law_id = _required_text(law_id, "器律编号")
        if isinstance(quantity, bool) or not isinstance(quantity, int) or quantity < 1:
            raise AssetStateError("器律取得数量必须是正整数")
        law = self._data.entity("器律", normalized_law_id)
        name = _required_entity_text(law, "名称", f"器律 {normalized_law_id }")
        stage = _required_entity_text(law, "器阶", f"器律 {normalized_law_id }")
        snapshot = await self._database.get(
            StateAddress(normalized_user_id, "law_reserve", normalized_law_id)
        )
        before = 0
        version = 0
        if snapshot is not None:
            value = _require_mapping(snapshot.value, "器藏实例")
            if _require_text(value.get("编号"), "器藏实例.编号") != normalized_law_id:
                raise AssetStateError("器藏状态键与编号不一致")
            before = _require_positive_int(value.get("数量"), "器藏实例.数量")
            version = snapshot.version
        after = before + quantity
        return LawReserveAcquisitionPlan(
            normalized_law_id,
            name,
            stage,
            before,
            after,
            StateMutation(
                normalized_user_id,
                "law_reserve",
                normalized_law_id,
                {"编号": normalized_law_id, "数量": after},
                version,
            ),
        )

    async def plan_formation_reserve_acquisition(
        self,
        game_user_id: str,
        formation_id: str,
        grade_id: str,
        *,
        materials: Mapping[str, str] | None = None,
        treasure_id: str = "",
        modifiers: Mapping[str, str] | None = None,
    ) -> FormationReserveAcquisitionPlan:
        """为炼阵事务生成固定品阵法增量或独立圣品实例。"""

        self._require_initialized()
        normalized_user_id = _required_text(game_user_id, "game_user_id")
        normalized_formation_id = _required_text(formation_id, "阵法编号")
        formation = self._data.entity("阵法", normalized_formation_id)
        name = _required_entity_text(
            formation, "名称", f"阵法 {normalized_formation_id }"
        )
        grade = self.grade(grade_id)
        normalized_treasure_id = str(treasure_id or "").strip()
        normalized_modifiers = {
            _required_text(key, "阵法灵宝效果.字段"): _required_text(
                value, f"阵法灵宝效果.{key }"
            )
            for key, value in (modifiers or {}).items()
        }
        if bool(normalized_treasure_id) != bool(normalized_modifiers):
            raise AssetStateError("阵法灵宝编号和效果必须同时存在或同时为空")
        if grade.grade_id == "05":
            holy_key = format_item_ref(
                ItemRef(
                    item=normalized_formation_id,
                    grade=grade.grade_id,
                    treasure=normalized_treasure_id,
                    extra=tuple(
                        (str(key), str(value))
                        for key, value in sorted((materials or {}).items())
                    ),
                )
            )
            snapshot = await self._database.get(
                StateAddress(normalized_user_id, "formation_reserve", holy_key)
            )
            before = 0
            version = 0
            if snapshot is not None:
                value = _require_mapping(
                    snapshot.value, f"formation_reserve/{holy_key }"
                )
                before = _require_positive_int(value.get("数量"), "阵藏.数量")
                version = snapshot.version
            return self._holy_formation_plan(
                normalized_user_id,
                normalized_formation_id,
                name,
                grade.grade_id,
                grade.name,
                materials,
                normalized_treasure_id,
                normalized_modifiers,
                before=before,
                version=version,
            )
        if materials:
            raise AssetStateError("天地玄黄阵法不能保存额外材料投入")
            # 固定品的身份就是「品级编号＋阵法编号」，带增幅灵宝的再挂方括号灵宝编号——
            # 键**照玩家看到的那套写法写**（物品[灵宝]、品级在前），所以可读、可推、能按数量堆叠；
            # 不带灵宝的就没有第三段，因此「无灵宝」这种空壳永远不会出现。
        state_key = format_item_ref(
            ItemRef(
                item=formation_id,
                grade=grade_id,
                treasure=treasure_id,
            )
        )
        snapshot = await self._database.get(
            StateAddress(normalized_user_id, "formation_reserve", state_key)
        )
        before = 0
        version = 0
        if snapshot is not None:
            value = _require_mapping(snapshot.value, f"formation_reserve/{state_key }")
            if (
                _require_text(value.get("阵法编号"), "阵藏.阵法编号")
                != normalized_formation_id
            ):
                raise AssetStateError("阵藏状态键与阵法编号不一致")
            stored_grade = self.grade(_require_text(value.get("品级"), "阵藏.品级"))
            if stored_grade.grade_id != grade.grade_id:
                raise AssetStateError("阵藏状态键与品级不一致")
            if str(value.get("灵宝编号") or "").strip() != normalized_treasure_id:
                raise AssetStateError("阵藏状态键与灵宝编号不一致")
            if {
                str(key): str(raw)
                for key, raw in _require_mapping(
                    value.get("灵宝效果"), "阵藏.灵宝效果"
                ).items()
            } != normalized_modifiers:
                raise AssetStateError("阵藏堆叠包含不同的灵宝效果")
            before = _require_positive_int(value.get("数量"), "阵藏.数量")
            version = snapshot.version
        after = before + 1
        stack = FormationReserveStack(
            state_key,
            formation_id,
            name,
            grade_id,
            grade.name,
            after,
            (),
            normalized_treasure_id,
            tuple(sorted(normalized_modifiers.items())),
            version,
        )
        return FormationReserveAcquisitionPlan(
            stack,
            before,
            after,
            StateMutation(
                normalized_user_id,
                "formation_reserve",
                state_key,
                {
                    "阵法编号": normalized_formation_id,
                    "品级": grade.grade_id,
                    "数量": after,
                    "灵宝编号": normalized_treasure_id,
                    "灵宝效果": normalized_modifiers,
                },
                version,
            ),
        )

    def _holy_formation_plan(
        self,
        game_user_id: str,
        formation_id: str,
        name: str,
        grade_id: str,
        grade_name: str,
        materials: Mapping[str, str] | None,
        treasure_id: str,
        modifiers: Mapping[str, str],
        *,
        before: int = 0,
        version: int = 0,
    ) -> FormationReserveAcquisitionPlan:
        """圣品按完整身份堆叠，投入三项必须齐。"""

        values = {
            key: _required_text(value, f"圣品阵法.投入.{key }")
            for key, value in (materials or {}).items()
        }
        if set(values) != MATERIAL_CATEGORY_SET:
            raise AssetStateError("圣品阵法必须完整保存兽宝,灵矿和灵植投入")
            # 同键堆叠：同样的（阵法＋品级＋灵宝＋投入）就是同一件东西，第二件把数量加上去。
        after = before + 1
        # 键就是统一形式＋扩展位：品级＋阵法编号[灵宝]{投入}——光看键就能解析出这一件的全部身份。
        state_key = format_item_ref(
            ItemRef(
                item=formation_id,
                grade=grade_id,
                treasure=treasure_id,
                extra=tuple((key, values[key]) for key in MATERIAL_CATEGORIES),
            )
        )
        stack = FormationReserveStack(
            state_key,
            formation_id,
            name,
            grade_id,
            grade_name,
            after,
            tuple((key, values[key]) for key in MATERIAL_CATEGORIES),
            treasure_id,
            tuple(sorted(modifiers.items())),
            version,
        )
        return FormationReserveAcquisitionPlan(
            stack,
            before,
            after,
            StateMutation(
                game_user_id,
                "formation_reserve",
                state_key,
                {
                    "阵法编号": formation_id,
                    "品级": grade_id,
                    "数量": after,
                    "投入": values,
                    "灵宝编号": treasure_id,
                    "灵宝效果": modifiers,
                },
                version,
            ),
        )

    async def formation_reserve_stack(
        self, game_user_id: str, state_key: str
    ) -> FormationReserveStack:
        """按完整阵藏条目键读取数量及投入。"""

        self._require_initialized()
        normalized_user_id = _required_text(game_user_id, "game_user_id")
        normalized_key = _required_text(state_key, "阵藏条目")
        snapshot = await self._database.get(
            StateAddress(normalized_user_id, "formation_reserve", normalized_key)
        )
        if snapshot is None:
            raise AssetStateError("阵藏中没有该阵法")
        value = _require_mapping(snapshot.value, f"formation_reserve/{normalized_key }")
        formation_id = _require_text(value.get("阵法编号"), "阵藏.阵法编号")
        formation = self._data.entity("阵法", formation_id)
        name = _required_entity_text(formation, "名称", f"阵法 {formation_id }")
        grade = self.grade(_require_text(value.get("品级"), "阵藏.品级"))
        treasure_id = str(value.get("灵宝编号") or "").strip()
        raw_modifiers = _require_mapping(value.get("灵宝效果"), "阵藏.灵宝效果")
        modifiers = tuple(
            sorted(
                (
                    _required_text(key, "阵藏.灵宝效果.字段"),
                    _required_text(raw, f"阵藏.灵宝效果.{key }"),
                )
                for key, raw in raw_modifiers.items()
            )
        )
        if bool(treasure_id) != bool(modifiers):
            raise AssetStateError("阵藏灵宝编号和效果不完整")
        if grade.grade_id == "05":
            raw_materials = _require_mapping(value.get("投入"), "圣品阵法.投入")
            materials = tuple(
                (
                    key,
                    _required_text(raw_materials.get(key), f"圣品阵法.投入.{key }"),
                )
                for key in MATERIAL_CATEGORIES
            )
            quantity = _require_positive_int(value.get("数量"), "阵藏.数量")
        else:
            # 固定品的键就是「品级编号＋阵法编号」，带增幅灵宝的再挂方括号灵宝编号；
            # 不带灵宝的没有第三段——所以「无灵宝」这种空壳永远不会出现在键里。
            expected = format_item_ref(
                ItemRef(item=formation_id, grade=grade.grade_id, treasure=treasure_id)
            )
            if normalized_key != expected:
                raise AssetStateError("固定品阵藏状态键与内容不一致")
            materials = ()
            quantity = _require_positive_int(value.get("数量"), "阵藏.数量")
        return FormationReserveStack(
            normalized_key,
            formation_id,
            name,
            grade.grade_id,
            grade.name,
            quantity,
            materials,
            treasure_id,
            modifiers,
            snapshot.version,
        )

    async def plan_formation_reserve_consumption(
        self, game_user_id: str, state_key: str
    ) -> FormationReserveConsumptionPlan:
        """为布阵事务生成一份阵藏扣除。"""

        stack = await self.formation_reserve_stack(game_user_id, state_key)
        after = stack.quantity - 1
        value = None
        if after:
            value = {
                "阵法编号": stack.formation_id,
                "品级": stack.grade_id,
                "数量": after,
                "灵宝编号": stack.treasure_id,
                "灵宝效果": dict(stack.modifiers),
            }
            if stack.grade_id == "05":
                value["投入"] = dict(stack.materials)
        return FormationReserveConsumptionPlan(
            stack,
            after,
            StateMutation(
                _required_text(game_user_id, "game_user_id"),
                "formation_reserve",
                stack.state_key,
                value,
                stack.version,
            ),
        )

    def _entry(
        self,
        snapshot: StateSnapshot,
        equipped: Mapping[tuple[str, str], tuple[str, ...]],
    ) -> AssetEntry:
        state_type = snapshot.address.state_type
        category = self._category_by_state.get(state_type)
        if category is None:
            raise AssetStateError(f"纳戒未登记状态类型:{state_type }")
        value = _require_mapping(
            snapshot.value, f"{state_type }/{snapshot .address .state_key }"
        )
        content_id = _require_text(
            value.get("阵法编号" if state_type == "formation_reserve" else "编号"), "资产编号"
        )
        if state_type == "inventory":
            return self._inventory_entry(snapshot, category, content_id, value)
        if state_type == "cultivation_library":
            return self._cultivation_entry(
                snapshot, category, content_id, value, equipped
            )
        if state_type == "law_reserve":
            return self._law_entry(snapshot, category, content_id, value)
        if state_type == "formation_reserve":
            return self._formation_entry(snapshot, category, content_id, value)
        raise AssetStateError(f"纳戒未登记状态类型:{state_type }")

    def _inventory_entry(
        self,
        snapshot: StateSnapshot,
        category: str,
        content_id: str,
        value: Mapping[str, object],
    ) -> AssetEntry:
        number_category, _ = self._number_identity(content_id)
        grade = self.inventory_grade(content_id, value.get("品级", ""))
        grade_id, grade_name = grade.grade_id, grade.name
        if set(value) != ({"编号", "数量", "品级"} if grade_id else {"编号", "数量"}):
            raise AssetStateError("普通物品字段与定义不一致")
        quantity = _require_positive_int(value.get("数量"), "普通物品.数量")
        _expect_key(snapshot, format_item_ref(ItemRef(item=content_id, grade=grade_id)))
        name = _inventory_name(self._data, content_id)
        subcategory = self._match_subcategory(category, "编号类别", number_category)
        return AssetEntry(
            category,
            subcategory,
            content_id,
            snapshot.address.state_key,
            name,
            grade_id,
            grade_name,
            quantity,
            updated_at=snapshot.updated_at,
        )

    def _cultivation_entry(
        self,
        snapshot: StateSnapshot,
        category: str,
        content_id: str,
        value: Mapping[str, object],
        equipped: Mapping[tuple[str, str], tuple[str, ...]],
    ) -> AssetEntry:
        number_category, _ = self._number_identity(content_id)
        if number_category not in self._data.build_card_sections():
            raise AssetStateError(f"道藏包含非法编号:{content_id }")
        grade_id, grade_name = self._grade(value.get("品级"))
        _expect_key(
            snapshot, _cultivation_state_key(number_category, content_id, grade_id)
        )
        name = _entity_name(self._data, number_category, content_id)
        subcategory = self._match_subcategory(category, "编号类别", number_category)
        return AssetEntry(
            category,
            subcategory,
            content_id,
            snapshot.address.state_key,
            name,
            grade_id,
            grade_name,
            equipped_slots=equipped.get((content_id, grade_id), ()),
            updated_at=snapshot.updated_at,
        )

    def _law_entry(
        self,
        snapshot: StateSnapshot,
        category: str,
        content_id: str,
        value: Mapping[str, object],
    ) -> AssetEntry:
        _expect_key(snapshot, content_id)
        law = self._data.entity("器律", content_id)
        name = _required_entity_text(law, "名称", f"器律 {content_id }")
        stage = _required_entity_text(law, "器阶", f"器律 {content_id }")
        quantity = _require_positive_int(value.get("数量"), "器藏.数量")
        subcategory = self._match_subcategory(category, "器阶", stage)
        return AssetEntry(
            category,
            subcategory,
            content_id,
            snapshot.address.state_key,
            name,
            quantity=quantity,
            updated_at=snapshot.updated_at,
        )

    def _formation_entry(
        self,
        snapshot: StateSnapshot,
        category: str,
        content_id: str,
        value: Mapping[str, object],
    ) -> AssetEntry:
        name = _entity_name(self._data, "阵法", content_id)
        grade_id, grade_name = self._grade(value.get("品级"))
        subcategory = self._match_subcategory(category, "品级", grade_id)
        material_total: int | None = None
        if grade_id == "05":
            materials = _require_mapping(value.get("投入"), "圣品阵法.投入")
            material_total = sum(
                _nonnegative_decimal(raw, f"圣品阵法.投入.{material }")
                for material, raw in materials.items()
            )
            quantity = _require_positive_int(value.get("数量"), "阵藏.数量")
        else:
            treasure_id = str(value.get("灵宝编号") or "").strip()
            expected = format_item_ref(
                ItemRef(item=content_id, grade=grade_id, treasure=treasure_id)
            )
            _expect_key(snapshot, expected)
            quantity = _require_positive_int(value.get("数量"), "阵藏.数量")
        return AssetEntry(
            category,
            subcategory,
            content_id,
            snapshot.address.state_key,
            name,
            grade_id,
            grade_name,
            quantity,
            material_total=material_total,
            updated_at=snapshot.updated_at,
            treasure_id=str(value.get("灵宝编号") or ""),
            modifiers=tuple(
                (str(field), str(raw))
                for field, raw in _require_mapping(
                    value.get("灵宝效果", {}), "阵藏.灵宝效果"
                ).items()
            ),
        )

    def _load_prefixes(self) -> None:
        """编号前缀 → (主体, 编号类别)；成员、顺序与上架标志由编号前缀表统一校验。"""

        self._prefixes = {
            row.prefix: (row.subject, row.category)
            for row in number_prefixes(self._data)
        }

    def _load_grades(self) -> None:
        rows = _require_sequence(
            self._data.dataset("基础定义").get("品级"), "基础/定义/品级.json"
        )
        self._grades = {
            _require_text(
                _require_mapping(raw, "品级[]").get("编号"), "品级.编号"
            ): AssetGrade(
                _require_text(_require_mapping(raw, "品级[]").get("编号"), "品级.编号"),
                _require_text(_require_mapping(raw, "品级[]").get("名称"), "品级.名称"),
                _require_positive_int(
                    _require_mapping(raw, "品级[]").get("阶序"), "品级.阶序"
                ),
                _decimal(
                    _require_mapping(raw, "品级[]").get("能力倍率"), "品级.能力倍率"
                ),
                _decimal(
                    _require_mapping(raw, "品级[]").get("价格系数"), "品级.价格系数"
                ),
                _decimal(
                    _require_mapping(raw, "品级[]").get("炼制倍率"), "品级.炼制倍率"
                ),
            )
            for raw in rows
        }
        self._grade_names = {}
        for grade_id, grade in self._grades.items():
            names = {grade.name, grade.name.removesuffix("品")}
            for name in names:
                normalized = _normalize(name)
                existing = self._grade_names.get(normalized)
                if existing is not None and existing != grade_id:
                    raise JsonDataError(f"品级简称重复:{name }")
                self._grade_names[normalized] = grade_id
        self._grade_drop_weights = {
            _require_text(_require_mapping(raw, "品级[]").get("编号"), "品级.编号"): 1.0
            / _require_positive_int(
                _require_mapping(raw, "品级[]").get("权重"), "品级.权重"
            )
            for raw in rows
        }

    def _load_categories(self, value: object) -> None:
        rows = _require_sequence(value, "纳戒.大类")
        categories: list[AssetCategory] = []
        states: dict[str, str] = {}
        rules: dict[tuple[str, str], Mapping[str, object]] = {}
        names: set[str] = set()
        for raw in rows:
            row = _require_mapping(raw, "纳戒.大类[]")
            name = _require_text(row.get("名称"), "纳戒.大类.名称")
            if name in names:
                raise JsonDataError(f"纳戒大类重复:{name }")
            names.add(name)
            state_type = _require_text(row.get("状态类型"), f"纳戒.{name }.状态类型")
            if state_type not in _STATE_TYPES or state_type in states:
                raise JsonDataError(f"纳戒状态类型非法或重复:{state_type }")
            states[state_type] = name
            subcategories: list[AssetSubcategory] = []
            subcategory_names: set[str] = set()
            derived_source = _DERIVED_SUBCATEGORY_SOURCES.get(state_type)
            if derived_source is not None:
                if "小类" in row:
                    raise JsonDataError(
                        f"纳戒.{name }.小类必须由{derived_source}派生,不能再写清单"
                    )
                for sub_name, field, value in self._derived_subcategories(
                    state_type
                ):
                    if sub_name in subcategory_names:
                        raise JsonDataError(f"纳戒小类重复:{name }/{sub_name }")
                    subcategory_names.add(sub_name)
                    subcategories.append(AssetSubcategory(sub_name))
                    rules[(name, sub_name)] = {field: value}
            else:
                sub_rows: list[Mapping[str, object]] = []
                for sub_raw in _require_sequence(
                    row.get("小类"), f"纳戒.{name }.小类"
                ):
                    sub = _require_mapping(sub_raw, f"纳戒.{name }.小类[]")
                    if "前缀类别" not in sub:
                        sub_rows.append(sub)
                        continue
                    if len(sub) != 1:
                        raise JsonDataError(
                            f"纳戒.{name }.小类.前缀类别必须单独成条"
                        )
                    source = _require_text(
                        sub.get("前缀类别"), f"纳戒.{name }.小类.前缀类别"
                    )
                    sub_rows.extend(
                        {"名称": prefix_row.subject, "编号类别": prefix_row.subject}
                        for prefix_row in number_prefixes(self._data, source)
                    )
                for sub in sub_rows:
                    sub_name = _require_text(
                        sub.get("名称"), f"纳戒.{name }.小类.名称"
                    )
                    if sub_name in subcategory_names:
                        raise JsonDataError(f"纳戒小类重复:{name }/{sub_name }")
                    subcategory_names.add(sub_name)
                    match_fields = {
                        str(key): raw_value
                        for key, raw_value in sub.items()
                        if key != "名称"
                    }
                    if len(match_fields) != 1:
                        raise JsonDataError(
                            f"纳戒小类必须只有一个归类条件:{sub_name }"
                        )
                    subcategories.append(AssetSubcategory(sub_name))
                    rules[(name, sub_name)] = match_fields
            categories.append(
                AssetCategory(
                    name,
                    _require_text(row.get("图标"), f"纳戒.{name }.图标"),
                    tuple(subcategories),
                )
            )
        if set(states) != _STATE_TYPES:
            raise JsonDataError("纳戒展示没有完整覆盖玩家资产状态类型")
        self._categories = tuple(categories)
        self._category_by_state = states
        self._subcategory_rules = rules

    def _derived_subcategories(
        self, state_type: str
    ) -> tuple[tuple[str, str, str], ...]:
        """器藏/阵藏小类由 owner 全量派生，返回 (小类名, 归类字段, 归类值)。"""

        if state_type == "law_reserve":
            rows = _require_sequence(
                self._data.dataset("器阶规则").get("器阶"),
                "物品/规则/器阶.json",
            )
            result: list[tuple[str, str, str]] = []
            for raw in rows:
                entry = _require_mapping(raw, "器阶[]")
                stage = _require_text(entry.get("名称"), "器阶.名称")
                if boolean(entry.get("有器律"), f"器阶.{stage }.有器律"):
                    result.append((f"{stage }器律", "器阶", stage))
            return tuple(result)
        if state_type == "formation_reserve":
            return tuple(
                (f"{grade.name }阵法", "品级", grade.grade_id)
                for grade in sorted(
                    self._grades.values(), key=lambda value: value.order
                )
            )
        raise JsonDataError(f"纳戒状态类型没有派生小类:{state_type }")

    def _validate_cultivation_rules(self) -> None:
        rules = _require_mapping(
            self._data.dataset("角色规则").get("修行所得"),
            "角色/规则/修行/修行所得.json",
        )
        for category in self._data.build_card_sections():
            policy = _require_mapping(
                rules.get(f"{category }取得"), f"修行所得.{category }取得"
            )
            identity = tuple(
                _require_text(field, f"修行所得.{category }取得.唯一实例[]")
                for field in _require_sequence(
                    policy.get("唯一实例"),
                    f"修行所得.{category }取得.唯一实例",
                )
            )
            expected = {
                "相同品级": "复悟",
                "不同品级": "分别持有",
                "装配": "主动更换",
                "复悟收益": "无",
                "积累": "无",
            }
            if identity != ("编号", "品级") or any(
                policy.get(key) != value for key, value in expected.items()
            ):
                raise JsonDataError(f"{category }取得规则与道藏唯一所有权契约不一致")
        acquisitions = tuple(
            _require_mapping(value, "修行所得.取得[]")
            for value in _require_sequence(rules.get("取得"), "修行所得.取得")
        )
        for category in self._data.build_card_sections():
            row = next(
                (
                    value
                    for value in acquisitions
                    if tuple(value.get("类别") or ()) == (category,)
                ),
                None,
            )
            if (
                row is None
                or row.get("进入") != "道藏"
                or row.get("相同实例") != "保留一份所有权"
            ):
                raise JsonDataError(f"{category }取得规则必须进入道藏并保留一份所有权")

    def _number_identity(self, content_id: str) -> tuple[str, str]:
        identity = self._prefixes.get(content_id[:2])
        if identity is None:
            raise AssetStateError(f"资产编号前缀未定义:{content_id }")
        subject, category = identity
        return (subject if category in {"丹药"} else category, category)

    def _grade(self, value: object) -> tuple[str, str]:
        grade_id = _require_text(value, "资产品级")
        grade = self._grades.get(grade_id)
        if grade is None:
            raise AssetStateError(f"资产使用未知品级:{grade_id }")
        return grade_id, grade.name

    def _match_subcategory(self, category: str, field: str, value: str) -> str:
        matches = [
            subcategory
            for (large, subcategory), rule in self._subcategory_rules.items()
            if large == category and rule.get(field) == value
        ]
        if len(matches) != 1:
            raise AssetStateError(
                f"纳戒资产必须且只能命中一个小类:{category }/{field }={value }"
            )
        return matches[0]


def _equipped_content(
    data: JsonDataService,
    snapshots: Sequence[StateSnapshot],
) -> Mapping[tuple[str, str], tuple[str, ...]]:
    cultivation = next(
        (
            snapshot.value
            for snapshot in snapshots
            if snapshot.address.state_type == "cultivation"
            and snapshot.address.state_key == "main"
        ),
        None,
    )
    if cultivation is None:
        return {}
    result: dict[tuple[str, str], list[str]] = {}
    for category in data.build_card_sections():
        slots = _require_sequence(
            cultivation.get(category), f"修行槽.{category }", allow_empty=True
        )
        for index, raw in enumerate(slots, start=1):
            if raw is None:
                continue
            entry = _require_mapping(raw, f"修行槽.{category }[{index }]")
            key = (
                _require_text(entry.get("编号"), "装配编号"),
                _require_text(entry.get("品级"), "装配品级"),
            )
            result.setdefault(key, []).append(f"{category }{index }")
    return {key: tuple(values) for key, values in result.items()}


def _sort_rules(value: object) -> AssetSortRules:
    rules = _require_mapping(value, "纳戒.排序")
    equipped_first = rules.get("已装配优先")
    if not isinstance(equipped_first, bool):
        raise JsonDataError("纳戒.排序.已装配优先必须是布尔值")
    grade_direction = _direction(rules.get("品级"), "纳戒.排序.品级")
    content_id_direction = _direction(rules.get("编号"), "纳戒.排序.编号")
    holy_formation_direction = _require_text(
        rules.get("圣品阵法"), "纳戒.排序.圣品阵法"
    )
    if holy_formation_direction not in {"炼制时间升序", "炼制时间降序"}:
        raise JsonDataError("纳戒.排序.圣品阵法只能是炼制时间升序或炼制时间降序")
    return AssetSortRules(
        equipped_first=equipped_first,
        grade_descending=grade_direction == "降序",
        content_id_descending=content_id_direction == "降序",
        holy_formation_newest_first=holy_formation_direction == "炼制时间降序",
    )


def _direction(value: object, label: str) -> str:
    direction = _require_text(value, label)
    if direction not in {"升序", "降序"}:
        raise JsonDataError(f"{label }只能是升序或降序")
    return direction


def _entity_name(data: JsonDataService, section: str, content_id: str) -> str:
    try:
        value = data.entity(section, content_id)
    except JsonDataError as exc:
        raise AssetStateError(f"资产引用不存在:{section } {content_id }") from exc
    return _required_entity_text(value, "名称", f"{section } {content_id }")

    # 能进纳戒的数据集在此统一解析；每个物品只属于一个数据集。


INVENTORY_SECTIONS = ("基础物品", "丹药")


def _inventory_name(data: JsonDataService, item_id: str) -> str:
    """按能进纳戒的数据集依次解析物品名。"""

    for section in INVENTORY_SECTIONS:
        try:
            return _entity_name(data, section, item_id)
        except (JsonDataError, AssetStateError):
            continue
    raise AssetStateError(f"纳戒物品不存在:{item_id }")


def _required_entity_text(value: Mapping[str, object], field: str, label: str) -> str:
    try:
        return _require_text(value.get(field), f"{label }.{field }")
    except AssetStateError as exc:
        raise AssetStateError(str(exc)) from exc


def _expect_key(snapshot: StateSnapshot, expected: str) -> None:
    if snapshot.address.state_key != expected:
        raise AssetStateError(
            f"资产状态键与正文不符:{snapshot .address .state_type }/"
            f"{snapshot .address .state_key } != {expected }"
        )


def _cultivation_state_key(category: str, content_id: str, grade_id: str) -> str:
    return format_item_ref(ItemRef(item=content_id, grade=grade_id))


def _require_mapping(value: object, label: str) -> Mapping[str, object]:
    return require_mapping(value, label, error=AssetStateError)


def _require_sequence(
    value: object, label: str, *, allow_empty: bool = False
) -> tuple[object, ...]:
    return sequence(value, label, AssetStateError, allow_empty=allow_empty)


def _require_text(value: object, label: str) -> str:
    return nonempty_text(value, label, error=AssetStateError)


def _required_text(value: object, label: str) -> str:
    return nonempty_text(value, label, error=InventoryChangeError)


def _normalize(value: object) -> str:
    return "".join(str(value or "").split()).casefold()


def _decimal(value: object, label: str) -> Decimal:
    try:
        result = Decimal(str(value))
    except (InvalidOperation, ValueError) as exc:
        raise JsonDataError(f"{label }必须是十进制数") from exc
    if not result.is_finite() or result <= 0:
        raise JsonDataError(f"{label }必须大于0")
    return result


def _require_positive_int(value: object, label: str) -> int:
    return positive_int(value, label, error=AssetStateError)


def _nonnegative_decimal(value: object, label: str) -> int:
    text = _require_text(value, label)
    if not text.isdecimal():
        raise AssetStateError(f"{label }必须是非负十进制字符串")
    return int(text)


__all__ = ["AssetService"]
