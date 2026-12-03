"""解释阵法 JSON，并管理炼阵、待战与战斗快照。"""

from __future__ import annotations

from collections.abc import Mapping
from decimal import Decimal, InvalidOperation
from types import MappingProxyType

from plugins.xiuxian.game.core.database import replay_after_race
from plugins.xiuxian.game.core.asset import (
    AssetEntry,
    AssetService,
    AssetStateError,
    InventoryAdjustment,
    InventoryChangeError,
    ItemRef,
    ItemRefError,
    format_item_ref,
    parse_item_ref,
)
from plugins.xiuxian.game.core.data import (
    ContractSet,
    JsonDataError,
    JsonDataService,
    boolean,
    require_mapping,
    nonnegative_int,
    positive_int,
    sequence,
    strict_text,
)
from plugins.xiuxian.game.core.database import (
    DatabaseService,
    IdempotencyConflictError,
    StateAddress,
    StateConflictError,
    StateMutation,
    TransactionCommand,
)
from plugins.xiuxian.game.core.innate_treasure import (
    InnateTreasureError,
    InnateTreasureService,
)
from plugins.xiuxian.game.core.pagination import page_window
from plugins.xiuxian.game.core.crafting import (
    CraftCostRules,
    CraftEnvironment,
    current_environment,
    entity_name,
    facility_from_payload,
    facility_payload,
    material_entries,
    material_quantity,
    payload_nonnegative_int,
    payload_positive_int,
    payload_text,
    request_text,
    require_texts,
)
from plugins.xiuxian.game.core.item_catalog import MATERIAL_CATEGORIES
from plugins.xiuxian.game.core.location import LocationService
from plugins.xiuxian.game.core.promotion import MaterialRequirement
from plugins.xiuxian.game.core.world import CraftFacility, WorldService
from plugins.xiuxian.game.core.data import number

from .contracts import (
    fixed_grade_text,
    FormationActivationPlan,
    FormationArmResult,
    FormationAssessment,
    FormationBattleProfile,
    FormationConflictError,
    FormationDefinition,
    FormationEntry,
    FormationCandidate,
    FormationChoiceError,
    FormationError,
    FormationMaterial,
    FormationMaterialError,
    FormationNodeRules,
    FormationOverview,
    FormationPrepared,
    FormationPreview,
    FormationRequirement,
    FormationResult,
    FormationTreasure,
    FormationSnapshot,
    FormationStatus,
    FormationUnavailableError,
)

_CATEGORIES = MATERIAL_CATEGORIES
# 品级名一律写全（规则：不许用短名，黄 要写 黄品）；档数、名称、编号与阶序全部取自
# data/基础/定义/品级.json，见 _load_grade_table，代码不另存一份。
_PREPARED_STATE = "prepared_formation"
_PREPARED_KEY = "main"
class FormationService:
    """阵法定义、材料投入、阵藏转换和战斗快照的唯一入口。"""

    def __init__(
        self,
        data: JsonDataService,
        database: DatabaseService,
        asset: AssetService,
        world: WorldService,
        location: LocationService,
        innate_treasure: InnateTreasureService,
    ) -> None:
        self._data = data
        self._database = database
        self._asset = asset
        self._world = world
        self._location = location
        self._innate_treasure = innate_treasure
        self._initialized = False
        self._rules: Mapping[str, object] = MappingProxyType({})
        self._grades: tuple[str, ...] = ()
        self._grade_rows: Mapping[str, Mapping[str, object]] = MappingProxyType({})
        self._grade_ids: Mapping[str, str] = MappingProxyType({})
        self._grade_names_by_id: Mapping[str, str] = MappingProxyType({})
        self._grade_orders: Mapping[str, int] = MappingProxyType({})
        self._top_grade_name = ""
        self._top_grade_id = ""
        self._fixed_grades: tuple[str, ...] = ()
        self._unbounded_grade = ""
        self._fixed_costs: Mapping[str, Mapping[str, int]] = MappingProxyType({})
        self._raw_formations: Mapping[str, Mapping[str, object]] = MappingProxyType({})
        self._formations: Mapping[str, FormationDefinition] = MappingProxyType({})
        self._formation_by_name: Mapping[str, str] = MappingProxyType({})
        self._cost_rules: CraftCostRules | None = None
        self._town_max_grade_name = ""
        self._page_limit = 0

    def initialize(self) -> FormationStatus:
        if self._initialized:
            raise RuntimeError("阵法核心微服务已经初始化")
        for ready, label in (
            (self._data.status().loaded, "JSON 数据微服务"),
            (self._database.status().initialized, "核心数据库"),
            (self._asset.status().initialized, "玩家资产核心"),
            (self._world.status().initialized, "世界核心"),
            (self._location.status().initialized, "位置核心"),
            (self._innate_treasure.status().initialized, "先天灵宝核心"),
        ):
            if not ready:
                raise RuntimeError(f"{label }必须先于阵法核心启动")
        self._rules = MappingProxyType(
            dict(
                require_mapping(
                    self._data.dataset("阵法规则").get("炼制"), "阵法规则.炼制"
                )
            )
        )
        self._grade_rows = MappingProxyType(
            {
                strict_text(
                    require_mapping(raw, "品级[]").get("名称"), "品级.名称"
                ): require_mapping(raw, "品级[]")
                for raw in sequence(
                    self._data.dataset("基础定义").get("品级"), "基础/定义/品级.json"
                )
            }
        )
        for grade_name, grade_row in self._grade_rows.items():
            positive_int(
                grade_row.get("阵法材料当量"),
                f"品级.{grade_name }.阵法材料当量",
            )
        self._load_grade_table()
        self._fixed_grades = self._load_fixed_grades()
        # 规则里只存两位编号；阵法内部按品级名分档，故在此一次性换成名称。
        self._unbounded_grade = self._asset.threshold_grade(
            self._rules.get("无上限品级"), "阵法规则.无上限品级"
        ).name
        self._fixed_costs = MappingProxyType(self._load_fixed_costs())
        self._town_max_grade_name = self._asset.threshold_grade(
            self._rules.get("城镇最高品级"), "阵法规则.城镇最高品级"
        ).name
        contract = ContractSet.load(
            self._data.dataset("阵法字段契约").get("阵法字段契约"),
            "玩法/炼制/炼阵/规则/阵法字段契约.json",
        )
        raw_formations = {}
        for formation_id, raw in self._data.entities("阵法").items():
            contract.validate(raw, "阵法", f"阵法 {formation_id }")
            raw_formations[formation_id] = require_mapping(raw, f"阵法 {formation_id }")
        self._raw_formations = MappingProxyType(raw_formations)
        self._cost_rules = CraftCostRules(self._data)
        for formation_id, raw in raw_formations.items():
            baseline = number(raw.get("基准当量"), f"阵法 {formation_id }.基准当量")
            if float(baseline) <= 0:
                raise JsonDataError(f"阵法 {formation_id }.基准当量必须大于 0")
        self._formations = MappingProxyType(
            {
                formation_id: FormationDefinition(
                    formation_id,
                    strict_text(raw.get("名称"), f"阵法 {formation_id }.名称"),
                )
                for formation_id, raw in raw_formations.items()
            }
        )
        self._formation_by_name = MappingProxyType(
            {
                value.name: formation_id
                for formation_id, value in self._formations.items()
            }
        )
        if len(self._formation_by_name) != len(self._formations):
            raise JsonDataError("阵法名称不能重复")
        self._page_limit = self._data.page_limit()
        self._validate_static_rules()
        self._initialized = True
        return self.status()

    def _load_grade_table(self) -> None:
        """从品级表推出顺序、名称与编号；代码不另存一份品级名。"""

        orders = {
            name: positive_int(row.get("阶序"), f"品级.{name }.阶序")
            for name, row in self._grade_rows.items()
        }
        if not orders or sorted(orders.values()) != list(range(1, len(orders) + 1)):
            raise JsonDataError("品级阶序必须是 1 到品级数的连续整数")
        self._grades = tuple(sorted(orders, key=lambda name: orders[name]))
        self._grade_orders = MappingProxyType(orders)
        self._grade_ids = MappingProxyType(
            {
                name: strict_text(
                    self._grade_rows[name].get("编号"), f"品级.{name }.编号"
                )
                for name in self._grades
            }
        )
        if len(set(self._grade_ids.values())) != len(self._grades):
            raise JsonDataError("品级编号不能重复")
        self._grade_names_by_id = MappingProxyType(
            {grade_id: name for name, grade_id in self._grade_ids.items()}
        )
        self._top_grade_name = self._grades[-1]
        self._top_grade_id = self._grade_ids[self._top_grade_name]

    def _load_fixed_grades(self) -> tuple[str, ...]:
        """固定炼制品级：由品级表的 `参与固定炼制` 标志派生，不在规则里另抄清单。"""

        fixed = tuple(
            name
            for name in self._grades
            if boolean(
                self._grade_rows[name].get("参与固定炼制"),
                f"品级.{name }.参与固定炼制",
            )
        )
        if not fixed:
            raise JsonDataError("品级表没有参与固定炼制的品级")
        return fixed

    def fixed_grade_names(self) -> tuple[str, ...]:
        """固定炼制品级（按阶序）：由品级表 `参与固定炼制` 标志派生。"""

        self._require_initialized()
        return self._fixed_grades

    def unbounded_grade_name(self) -> str:
        """无上限追加品级：由炼阵规则的 `无上限品级` 声明。"""

        self._require_initialized()
        return self._unbounded_grade

    def unbounded_material_minimums(self) -> Mapping[str, int]:
        """取得无上限品级的三相最低消耗。"""

        return self._fixed_costs[self.unbounded_grade_name()]

    def status(self) -> FormationStatus:
        return FormationStatus(
            self._initialized,
            len(self._formations),
            self._world.facility_count(),
            len(self._fixed_grades),
            self._unbounded_grade,
        )

    def formations(self) -> tuple[FormationDefinition, ...]:
        self._require_initialized()
        return tuple(
            sorted(self._formations.values(), key=lambda value: value.formation_id)
        )

    def definition(self, identifier: str) -> FormationDefinition:
        """按编号或名称读取正式阵法定义。"""
        return self._resolve_formation(identifier)

    def requirements(
        self, identifier: str, grade_name: str, quantity: int = 1
    ) -> tuple[MaterialRequirement, ...]:
        """完整基础配方：两条指定品级阵核，以及可混品的三类普通辅材。"""

        self._require_initialized()
        count = positive_int(quantity, "炼阵数量")
        formation = self._resolve_formation(identifier)
        raw = require_mapping(
            self._raw_formations.get(formation.formation_id),
            f"阵法 {formation .formation_id }",
        )
        core_ids = tuple(
            strict_text(value, f"阵法 {formation .formation_id }.阵核[]")
            for value in sequence(
                raw.get("阵核"), f"阵法 {formation .formation_id }.阵核"
            )
        )
        if len(core_ids) != 2:
            raise JsonDataError(f"阵法阵核必须正好两条:{formation .formation_id }")
        grade = self._asset.grade(grade_name)
        row = self._grade_rows.get(grade.name)
        if row is None:
            raise JsonDataError(f"阵法品级不存在:{grade .name }")
        craft = int(number(row.get("炼制倍率"), "品级.炼制倍率"))
        cores = tuple(
            MaterialRequirement("灵矿", core_id, craft * count, grade.grade_id, exact_grade=True)
            for core_id in core_ids
        )
        fixed = self._fixed_costs[grade.name]
        supplements = tuple(
            MaterialRequirement(category, "", (fixed[category] - (2 * craft if category == "灵矿" else 0)) * count, "")
            for category in _CATEGORIES
            if fixed[category] > (2 * craft if category == "灵矿" else 0)
        )
        return cores + supplements

    def assess(
        self,
        identifier: str,
        grade: str,
        entries: tuple[AssetEntry, ...],
        investments: Mapping[str, int] | None = None,
        facility: CraftFacility | None = None,
        *, maximum_grade: str | None = None,
    ) -> FormationAssessment:
        self._require_initialized()
        formation = self._resolve_formation(identifier)
        grade_name = self._grade_name(grade)
        raw = self._raw_formations[formation.formation_id]
        if "阵核" not in raw or "基础" not in raw:
            raise FormationError(f"阵法缺少阵核或基础:{formation .formation_id }")
        return self._assess_core(
            formation, raw, grade_name, entries, investments, facility, maximum_grade
        )

    async def overview(self, game_user_id: str, page: int = 1) -> FormationOverview:
        normalized = request_text(game_user_id, "game_user_id", error=FormationError)
        if isinstance(page, bool) or not isinstance(page, int) or page < 1:
            raise FormationError("页码必须是正整数", reason="页码无效", player_text="页码必须是正整数.")
        environment = await self._environment(normalized)
        values = self.formations()
        window = page_window(len(values), page, self._page_limit)
        if page > window.page_count:
            raise FormationError(
                f"页码超出范围:1至{window.page_count }",
                reason="页码超限", player_text=f"页码超出范围:1 至 {window.page_count}.",
                limit=window.page_count,
            )
        selected = values[window.start : window.stop]
        return FormationOverview(
            normalized,
            environment.location_name,
            environment.facility,
            tuple(FormationEntry(value) for value in selected),
            window.current,
            window.page_count,
        )

    async def preview(
        self,
        game_user_id: str,
        identifier: str,
        grade: str,
        investments: Mapping[str, int] | None = None,
        *, environment: CraftEnvironment | None = None,
    ) -> FormationPreview:
        normalized = request_text(game_user_id, "game_user_id", error=FormationError)
        formation = self._resolve_formation(identifier)
        grade_name = self._grade_name(grade)
        environment = environment if environment is not None else await self._environment(normalized)
        entries = await material_entries(
            self._asset, normalized, categories=MATERIAL_CATEGORIES
        )
        value = self.assess(
            formation.formation_id,
            grade_name,
            entries,
            investments,
            environment.facility,
        )
        if self._grade_order(value.grade_name) > self._grade_order(
            self._town_max_grade_name
        ):
            raise FormationUnavailableError(
                f"城镇炼阵最高支持{self._town_max_grade_name}",
                reason="城镇品级限制",
                player_text=f"城镇炼阵最高支持{self._town_max_grade_name}.",
                name=self._town_max_grade_name,
            )
        request_expression = self._request_expression(
            value.formation.formation_id,
            self._grade_ids[value.grade_name],
            {item.category: item.required for item in value.requirements},
        )
        cost = (
            self._cost_rules.cost("炼阵", value.grade_name) if self._cost_rules else 0
        )
        return FormationPreview(
            normalized,
            environment.location_name,
            environment.facility,
            value.formation,
            value.grade_id,
            value.grade_name,
            request_expression,
            value.materials,
            value.requirements,
            value.capacity,
            value.impact,
            value.nodes,
            value.transmission,
            value.can_form
            and (await self._asset.spirit_stone_balance(normalized)) >= cost,
            value.core_names,
            value.supplement_multipliers,
            cost,
        )

    @replay_after_race()
    async def form(
        self,
        game_user_id: str,
        request_id: str,
        identifier: str,
        grade: str,
        investments: Mapping[str, int] | None = None,
    ) -> FormationResult:
        normalized = request_text(game_user_id, "game_user_id", error=FormationError)
        request = request_text(request_id, "request_id", error=FormationError)
        formation = self._resolve_formation(identifier)
        grade_name = self._grade_name(grade)
        request_spec = {"品级": grade_name, "追加投入": dict(investments) if investments else None}
        committed = await self._database.committed_transaction(normalized, request)
        if committed is not None:
            if (
                committed.receipt.business_type != "炼阵"
                or committed.payload.get("阵法编号") != formation.formation_id
                or committed.payload.get("请求") != request_spec
            ):
                raise FormationConflictError(
                    "请求编号已经用于其他操作",
                    reason="请求冲突",
                    player_text="此请求编号已用于其他操作,请重新发起炼制.",
                )
            return self._replayed_result(normalized, formation, committed.payload)
        environment = await self._environment(normalized)
        preview = await self.preview(
            normalized, formation.formation_id, grade_name, investments, environment=environment
        )
        if not preview.can_form:
            raise FormationMaterialError(
                "纳戒中的兽宝,灵矿,灵植或灵石不足以炼成该阵法"
            )
        adjustments = tuple(
            InventoryAdjustment(item.item_id, item.grade_id, -item.quantity)
            for item in preview.materials
        )
        actual = {item.category: item.required for item in preview.requirements}
        activation: FormationTreasure | None = None
        modifiers: dict[str, str] = {}
        treasure, treasure_guard = await self._innate_treasure.plan_active(normalized)
        treasure_effect = (treasure, treasure.effect) if treasure is not None and treasure.effect.node == "阵法成形" else None
        if treasure_effect is not None:
            treasure, effect = treasure_effect
            if effect.ability == "提高总势":
                ratio = float(effect.values["比例"])
                modifiers = {"总势倍率": str(1.0 + ratio)}
                activation = FormationTreasure(treasure.treasure_id, treasure.name, treasure.authority, ratio)
            elif effect.ability == "提高材料阵势":
                material = str(effect.values["材料"])
                ratio = float(effect.values["比例"])
                modifiers = {"材料": material, "材料倍率": str(1.0 + ratio)}
                activation = FormationTreasure(
                    treasure.treasure_id, treasure.name, treasure.authority, ratio, material,
                )
        try:
            inventory = await self._asset.plan_inventory_changes(
                normalized, adjustments
            )
            stones = await self._asset.plan_spirit_stone_change(
                normalized, -preview.spirit_stone_cost
            )
            reserve = await self._asset.plan_formation_reserve_acquisition(
                normalized,
                formation.formation_id,
                preview.grade_id,
                materials=(
                    {key: str(actual[key]) for key in _CATEGORIES}
                    if preview.grade_id == self._top_grade_id
                    else None
                ),
                treasure_id=activation.treasure_id if activation else "",
                modifiers=modifiers,
            )
            payload = {
                "地点": preview.location_name,
                "设施": facility_payload(preview.facility),
                "灵石消耗": preview.spirit_stone_cost,
                "阵法编号": formation.formation_id,
                "请求": request_spec,
                "品级": preview.grade_name,
                "审材面板": {
                    "承载": preview.capacity,
                    "冲击": preview.impact,
                    "节点": preview.nodes,
                    "传导": preview.transmission,
                    "阵核": list(preview.core_names),
                    "材料倍率": dict(preview.supplement_multipliers),
                },
                "阵藏条目": reserve.stack.state_key,
                "阵藏原数量": reserve.quantity_before,
                "阵藏现数量": reserve.quantity_after,
                "投入": {key: actual[key] for key in _CATEGORIES},
                "材料": [_material_payload(item) for item in preview.materials],
                "先天灵宝": _activation_payload(activation),
                "灵宝效果": modifiers,
            }
            receipt = await self._database.commit(
                TransactionCommand(
                    normalized,
                    request,
                    "炼阵",
                    inventory.operations + stones.operations + (reserve.operation,) + (treasure_guard, environment.location_guard),
                    payload,
                )
            )
        except StateConflictError as exc:
            raise FormationConflictError(
                "炼制所依赖的资产或位置已经变化,请重新审材", reason="状态变化", player_text="资产或位置已经变化,请重新审材.",
            ) from exc
        except IdempotencyConflictError as exc:
            raise FormationConflictError(
                "请求编号已经用于其他操作",
                reason="请求冲突",
                player_text="此请求编号已用于其他操作,请重新发起炼制.",
            ) from exc
        except (AssetStateError, InventoryChangeError) as exc:
            raise FormationMaterialError(str(exc)) from exc
        return FormationResult(
            preview,
            reserve.stack.state_key,
            reserve.quantity_before,
            reserve.quantity_after,
            receipt.replayed,
            activation,
        )

    @replay_after_race()
    async def arm(
        self, game_user_id: str, request_id: str, identifier: str
    ) -> FormationArmResult:
        normalized = request_text(game_user_id, "game_user_id", error=FormationError)
        request = request_text(request_id, "request_id", error=FormationError)
        identifier = request_text(identifier, "identifier", error=FormationError)
        def replay(committed):
            if (committed.receipt.business_type != "布阵"
                    or committed.payload.get("请求阵法") != identifier):
                raise FormationConflictError("请求编号已经用于不同操作")
            return FormationArmResult(self._prepared_from_payload(normalized, committed.payload), True)
        committed = await self._database.committed_transaction(normalized, request)
        if committed is not None:
            return replay(committed)
        existing = await self.prepared(normalized)
        reserve_key = await self._resolve_reserve_key(normalized, identifier)
        try:
            reserve = await self._asset.plan_formation_reserve_consumption(
                normalized, reserve_key
            )
            stack = reserve.stack
            # 换阵：旧待战阵法先回阵藏，再扣新阵法；同一件重复布阵直接视为已完成。
            if existing is not None and existing.reserve_key == reserve_key:
                return FormationArmResult(existing, False)
            operations = []
            if existing is not None:
                returned = await self._asset.plan_formation_reserve_acquisition(
                    normalized,
                    existing.formation_id,
                    existing.grade_id,
                    materials=dict(existing.materials),
                    treasure_id=existing.treasure_id,
                    modifiers=dict(existing.modifiers),
                )
                operations.append(returned.operation)
            materials = dict(stack.materials)
            value = {
                "阵藏条目": stack.state_key,
                "阵法编号": stack.formation_id,
                "品级": stack.grade_id,
                "投入": materials,
                "灵宝编号": stack.treasure_id,
                "灵宝效果": dict(stack.modifiers),
            }
            prepared = FormationPrepared(
                normalized,
                stack.state_key,
                stack.formation_id,
                stack.name,
                stack.grade_id,
                self._formation_grade_name(stack.grade_id),
                stack.materials,
                stack.treasure_id,
                stack.modifiers,
                1,
                self._treasure_name(stack.treasure_id),
            )
            payload = dict(value)
            payload["名称"] = stack.name
            payload["请求阵法"] = identifier
            operations.append(reserve.operation)
            operations.append(
                StateMutation(
                    normalized,
                    _PREPARED_STATE,
                    _PREPARED_KEY,
                    value,
                    existing.version if existing is not None else 0,
                )
            )
            receipt = await self._database.commit(
                TransactionCommand(
                    normalized,
                    request,
                    "布阵",
                    tuple(operations),
                    payload,
                )
            )
        except (StateConflictError, IdempotencyConflictError) as exc:
            committed = await self._database.committed_transaction(normalized, request)
            if committed is not None:
                return replay(committed)
            raise FormationConflictError("阵藏或待战阵法已经变化") from exc
        except AssetStateError as exc:
            raise FormationError(str(exc)) from exc
        return FormationArmResult(prepared, receipt.replayed)

    async def prepared(self, game_user_id: str) -> FormationPrepared | None:
        self._require_initialized()
        normalized = request_text(game_user_id, "game_user_id", error=FormationError)
        snapshot = await self._database.get(
            StateAddress(normalized, _PREPARED_STATE, _PREPARED_KEY)
        )
        if snapshot is None:
            return None
        value = require_mapping(snapshot.value, "待战阵法")
        formation_id = strict_text(value.get("阵法编号"), "待战阵法.阵法编号")
        formation = self._resolve_formation(formation_id)
        grade = self._asset.grade(strict_text(value.get("品级"), "待战阵法.品级"))
        materials = self._stored_materials(value.get("投入"), grade.grade_id)
        treasure_id, modifiers = _stored_treasure_effect(value)
        return FormationPrepared(
            normalized,
            strict_text(value.get("阵藏条目"), "待战阵法.阵藏条目"),
            formation_id,
            formation.name,
            grade.grade_id,
            self._formation_grade_name(grade.grade_id),
            materials,
            treasure_id,
            modifiers,
            snapshot.version,
            self._treasure_name(treasure_id),
        )

    async def snapshot(
        self, game_user_id: str, *, position: int = 0
    ) -> FormationSnapshot | None:
        """只读的待战快照：切磋用，不产生清除操作。"""

        prepared = await self.prepared(game_user_id)
        if prepared is None:
            return None
        profile = self.battle_profile(
            prepared.formation_id,
            prepared.grade_name,
            {key: int(value) for key, value in prepared.materials},
            modifiers=dict(prepared.modifiers),
            position=position,
        )
        return FormationSnapshot(prepared, profile)

    async def activation_plan(
        self, game_user_id: str, *, position: int = 0
    ) -> FormationActivationPlan | None:
        """为下一场正式战斗返回快照，并生成结算时清除待战状态的操作。"""

        snapshot = await self.snapshot(game_user_id, position=position)
        if snapshot is None:
            return None
        return FormationActivationPlan(
            snapshot.prepared,
            snapshot.profile,
            StateMutation(
                snapshot.prepared.game_user_id,
                _PREPARED_STATE,
                _PREPARED_KEY,
                None,
                snapshot.prepared.version,
            ),
        )

    def battle_profile(
        self,
        formation_id: str,
        grade: str,
        materials: Mapping[str, int | float] | None = None,
        *,
        modifiers: Mapping[str, str] | None = None,
        position: int = 0,
    ) -> FormationBattleProfile:
        """把稳定阵法引用解析成战斗核心可执行的不可变快照。"""

        self._require_initialized()
        formation = self._resolve_formation(formation_id)
        grade_name = self._grade_name(grade)
        raw = self._raw_formations[formation.formation_id]
        if "阵核" not in raw or "基础" not in raw:
            raise FormationError(f"阵法缺少阵核或基础:{formation .formation_id }")
        return self._battle_profile_core(
            formation, raw, grade_name, materials, position
        )

    def _material_multipliers(
        self,
        raw: Mapping[str, object],
        grade_name: str,
        totals: Mapping[str, int],
    ) -> dict[str, float]:
        """材料倍率：只按超出固定消耗的部分计，权重取自品级表。"""

        grade_row = self._grade_rows[grade_name]
        unit = float(
            number(
                grade_row.get("阵法材料当量"),
                f"品级.{grade_name }.阵法材料当量",
            )
        )
        baseline = float(number(raw.get("基准当量"), "阵法.基准当量"))
        if baseline <= 0:
            raise JsonDataError("阵法.基准当量必须大于 0")
        fixed = self._fixed_costs[grade_name]
        extra = {key: max(0, totals[key] - fixed[key]) for key in _CATEGORIES}
        return {key: 1.0 + extra[key] * unit / baseline for key in _CATEGORIES}

    def _battle_profile_core(
        self,
        formation: FormationDefinition,
        raw: Mapping[str, object],
        grade_name: str,
        materials: Mapping[str, int | float] | None,
        position: int,
    ) -> FormationBattleProfile:
        grade_row = self._grade_rows[grade_name]
        ability = float(number(grade_row.get("能力倍率"), "品级.能力倍率"))
        base = require_mapping(raw.get("基础"), "阵法.基础")
        actual = {key: 0 for key in _CATEGORIES}
        if materials:
            for key in _CATEGORIES:
                actual[key] = max(0, int(float(materials.get(key, 0))))
        multipliers = self._material_multipliers(raw, grade_name, actual)
        capacity = (
            float(number(base.get("承载"), "阵法.基础.承载"))
            * ability
            * multipliers["灵矿"]
        )
        impact = (
            float(number(base.get("冲击"), "阵法.基础.冲击"))
            * ability
            * multipliers["兽宝"]
        )
        nodes = max(
            1,
            int(
                float(number(base.get("节点"), "阵法.基础.节点"))
                * ability
                * multipliers["灵植"]
            ),
        )
        transmission = (
            float(number(base.get("传导"), "阵法.基础.传导"))
            * ability
            * multipliers["灵植"]
        )
        rotation = require_mapping(
            raw.get("轮转"), f"阵法 {formation.formation_id }.轮转"
        )
        abilities = rotation.get("能力") or ()
        if not isinstance(abilities, (list, tuple)):
            raise FormationError(f"阵法 {formation.formation_id }.轮转.能力必须是数组")
        return FormationBattleProfile(
            formation.formation_id,
            formation.name,
            grade_name,
            int(position),
            capacity,
            impact,
            nodes,
            transmission,
            tuple(abilities),
            rotation,
        )

    def node_rules(self) -> FormationNodeRules:
        """返回战斗核心执行阵法轮转所需的最小不可变契约。"""

        self._require_initialized()
        rules = require_mapping(self._rules.get("节点结算"), "阵法规则.节点结算")
        targets = require_mapping(rules.get("无敌方阵法"), "阵法规则.无敌方阵法")
        return FormationNodeRules(
            rules.get("敌方阵法优先") is True,
            strict_text(targets.get("目标数量字段"), "阵法规则.目标数量字段"),
            require_texts(targets.get("目标排序"), "阵法规则.目标排序"),
            strict_text(rules.get("冲击分配"), "阵法规则.冲击分配"),
            rules.get("目标不重复") is True,
            positive_int(rules.get("最少目标数"), "阵法规则.最少目标数"),
        )

    def _directed_grade(
        self,
        raw: Mapping[str, object],
        entries: tuple[AssetEntry, ...],
        fallback: str,
        maximum_grade: str | None = None,
    ) -> str:
        """选择两条阵核各自足量的最高共同品级，受地点上限约束。"""
        core_ids = tuple(str(value) for value in sequence(raw.get("阵核"), "阵法.阵核"))
        maximum = self._asset.grade(maximum_grade or self._town_max_grade_name)
        stock: dict[tuple[str, str], int] = {}
        for entry in entries:
            if entry.subcategory != "灵矿" or entry.content_id not in core_ids:
                continue
            if not str(entry.grade_id).strip():
                raise FormationError(f"阵核必须有品级:{entry.content_id}")
            self._asset.grade(entry.grade_id)
            key = (entry.content_id, entry.grade_id)
            stock[key] = stock.get(key, 0) + entry.quantity
        for grade in reversed(self._asset.grades()):
            if grade.order > maximum.order:
                continue
            count = int(number(self._grade_rows[grade.name].get("炼制倍率"), "品级.炼制倍率"))
            if all(stock.get((core_id, grade.grade_id), 0) >= count for core_id in core_ids):
                return grade.name
        # 无共同足量品级时只给出未满足的审材面板，不能靠普通辅材补阵核。
        requested = self._asset.grade(fallback)
        return requested.name if requested.order <= maximum.order else maximum.name

    def _assess_core(
        self,
        formation: FormationDefinition,
        raw: Mapping[str, object],
        grade_name: str,
        entries: tuple[AssetEntry, ...],
        investments: Mapping[str, int] | None,
        facility: CraftFacility | None = None,
        maximum_grade: str | None = None,
    ) -> FormationAssessment:
        """阵核版评估：固定品级按固定消耗，无上限品级在最低值之上无上限追加。"""

        grade_name = self._directed_grade(raw, entries, grade_name, maximum_grade)
        grade_id = self._grade_ids[grade_name]
        grade_row = self._grade_rows[grade_name]
        ability = float(number(grade_row.get("能力倍率"), "品级.能力倍率"))
        craft = int(number(grade_row.get("炼制倍率"), "品级.炼制倍率"))
        fixed = self._fixed_costs[grade_name]
        base = require_mapping(raw.get("基础"), "阵法.基础")
        core_ids = tuple(
            strict_text(value, "阵法.阵核[]")
            for value in sequence(raw.get("阵核"), "阵法.阵核")
        )
        if len(core_ids) != 2:
            raise FormationError("阵法阵核必须正好两条本地灵矿")

        total = dict(fixed)
        if investments:
            unknown = set(investments) - set(_CATEGORIES)
            if unknown:
                raise FormationError(
                    f"阵法辅材未知类别:{sorted (unknown )}",
                    reason="三相类别无效",
                    player_text="三相投入只接受兽宝,灵矿,灵植.",
                )
            values = {}
            for key in _CATEGORIES:
                value = investments.get(key, 0)
                if isinstance(value, bool) or not isinstance(value, int) or value < 0:
                    raise FormationError(
                        f"阵法辅材数量必须是非负整数:{key }",
                        reason="三相投入无效",
                        player_text="三相投入必须是非负整数.",
                    )
                values[key] = value
            if grade_name in self._fixed_grades:
                raise FormationError(
                    f"{','.join(self._fixed_grades)}按固定配方炼制,"
                    f"不能追加兽宝,灵矿,灵植三数;{self._unbounded_grade}才可追加",
                    reason="固定品级不能追加", player_text=fixed_grade_text(self._unbounded_grade, self._fixed_grades), name=self._unbounded_grade,
                    grades=self._fixed_grades,
                )
            short = [key for key in _CATEGORIES if values[key] < fixed[key]]
            if short:
                minimum = "、".join(f"{key }{fixed [key ]}" for key in _CATEGORIES)
                raise FormationError(
                    f"{self._top_grade_name}三相投入不得低于最低消耗:{minimum }",
                    reason="三相低于最低消耗",
                    player_text=f"{grade_name}三相投入不得低于最低消耗:" + ", ".join(f"{key} {fixed[key]}" for key in _CATEGORIES) + ".",
                    name=grade_name,
                    minimum=tuple((key, fixed[key]) for key in _CATEGORIES),
                )
            total = values

        requirements = {key: 0 for key in _CATEGORIES}
        remaining = {id(entry): entry.quantity for entry in entries}
        materials: list[FormationMaterial] = []
        selected = {key: 0 for key in _CATEGORIES}

        def take(entry: AssetEntry, quantity: int) -> None:
            nonlocal remaining
            amount = min(quantity, remaining[id(entry)])
            if amount <= 0:
                return
            remaining[id(entry)] -= amount
            selected[entry.subcategory] += amount
            materials.append(
                FormationMaterial(
                    entry.subcategory,
                    entry.content_id,
                    entry.name,
                    entry.grade_id,
                    entry.grade_name,
                    amount,
                )
            )

        core_count = 2 * craft
        paid_total = dict(total)
        if facility is not None:
            for key in _CATEGORIES:
                paid_total[key] = material_quantity(
                    total[key], facility.material_saving_bp
                )
            paid_total["灵矿"] = max(core_count, paid_total["灵矿"])
        cores_satisfied = True
        for core_id in core_ids:
            requirements["灵矿"] += craft
            candidates = sorted(
                (
                    entry
                    for entry in entries
                    if entry.subcategory == "灵矿"
                    and entry.content_id == core_id
                    and entry.grade_id == grade_id
                ),
                key=lambda entry: entry.content_id,
            )
            need = craft
            for entry in candidates:
                if need <= 0:
                    break
                before = selected["灵矿"]
                take(entry, need)
                need -= selected["灵矿"] - before
            if need > 0:
                cores_satisfied = False

        for category in _CATEGORIES:
            need = paid_total[category] - (core_count if category == "灵矿" else 0)
            if need < 0:
                raise FormationError(f"固定消耗的{category }不足以容纳阵核")
            requirements[category] += need
            candidates = sorted(
                (entry for entry in entries if entry.subcategory == category),
                key=lambda entry: (
                    self._asset.grade(entry.grade_id).order,
                    entry.content_id,
                ),
            )
            for entry in candidates:
                if need <= 0:
                    break
                before = selected[category]
                take(entry, need)
                need -= selected[category] - before

        multipliers = self._material_multipliers(raw, grade_name, total)

        capacity = (
            float(number(base.get("承载"), "阵法.基础.承载"))
            * ability
            * multipliers["灵矿"]
        )
        impact = (
            float(number(base.get("冲击"), "阵法.基础.冲击"))
            * ability
            * multipliers["兽宝"]
        )
        nodes = max(
            1,
            int(
                float(number(base.get("节点"), "阵法.基础.节点"))
                * ability
                * multipliers["灵植"]
            ),
        )
        transmission = (
            float(number(base.get("传导"), "阵法.基础.传导"))
            * ability
            * multipliers["灵植"]
        )
        can_form = cores_satisfied and all(selected[key] >= requirements[key] for key in _CATEGORIES)
        core_names = tuple(
            next(
                (entry.name for entry in entries if entry.content_id == core_id),
                core_id,
            )
            for core_id in core_ids
        )
        return FormationAssessment(
            formation,
            grade_id,
            grade_name,
            tuple(materials),
            tuple(
                FormationRequirement(key, requirements[key], selected[key])
                for key in _CATEGORIES
            ),
            capacity,
            impact,
            nodes,
            transmission,
            can_form,
            core_names,
            tuple((key, multipliers[key]) for key in _CATEGORIES),
        )

    async def _environment(self, game_user_id: str) -> CraftEnvironment:
        self._require_initialized()
        return await current_environment(
            self._location, self._world, game_user_id, "炼阵"
        )

    async def _resolve_reserve_key(self, game_user_id: str, identifier: str) -> str:
        query = request_text(identifier, "阵藏条目", error=FormationError)
        snapshot = await self._asset.snapshot(game_user_id)
        entries = tuple(entry for entry in snapshot.entries if entry.category == "阵藏")
        # 候选动作携带完整条目键；名称查询走下方筛选。
        direct = next((entry for entry in entries if entry.instance_key == query), None)
        if direct is not None:
            return direct.instance_key
        try:
            ref = parse_item_ref(query)
        except ItemRefError as exc:
            raise FormationError("阵藏条目必须使用统一语法") from exc
        name_part, grade_word, treasure_word = ref.item, ref.grade, ref.treasure
        matches = []
        for entry in entries:
            if entry.name != name_part and entry.content_id != name_part:
                continue
            if grade_word or treasure_word:
                treasure_name = self._treasure_name(getattr(entry, "treasure_id", ""))
                # 品级有短名（黄）与长名（黄品）两种写法，玩家写哪个都认；
                # 比对用双向前缀，免得「黄品」被「黄」挡住。
                if grade_word:
                    grades = {
                        self._formation_grade_name(entry.grade_id),
                        str(getattr(entry, "grade_name", "") or ""),
                    }
                    if not any(
                        word
                        and (word.startswith(grade_word) or grade_word.startswith(word))
                        for word in grades
                    ):
                        continue
                if treasure_word and not (
                    treasure_name
                    and (
                        treasure_name.startswith(treasure_word)
                        or treasure_word.startswith(treasure_name)
                    )
                ):
                    continue
            if ref.extra and parse_item_ref(entry.instance_key).extra != ref.extra:
                continue
            matches.append(entry)
        if not matches:
            raise FormationError("阵藏里没有[" + name_part + "]这座阵法.")
        if len(matches) > 1:
            # 交给命令层铺「选择卡」：显示名带投入（玩家一眼看出差别），中项是命令尾串，
            # 命令词由各命令自己拼。
            raise FormationChoiceError(
                "阵藏里有多条[" + name_part + "],请点一条:",
                tuple(
                    _candidate(
                        entry,
                        (
                            self._treasure_name(entry.treasure_id)
                            if getattr(entry, "treasure_id", "")
                            else ""
                        ),
                        self._formation_grade_name(entry.grade_id),
                    )
                    for entry in matches
                ),
            )
        return matches[0].instance_key

    def _treasure_name(self, treasure_id: str) -> str:
        """先天灵宝的名字（给玩家看的那份）；没有就返回空串。"""
        identifier = str(treasure_id or "").strip()
        if not identifier:
            return ""
        try:
            return self._innate_treasure.resolve(identifier).name
        except (InnateTreasureError, KeyError, JsonDataError):
            return identifier

    def _resolve_formation(self, identifier: str) -> FormationDefinition:
        self._require_initialized()
        query = str(identifier or "").strip()
        value = self._formations.get(query)
        if value is None:
            value = self._formations.get(self._formation_by_name.get(query, ""))
        if value is None:
            raise FormationError(
                f"未找到唯一阵法:{query or '<空>'}",
                reason="阵法找不到",
                player_text="没有找到唯一的阵法" + (f"[{query}]" if query else "") + ",请核对名称或编号.",
                name=query,
            )
        return value

    def _load_fixed_costs(self) -> dict[str, Mapping[str, int]]:
        """最低品级基准固定消耗；其余品级按 品级.炼制倍率 放大。"""

        raw = require_mapping(self._rules.get("固定消耗"), "阵法规则.固定消耗")
        unknown = set(raw) - set(_CATEGORIES)
        if unknown:
            raise JsonDataError(f"阵法固定消耗 有未登记类别:{sorted (unknown )}")
        base = {
            key: nonnegative_int(raw.get(key), f"阵法规则.固定消耗.{key }")
            for key in _CATEGORIES
        }
        result: dict[str, Mapping[str, int]] = {}
        for grade_name in self._grades:
            craft = int(
                number(
                    self._grade_rows[grade_name].get("炼制倍率"),
                    "品级.炼制倍率",
                )
            )
            counts = {key: base[key] * craft for key in _CATEGORIES}
            if counts["灵矿"] < 2 * craft:
                raise JsonDataError(f"阵法固定消耗.灵矿 不得少于阵核 {2 *craft } 份")
            result[grade_name] = MappingProxyType(counts)
        return result

    def _validate_static_rules(self) -> None:
        for formation_id, raw in self._raw_formations.items():
            if "阵核" in raw:
                core_ids = sequence(raw.get("阵核"), f"阵法 {formation_id }.阵核")
                if len(core_ids) != 2:
                    raise JsonDataError(f"阵法阵核必须正好两条:{formation_id }")
                base = require_mapping(raw.get("基础"), f"阵法 {formation_id }.基础")
                for key in ("承载", "冲击", "节点", "传导"):
                    number(base.get(key), f"阵法 {formation_id }.基础.{key }")
                if base["传导"] <= 0:
                    raise JsonDataError(f"阵法传导必须大于零:{formation_id }")
                rotation = require_mapping(
                    raw.get("轮转"), f"阵法 {formation_id }.轮转"
                )
                abilities = rotation.get("能力") or ()
                if not isinstance(abilities, (list, tuple)):
                    raise JsonDataError(f"阵法 {formation_id }.轮转.能力必须是数组")
                description_rule = require_mapping(
                    self._rules.get("说明规则"), "阵法规则.说明规则"
                )
                separator = str(description_rule.get("分隔") or "")
                if not separator:
                    raise JsonDataError("说明规则.分隔不能为空")
                paragraphs = str(raw.get("说明") or "").split(separator)
                if len(paragraphs) != int(
                    number(description_rule.get("段数"), "说明规则.段数")
                ):
                    raise JsonDataError(f"阵法说明段数与规则不一致:{formation_id }")
                for token in sequence(
                    description_rule.get("首段关键词"), "说明规则.首段关键词"
                ):
                    if strict_text(token, "说明规则.首段关键词[]") not in paragraphs[0]:
                        raise JsonDataError(
                            f"阵法说明首段缺少[{token }]:{formation_id }"
                        )
                for token in sequence(
                    description_rule.get("次段关键词"), "说明规则.次段关键词"
                ):
                    if strict_text(token, "说明规则.次段关键词[]") not in paragraphs[1]:
                        raise JsonDataError(
                            f"阵法说明次段缺少[{token }]:{formation_id }"
                        )
                continue
            grades = tuple(
                strict_text(
                    require_mapping(item, "阵法.品级[]").get("品级"), "阵法.品级"
                )
                for item in sequence(raw.get("品级"), f"阵法 {formation_id }.品级")
            )
            if grades != self._grades:
                raise JsonDataError(f"阵法品级不完整或顺序错误:{formation_id }")
        fixed_grades = tuple(
            name for name in self._grades if name != self._unbounded_grade
        )
        if self._fixed_grades != fixed_grades:
            raise JsonDataError(f"阵法固定品级必须为{','.join(fixed_grades)}")
        if self._unbounded_grade != self._top_grade_name:
            raise JsonDataError(f"阵法无上限品级必须为{self._top_grade_name}")
        if set(self._fixed_grades) | {self._unbounded_grade} != set(self._grades):
            raise JsonDataError(
                f"阵法固定品级与无上限品级必须覆盖{len(self._grades)}个品级"
            )

    def _replayed_result(
        self,
        game_user_id: str,
        formation: FormationDefinition,
        payload: Mapping[str, object],
    ) -> FormationResult:
        try:
            location_name = payload_text(payload.get("地点"), "炼阵事务.地点")
            facility = facility_from_payload(payload.get("设施"), "炼阵事务.设施")
            stone_cost = payload_nonnegative_int(
                payload.get("灵石消耗"), "炼阵事务.灵石消耗"
            )
            grade_name = self._grade_name(
                payload_text(payload.get("品级"), "炼阵事务.品级")
            )
            actual = {
                key: payload_positive_int(value, f"炼阵事务.投入.{key }")
                for key, value in require_mapping(
                    payload.get("投入"), "炼阵事务.投入"
                ).items()
            }
            materials = _payload_materials(payload.get("材料"), self._asset, self._data)
            reserve_key = payload_text(payload.get("阵藏条目"), "炼阵事务.阵藏条目")
            before = payload_nonnegative_int(
                payload.get("阵藏原数量"), "炼阵事务.阵藏原数量"
            )
            after = payload_positive_int(
                payload.get("阵藏现数量"), "炼阵事务.阵藏现数量"
            )
            activation = _payload_activation(payload.get("先天灵宝"))
            effects = require_mapping(payload.get("灵宝效果"), "炼阵事务.灵宝效果")
            for key, value in effects.items():
                payload_text(value, f"炼阵事务.灵宝效果.{key}")
        except (KeyError, TypeError, ValueError) as exc:
            raise FormationConflictError("已提交炼阵事务无法还原") from exc
        try:
            panel = require_mapping(payload.get("审材面板"), "炼阵事务.审材面板")
            capacity = float(number(panel.get("承载"), "炼阵事务.承载"))
            impact = float(number(panel.get("冲击"), "炼阵事务.冲击"))
            nodes = payload_positive_int(panel.get("节点"), "炼阵事务.节点")
            transmission = float(number(panel.get("传导"), "炼阵事务.传导"))
            core_names = tuple(payload_text(value, "炼阵事务.阵核") for value in sequence(panel.get("阵核"), "炼阵事务.阵核"))
            multipliers = require_mapping(panel.get("材料倍率"), "炼阵事务.材料倍率")
            supplement_multipliers = tuple(
                (key, float(number(multipliers[key], "炼阵事务.材料倍率")))
                for key in _CATEGORIES
            )
        except (KeyError, TypeError, ValueError) as exc:
            raise FormationConflictError("已提交炼阵事务无法还原") from exc
        grade = self._asset.grade(self._grade_ids[grade_name])
        preview = FormationPreview(
            game_user_id,
            location_name,
            facility,
            formation,
            grade.grade_id,
            grade_name,
            self._request_expression(formation.formation_id, grade.grade_id, actual),
            materials,
            tuple(
                FormationRequirement(key, actual[key], actual[key])
                for key in _CATEGORIES
            ),
            capacity,
            impact,
            nodes,
            transmission,
            True,
            core_names,
            supplement_multipliers,
            stone_cost,
        )
        return FormationResult(preview, reserve_key, before, after, True, activation)

    def _prepared_from_payload(
        self, game_user_id: str, payload: Mapping[str, object]
    ) -> FormationPrepared:
        formation_id = payload_text(payload.get("阵法编号"), "布阵事务.阵法编号")
        formation = self._resolve_formation(formation_id)
        grade = self._asset.grade(payload_text(payload.get("品级"), "布阵事务.品级"))
        treasure_id, modifiers = _stored_treasure_effect(payload)
        return FormationPrepared(
            game_user_id,
            payload_text(payload.get("阵藏条目"), "布阵事务.阵藏条目"),
            formation_id,
            formation.name,
            grade.grade_id,
            self._formation_grade_name(grade.grade_id),
            self._stored_materials(payload.get("投入"), grade.grade_id),
            treasure_id,
            modifiers,
            1,
            self._treasure_name(treasure_id),
        )

    def _grade_name(self, value: object) -> str:
        """品级名只允许正式全名。"""

        text = str(value or "").strip()
        if text in self._grades:
            return text
        raise FormationError(
            f"阵法品级必须是{','.join(self._grades )}",
            reason="品级无效", player_text=f"阵法品级必须是 {', '.join(self._grades)}.", grades=tuple(self._grades),
        )

    def _grade_order(self, value: str) -> int:
        key = str(value or "").strip()
        try:
            return self._grade_orders[key]
        except KeyError as exc:
            raise JsonDataError(f"未知阵法品级:{value }") from exc

    def _formation_grade_name(self, grade_id: str) -> str:
        try:
            return self._grade_names_by_id[grade_id]
        except KeyError as exc:
            raise FormationError(f"未知阵法品级编号:{grade_id }") from exc

    def _request_expression(
        self, formation_id: str, grade_id: str, materials: Mapping[str, object]
    ) -> str:
        """炼阵请求的表达式：**统一形式**（品级＋阵法编号[灵宝]{投入}），与存档键同一套写法。

        无上限品级的实际投入写入扩展位，请求表达式与阵藏键使用相同身份。
        """

        extra = tuple(
            (str(name), str(amount)) for name, amount in sorted(materials.items())
        )
        return format_item_ref(
            ItemRef(
                item=formation_id,
                grade=grade_id,
                extra=extra if grade_id == self._top_grade_id else (),
            )
        )

    def _stored_materials(
        self, value: object, grade_id: str
    ) -> tuple[tuple[str, str], ...]:
        if grade_id != self._top_grade_id:
            return ()
        raw = require_mapping(value, "待战阵法.投入")
        if set(raw) != set(_CATEGORIES):
            raise FormationError(f"{self._top_grade_name}待战阵法投入不完整")
        return tuple(
            (key, _decimal_text(raw.get(key), f"待战阵法.投入.{key }"))
            for key in _CATEGORIES
        )

    def _require_initialized(self) -> None:
        if not self._initialized:
            raise RuntimeError("阵法核心微服务尚未初始化")


def _materials_hint(entry: object) -> str:
    """候选提示里补出无上限品级的**投入**，否则「同名字、同品级、同灵宝、投入不同」的几件分不出。

    条目契约只暴露 `material_total`、不暴露投入明细，而明细就写在条目键的扩展位里
    （`05430001{兽宝=1944,灵矿=5832,灵植=3888}`），所以直接从键里截它。
    """

    key = str(getattr(entry, "instance_key", "") or "")
    if "{" not in key or not key.endswith("}"):
        return ""
    return key[key.index("{") :]


def _candidate(entry: object, treasure: str, grade_name: str) -> FormationCandidate:
    """把一条阵藏条目做成候选：显示名带投入，两种命令语法各自的尾串都备好。"""

    suffix = ("[" + treasure + "]") if treasure else ""
    return FormationCandidate(
        label=grade_name + entry.name + suffix + _materials_hint(entry),
        tail=grade_name + entry.name + suffix + _materials_tail(entry),
        detail=_materials_hint(entry).strip("{}") or "无投入",
        hall_tail=entry.name + " " + grade_name + _materials_tail(entry),
        key_tail=str(getattr(entry, "instance_key", "") or ""),
    )


def _materials_tail(entry: object) -> str:
    """候选命令的**投入尾串**：按 兽宝 灵矿 灵植 固定顺序给三个数（空格分隔），与手打写法一致。

    条目键里的扩展位已按名称字典序规范化，这里只取三项、按规定顺序排。
    """

    key = str(getattr(entry, "instance_key", "") or "")
    if "{" not in key or not key.endswith("}"):
        return ""
    pairs = dict(
        piece.split("=", 1)
        for piece in key[key.index("{") + 1 : -1].split(",")
        if "=" in piece
    )
    if not all(name in pairs for name in MATERIAL_CATEGORIES):
        return ""
    return " " + " ".join(pairs[name] for name in MATERIAL_CATEGORIES)


def _material_payload(value: FormationMaterial) -> dict[str, object]:
    return {
        "类别": value.category,
        "编号": value.item_id,
        "品级": value.grade_id,
        "数量": value.quantity,
    }


def _activation_payload(value: FormationTreasure | None) -> dict[str, object] | None:
    if value is None:
        return None
    payload = {
        "编号": value.treasure_id,
        "名称": value.name,
        "权柄": value.authority,
        "增幅比例": value.ratio,
    }
    if value.material:
        payload["材料"] = value.material
    return payload


def _payload_activation(value: object) -> FormationTreasure | None:
    if value is None:
        return None
    raw = require_mapping(value, "炼阵事务.先天灵宝", error=ValueError)
    identity = (
        payload_text(raw.get("编号"), "炼阵事务.先天灵宝.编号"),
        payload_text(raw.get("名称"), "炼阵事务.先天灵宝.名称"),
        payload_text(raw.get("权柄"), "炼阵事务.先天灵宝.权柄"),
    )
    if "增幅比例" not in raw:
        return FormationTreasure(*identity, historical_summary=payload_text(
            raw.get("结果"), "炼阵事务.先天灵宝.结果",
        ))
    ratio = float(number(raw["增幅比例"], "炼阵事务.先天灵宝.增幅比例", error=ValueError))
    if ratio < 0:
        raise ValueError("炼阵事务.先天灵宝.增幅比例不能小于零")
    material = payload_text(raw["材料"], "炼阵事务.先天灵宝.材料") if "材料" in raw else ""
    return FormationTreasure(*identity, ratio, material)


def _stored_treasure_effect(
    value: Mapping[str, object],
) -> tuple[str, tuple[tuple[str, str], ...]]:
    treasure_id = str(value.get("灵宝编号") or "").strip()
    modifiers = tuple(
        sorted(
            (
                payload_text(key, "阵法灵宝效果.字段"),
                payload_text(raw, f"阵法灵宝效果.{key }"),
            )
            for key, raw in require_mapping(
                value.get("灵宝效果"), "阵法灵宝效果"
            ).items()
        )
    )
    if bool(treasure_id) != bool(modifiers):
        raise FormationError("阵法灵宝编号和效果不完整")
    return treasure_id, modifiers


def _payload_materials(
    value: object, asset: AssetService, data: JsonDataService
) -> tuple[FormationMaterial, ...]:
    result: list[FormationMaterial] = []
    for raw in sequence(value, "炼阵事务.材料"):
        row = require_mapping(raw, "炼阵事务.材料[]")
        item_id = payload_text(row.get("编号"), "炼阵事务.材料.编号")
        grade = asset.grade(payload_text(row.get("品级"), "炼阵事务.材料.品级"))
        result.append(
            FormationMaterial(
                payload_text(row.get("类别"), "炼阵事务.材料.类别"),
                item_id,
                entity_name(data, item_id),
                grade.grade_id,
                grade.name,
                payload_positive_int(row.get("数量"), "炼阵事务.材料.数量"),
            )
        )
    return tuple(result)


def _decimal_text(value: object, label: str) -> str:
    text = str(value or "").strip()
    try:
        decimal = Decimal(text)
    except InvalidOperation as exc:
        raise FormationError(f"{label }必须是十进制数") from exc
    if not decimal.is_finite() or decimal <= 0:
        raise FormationError(f"{label }必须大于0")
    return format(decimal, "f")


__all__ = ["FormationService"]
