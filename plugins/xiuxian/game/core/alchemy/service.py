"""解释炼药 JSON，并原子完成药材消耗与成丹产出。

双份设定：本注释 + 文档/设计/物品体系.md。
丹药自己写材料，核心按材料扣纳戒并算品级。
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from math import ceil
from types import MappingProxyType

from plugins.xiuxian.game.core.database import replay_after_race
from plugins.xiuxian.game.core.asset import (
    AssetEntry,
    AssetService,
    AssetStateError,
    InventoryAdjustment,
    InventoryChangeError,
)
from plugins.xiuxian.game.core.pagination import page_window
from plugins.xiuxian.game.core.crafting import (
    CraftCostRules,
    CraftEnvironment,
    current_environment,
    entity_name,
    facility_from_payload,
    facility_payload,
    item_ids,
    material_candidates,
    material_entries,
    material_quantity,
    take_materials,
    payload_nonnegative_int,
    payload_positive_int,
    payload_text,
    plan_craft_cost,
    request_text,
)
from plugins.xiuxian.game.core.world import CraftFacility
from plugins.xiuxian.game.core.data import (
    ContractSet,
    JsonDataError,
    JsonDataService,
    number_prefixes,
    require_mapping,
    positive_int,
)
from plugins.xiuxian.game.core.database import (
    DatabaseService,
    IdempotencyConflictError,
    StateConflictError,
    TransactionCommand,
)
from plugins.xiuxian.game.core.innate_treasure import (
    InnateTreasureService,
)
from plugins.xiuxian.game.core.item_catalog import MATERIAL_CATEGORIES
from plugins.xiuxian.game.core.location import LocationService
from plugins.xiuxian.game.core.world import WorldService
from plugins.xiuxian.game.core.data import sequence, strict_text
from plugins.xiuxian.game.core.promotion import MaterialRequirement

from .contracts import (
    AlchemyAssessment,
    AlchemyConflictError,
    AlchemyError,
    AlchemyMaterial,
    AlchemyMaterialError,
    AlchemyMissingMaterial,
    AlchemyOverview,
    AlchemyPreview,
    AlchemyRecipe,
    AlchemyRecipeEntry,
    AlchemyRecipeList,
    AlchemyResult,
    AlchemyTreasure,
    AlchemyStatus,
)


class AlchemyService:
    """炼药内容、选材、品级与炼制事务的唯一解释入口。"""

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
        self._recipes: Mapping[str, AlchemyRecipe] = MappingProxyType({})
        self._recipe_by_name: Mapping[str, str] = MappingProxyType({})
        self._recipe_by_medicine: Mapping[str, str] = MappingProxyType({})
        self._categories: tuple[str, ...] = ()
        self._category_by_prefix: dict[str, str] = {}
        self._cost_rules: CraftCostRules | None = None
        self._beast_ids: frozenset[str] = frozenset()
        self._town_max_grade_id = ""
        self._page_limit = 0

    def initialize(self) -> AlchemyStatus:
        if self._initialized:
            raise RuntimeError("炼丹核心微服务已经初始化")
        for ready, label in (
            (self._data.status().loaded, "JSON 数据微服务"),
            (self._database.status().initialized, "核心数据库"),
            (self._asset.status().initialized, "玩家资产核心"),
            (self._world.status().initialized, "世界核心"),
            (self._location.status().initialized, "位置核心"),
            (self._innate_treasure.status().initialized, "先天灵宝核心"),
        ):
            if not ready:
                raise RuntimeError(f"{label }必须先于炼丹核心启动")
        rules = self._data.dataset("炼药规则")
        dan_rule = require_mapping(rules.get("丹则"), "炼药规则.丹则")
        self._town_max_grade_id = self._asset.threshold_grade(
            require_mapping(dan_rule.get("成丹"), "丹则.成丹").get("城镇最高品级"),
            "丹则.成丹.城镇最高品级",
        ).grade_id
        # 成丹品级按「最低余量进阶」算（算法本身写在下面几处计算里）。声明在数据里，
        # 这里读死，免得数据说一套、实现做另一套。
        grade_rule = require_mapping(
            require_mapping(dan_rule.get("成丹"), "丹则.成丹").get("品级"),
            "丹则.成丹.品级",
        )
        if grade_rule.get("算法") != "最低余量进阶":
            raise JsonDataError("成丹品级算法必须是[最低余量进阶]")
        prefixes = number_prefixes(self._data, "丹药")
        self._category_by_prefix = {row.prefix: row.subject for row in prefixes}
        self._categories = tuple(row.subject for row in prefixes)
        self._beast_ids = frozenset(item_ids(self._data, "兽宝"))
        self._recipes = MappingProxyType(self._load_recipes())
        self._recipe_by_name = MappingProxyType(
            {recipe.name: recipe_id for recipe_id, recipe in self._recipes.items()}
        )
        self._recipe_by_medicine = MappingProxyType(
            {
                value: recipe_id
                for recipe_id, recipe in self._recipes.items()
                for value in (recipe.medicine_id, recipe.medicine_name)
            }
        )
        self._cost_rules = CraftCostRules(self._data)
        self._page_limit = self._data.page_limit()
        self._validate_static_rules(rules)
        self._initialized = True
        return self.status()

    def status(self) -> AlchemyStatus:
        return AlchemyStatus(
            self._initialized,
            len(self._recipes),
            len({recipe.medicine_id for recipe in self._recipes.values()}),
            self._world.facility_count(),
            len(self._beast_ids),
        )

    def categories(self) -> tuple[str, ...]:
        """丹药分类：成员与顺序取自编号前缀表的 `类别`/`展示顺序`。"""

        self._require_initialized()
        return self._categories

    def recipe(self, identifier: str) -> AlchemyRecipe:
        """按编号或名称读取正式丹方。"""
        return self._resolve_recipe(identifier)

    def requirements(
        self, identifier: str, quantity: int = 1
    ) -> tuple[MaterialRequirement, ...]:
        """把一颗丹药的材料表按数量展开成升品要求。"""

        self._require_initialized()
        count = positive_int(quantity, "炼制数量")
        recipe = self._resolve_recipe(identifier)
        result: list[MaterialRequirement] = []
        for raw in recipe.materials:
            category = strict_text(raw.get("类别"), f"{recipe .name }.材料.类别")
            item_id = str(raw.get("编号") or "")
            need = positive_int(raw.get("数量"), f"{recipe .name }.材料.数量") * count
            minimum = (
                None
                if item_id
                else self._asset.minimum_grade(
                    raw.get("最低品级"), f"{recipe .name }.材料.最低品级"
                )
            )
            result.append(
                MaterialRequirement(
                    category,
                    item_id,
                    need,
                    minimum.grade_id if minimum is not None else "",
                )
            )
        return tuple(result)

    def recipes(self, category: str) -> tuple[AlchemyRecipe, ...]:
        self._require_initialized()
        normalized = str(category or "").strip()
        if normalized not in self._categories:
            raise AlchemyError(f"未知丹药分类:{normalized or '<空>'}")
        return tuple(
            sorted(
                (
                    recipe
                    for recipe in self._recipes.values()
                    if recipe.category == normalized
                ),
                key=lambda value: value.recipe_id,
            )
        )

    def assess(
        self,
        identifier: str,
        entries: tuple[AssetEntry, ...],
        grade_name: str = "黄品",
        facility: CraftFacility | None = None,
        quantity: int = 1,
        *, maximum_grade: str | None = None,
    ) -> AlchemyAssessment:
        self._require_initialized()
        recipe = self._resolve_recipe(identifier)
        return self._assess_materials(recipe, entries, grade_name, facility, quantity, maximum_grade)

    async def overview(self, game_user_id: str) -> AlchemyOverview:
        normalized = request_text(game_user_id, "game_user_id", error=AlchemyError)
        environment = await self._environment(normalized)
        return AlchemyOverview(
            normalized,
            environment.location_name,
            environment.facility,
            tuple(
                (
                    category,
                    sum(
                        recipe.category == category for recipe in self._recipes.values()
                    ),
                )
                for category in self._categories
            ),
        )

    async def list_recipes(
        self, game_user_id: str, category: str, page: int = 1
    ) -> AlchemyRecipeList:
        normalized = request_text(game_user_id, "game_user_id", error=AlchemyError)
        normalized_category = str(category or "").strip()
        if normalized_category not in self._categories:
            raise AlchemyError(
                f"未知丹药分类:{normalized_category or '<空>'}",
                reason="类别无效",
                player_text="不支持该丹药类别.",
            )
        if isinstance(page, bool) or not isinstance(page, int) or page < 1:
            raise AlchemyError("页码必须是正整数", reason="页码无效", player_text="页码必须是正整数.")
        environment = await self._environment(normalized)
        recipes = tuple(
            sorted(
                (
                    recipe
                    for recipe in self._recipes.values()
                    if recipe.category == normalized_category
                ),
                key=lambda value: value.recipe_id,
            )
        )
        window = page_window(len(recipes), page, self._page_limit)
        if page > window.page_count:
            raise AlchemyError(
                f"页码超出范围:1至{window.page_count }",
                reason="页码超限", player_text=f"页码超出范围:1 至 {window.page_count}.",
                limit=window.page_count,
            )
        selected = recipes[window.start : window.stop]
        return AlchemyRecipeList(
            normalized,
            environment.location_name,
            environment.facility,
            normalized_category,
            tuple(AlchemyRecipeEntry(recipe, False, 0) for recipe in selected),
            window.current,
            window.page_count,
        )

    async def preview(
        self,
        game_user_id: str,
        identifier: str,
        grade_name: str = "黄品",
        quantity: int = 1,
        *, environment: CraftEnvironment | None = None,
    ) -> AlchemyPreview:
        normalized = request_text(game_user_id, "game_user_id", error=AlchemyError)
        count = positive_int(quantity, "炼制数量")
        recipe = self._resolve_recipe(identifier)
        environment = environment if environment is not None else await self._environment(normalized)
        entries = await material_entries(
            self._asset, normalized, categories=MATERIAL_CATEGORIES
        )
        stones = await self._asset.spirit_stone_balance(normalized)
        return self._build_preview(
            normalized,
            environment,
            recipe,
            entries,
            grade_name,
            quantity=count,
            stones=stones,
        )

    @replay_after_race()
    async def refine(
        self,
        game_user_id: str,
        request_id: str,
        identifier: str,
        grade_name: str = "黄品",
        quantity: int = 1,
    ) -> AlchemyResult:
        normalized = request_text(game_user_id, "game_user_id", error=AlchemyError)
        request = request_text(request_id, "request_id", error=AlchemyError)
        if isinstance(quantity, bool) or not isinstance(quantity, int) or quantity < 1:
            raise AlchemyError("炼制数量必须是正整数", reason="数量无效", player_text="炼制数量必须是正整数.")
        recipe = self._resolve_recipe(identifier)
        requested_grade = "" if recipe.no_grade else self._asset.grade(grade_name).grade_id
        committed = await self._database.committed_transaction(normalized, request)
        if committed is not None:
            if (
                committed.receipt.business_type != "炼丹"
                or committed.payload.get("丹药编号") != recipe.recipe_id
                or committed.payload.get("炼丹数量") != quantity
                or committed.payload.get("请求品级") != requested_grade
            ):
                raise AlchemyConflictError(
                    "请求编号已经用于其他操作",
                    reason="请求冲突",
                    player_text="此请求编号已用于其他操作,请重新发起炼制.",
                )
            return self._replayed_result(normalized, recipe, committed.payload)
        environment = await self._environment(normalized)
        preview = await self.preview(
            normalized, recipe.recipe_id, grade_name, quantity, environment=environment
        )
        if not preview.can_refine:
            raise AlchemyMaterialError("纳戒中的兽宝,灵植或灵石不足以炼成该丹药")
        materials = preview.materials
        adjustments = [
            InventoryAdjustment(item.item_id, item.grade_id, -item.quantity)
            for item in materials
        ]
        activation: AlchemyTreasure | None = None
        output_quantity = quantity
        treasure, treasure_guard = await self._innate_treasure.plan_active(normalized)
        treasure_effect = (treasure, treasure.effect) if treasure is not None and treasure.effect.node == "炼丹成功" else None
        if treasure_effect is not None:
            treasure, effect = treasure_effect
            if effect.ability == "返还主要材料":
                returned = min(
                    preview.materials,
                    key=lambda item: (-item.quantity, item.item_id, item.grade_id),
                )
                returned_quantity = min(returned.quantity, int(effect.values["数量"]))
                adjustments.append(
                    InventoryAdjustment(
                        returned.item_id, returned.grade_id, returned_quantity
                    )
                )
                activation = AlchemyTreasure(
                    treasure.treasure_id, treasure.name, treasure.authority,
                    returned_grade=returned.grade_name, returned_name=returned.name,
                    returned_quantity=returned_quantity,
                )
            elif effect.ability == "增加成丹":
                added = int(effect.values["数量"])
                output_quantity += added
                activation = AlchemyTreasure(
                    treasure.treasure_id, treasure.name, treasure.authority, extra_output=added,
                )
        adjustments.append(
            InventoryAdjustment(
                preview.recipe.medicine_id,
                preview.medicine_grade_id,
                output_quantity,
            )
        )
        try:
            inventory = await self._asset.plan_inventory_changes(
                normalized, tuple(adjustments)
            )
            output = next(
                change
                for change in inventory.changes
                if change.item_id == preview.recipe.medicine_id
                and change.grade.grade_id == preview.medicine_grade_id
            )
            stones = await self._asset.plan_spirit_stone_change(
                normalized, -preview.spirit_stone_cost
            )
            payload = {
                "地点": preview.location_name,
                "设施": facility_payload(preview.facility),
                "炼丹数量": quantity,
                "请求品级": requested_grade,
                "灵石消耗": preview.spirit_stone_cost,
                "丹药编号": preview.recipe.recipe_id,
                "成丹编号": preview.recipe.medicine_id,
                "成丹品级": preview.medicine_grade_id,
                "原数量": output.before_quantity,
                "现数量": output.after_quantity,
                "材料": [_material_payload(item) for item in preview.materials],
                "先天灵宝": _activation_payload(activation),
            }
            receipt = await self._database.commit(
                TransactionCommand(
                    normalized,
                    request,
                    "炼丹",
                    inventory.operations + stones.operations + (treasure_guard, environment.location_guard),
                    payload,
                )
            )
        except StateConflictError as exc:
            raise AlchemyConflictError(
                "炼制所依赖的资产或位置已经变化,请重新验药", reason="状态变化", player_text="资产或位置已经变化,请重新验药.",
            ) from exc
        except IdempotencyConflictError as exc:
            raise AlchemyConflictError(
                "请求编号已经用于其他操作",
                reason="请求冲突",
                player_text="此请求编号已用于其他操作,请重新发起炼制.",
            ) from exc
        except (AssetStateError, InventoryChangeError) as exc:
            raise AlchemyMaterialError(str(exc)) from exc
        return AlchemyResult(
            preview,
            output.before_quantity,
            output.after_quantity,
            receipt.replayed,
            activation,
        )

    def _replayed_result(
        self,
        game_user_id: str,
        recipe: AlchemyRecipe,
        payload: Mapping[str, object],
    ) -> AlchemyResult:
        try:
            location_name = payload_text(payload.get("地点"), "炼丹事务.地点")
            facility = facility_from_payload(payload.get("设施"), "炼丹事务.设施")
            quantity = payload_positive_int(
                payload.get("炼丹数量"), "炼丹事务.炼丹数量"
            )
            stone_cost = payload_nonnegative_int(
                payload.get("灵石消耗"), "炼丹事务.灵石消耗"
            )
            materials = _payload_materials(
                payload.get("材料"), self._asset, self._data, "材料"
            )
            if "成丹品级" not in payload or not isinstance(payload["成丹品级"], str):
                raise ValueError("炼丹事务缺少成丹品级适用事实")
            grade = self._asset.inventory_grade(recipe.medicine_id, payload["成丹品级"])
            before = payload_nonnegative_int(payload.get("原数量"), "炼丹事务.原数量")
            after = payload_positive_int(payload.get("现数量"), "炼丹事务.现数量")
            activation = _payload_activation(payload.get("先天灵宝"))
        except (KeyError, TypeError, ValueError) as exc:
            raise AlchemyConflictError("已提交炼丹事务无法还原") from exc
        preview = AlchemyPreview(
            game_user_id,
            location_name,
            facility,
            recipe,
            grade.grade_id,
            grade.name,
            materials,
            (),
            True,
            quantity,
            stone_cost,
        )
        return AlchemyResult(preview, before, after, True, activation)

    def _build_preview(
        self,
        game_user_id: str,
        environment: CraftEnvironment,
        recipe: AlchemyRecipe,
        entries: tuple[AssetEntry, ...],
        grade_name: str = "黄品",
        *,
        quantity: int = 1,
        stones: int = 0,
    ) -> AlchemyPreview:
        value = self.assess(
            recipe.recipe_id,
            entries,
            grade_name,
            environment.facility,
            quantity,
        )
        if recipe.no_grade:
            grade_id, grade_name_value = value.medicine_grade_id, "无品级"
        else:
            grade = self._asset.grade(value.medicine_grade_id)
            town_max_grade = self._asset.grade(self._town_max_grade_id)
            if grade.order > town_max_grade.order:
                grade = town_max_grade
            grade_id, grade_name_value = grade.grade_id, grade.name
        cost_grade = "黄品" if grade_name_value == "无品级" else grade_name_value
        cost = plan_craft_cost(
            self._cost_rules, "炼丹", cost_grade, quantity, stones
        )
        return AlchemyPreview(
            game_user_id,
            environment.location_name,
            environment.facility,
            value.recipe,
            grade_id,
            grade_name_value,
            value.materials,
            value.missing_materials,
            value.can_refine and cost.affordable,
            quantity,
            cost.total_cost,
        )

    def _directed_grade(
        self,
        recipe: AlchemyRecipe,
        entries: tuple[AssetEntry, ...],
        fallback: str,
    ) -> object:
        """定向材料水桶：取所有定向材料中最低的实际品级。"""

        directed = {
            str(raw.get("编号"))
            for raw in recipe.materials
            if str(raw.get("编号") or "").strip()
        }
        if not directed:
            return self._asset.grade(fallback)
        grades = []
        for entry in entries:
            if entry.content_id not in directed:
                continue
            if not str(entry.grade_id).strip():
                raise AlchemyError(f"定向材料必须有品级:{entry.content_id}")
            grades.append(self._asset.grade(entry.grade_id))
        if not grades:
            return self._asset.grade(fallback)
        return min(grades, key=lambda value: value.order)

    def _assess_materials(
        self,
        recipe: AlchemyRecipe,
        entries: tuple[AssetEntry, ...],
        grade_name: str,
        facility: CraftFacility | None = None,
        quantity: int = 1,
        maximum_grade: str | None = None,
    ) -> AlchemyAssessment:
        if recipe.no_grade:
            grade = self._asset.inventory_grade(recipe.medicine_id, "")
        else:
            grade = self._directed_grade(recipe, entries, grade_name)
        town_max = self._asset.grade(maximum_grade or self._town_max_grade_id)
        if grade.order > town_max.order:
            grade = town_max
        factor = 1.0 if recipe.no_grade else float(grade.craft_multiplier)
        matched: list[AlchemyMaterial] = []
        missing: list[AlchemyMissingMaterial] = []
        remaining = {id(entry): entry.quantity for entry in entries}
        for raw in recipe.materials:
            category = strict_text(raw.get("类别"), f"{recipe .name }.材料.类别")
            item_id = str(raw.get("编号") or "")
            base_count = positive_int(raw.get("数量"), f"{recipe .name }.材料.数量")
            need = max(base_count, ceil(base_count * factor)) * quantity
            if facility is not None:
                need = material_quantity(need, facility.material_saving_bp)
            minimum = (
                None
                if item_id
                else self._asset.minimum_grade(
                    raw.get("最低品级"), f"{recipe .name }.材料.最低品级"
                )
            )
            candidates = material_candidates(
                self._asset,
                entries,
                category=category,
                item_id=item_id,
                minimum_grade=minimum,
            )
            takes, need = take_materials(candidates, need, remaining=remaining)
            for take in takes:
                entry = take.entry
                matched.append(
                    AlchemyMaterial(
                        entry.content_id,
                        entry.name,
                        entry.grade_id,
                        entry.grade_name,
                        "材料",
                        category,
                        "指定" if item_id else "同类",
                        take.quantity,
                    )
                )
            if need > 0:
                missing.append(
                    AlchemyMissingMaterial(
                        "材料",
                        f"{minimum.name if minimum is not None else '任意品级' }及以上{category }"
                        + (f"（{item_id }）" if item_id else ""),
                        need,
                    )
                )
        return AlchemyAssessment(
            recipe,
            grade.grade_id,
            "无品级" if recipe.no_grade else grade.name,
            tuple(matched),
            tuple(missing),
            not missing,
        )

    async def _environment(self, game_user_id: str) -> CraftEnvironment:
        self._require_initialized()
        return await current_environment(
            self._location, self._world, game_user_id, "炼丹"
        )

    def _resolve_recipe(self, identifier: str) -> AlchemyRecipe:
        self._require_initialized()
        query = str(identifier or "").strip()
        recipe = self._recipes.get(query)
        if recipe is None:
            recipe = self._recipes.get(self._recipe_by_name.get(query, ""))
        if recipe is None:
            recipe = self._recipes.get(self._recipe_by_medicine.get(query, ""))
        if recipe is None:
            raise AlchemyError(
                f"丹药[{query or '<空>'}]目前不存在",
                reason="丹药找不到",
                player_text="没有找到丹药" + (f"[{query}]" if query else "") + ",请核对名称或编号.",
                name=query,
            )
        return recipe

    def _load_recipes(self) -> dict[str, AlchemyRecipe]:
        """丹药**自己就是处方**：材料清单与效果写在同一份实体里。

        丹方由丹药实体声明，`recipe_id` 与 `medicine_id` 使用同一编号。
        """

        result: dict[str, AlchemyRecipe] = {}
        names: set[str] = set()
        contract = ContractSet.from_dataset(
            self._data.dataset("炼丹字段契约"), "玩法/炼制/炼丹/规则/炼丹字段契约.json"
        )
        for medicine_id, raw in self._data.entities("丹药").items():
            contract.validate(raw, "丹药", f"丹药 {medicine_id }")
            name = strict_text(raw.get("名称"), f"丹药 {medicine_id }.名称")
            materials = tuple(
                require_mapping(item, f"丹药 {name }.材料[]")
                for item in sequence(raw.get("材料", ()), f"丹药 {name }.材料")
            )
            if name in names:
                raise JsonDataError(f"丹药名称重复:{name }")
            category = self._category_by_prefix.get(medicine_id[:2], "")
            if category not in self._categories:
                raise JsonDataError(f"丹药类别错误:{name } -> {category }")
            names.add(name)
            result[medicine_id] = AlchemyRecipe(
                medicine_id,
                name,
                category,
                medicine_id,
                name,
                materials,
                bool(raw.get("无品级")),
            )
        return result

    def _validate_static_rules(self, rules: Mapping[str, object]) -> None:
        dan_rule = require_mapping(rules.get("丹则"), "炼药规则.丹则")
        output = require_mapping(dan_rule.get("成丹"), "丹则.成丹")
        if output.get("基础数量") != 1:
            raise JsonDataError("炼丹核心只支持每炉基础产出一枚丹药")
        town_max = self._asset.threshold_grade(
            output.get("城镇最高品级"), "丹则.成丹.城镇最高品级"
        )
        if town_max.grade_id != "04":
            raise JsonDataError("城镇炼丹最高品级必须为天品")
        # 品级阈值只存两位编号：名称残留在这里当场报错，
        # 不让「读的时候名称也认」把数据口径含糊过去。
        self._asset.threshold_grade(
            require_mapping(output.get("品级"), "丹则.成丹.品级").get("最高品级"),
            "丹则.成丹.品级.最高品级",
        )
        for recipe in self._recipes.values():
            for raw in recipe.materials:
                self._asset.minimum_grade(
                    raw.get("最低品级"), f"丹药 {recipe .name }.材料.最低品级"
                )

    def _require_initialized(self) -> None:
        if not self._initialized:
            raise RuntimeError("炼丹核心微服务尚未初始化")


def _material_payload(material: AlchemyMaterial | None) -> dict[str, object] | None:
    if material is None:
        return None
    return {
        "编号": material.item_id,
        "品级": material.grade_id,
        "数量": material.quantity,
        "用途": material.role,
        "类别": material.category,
        "关系": material.relation,
    }


def _activation_payload(value: AlchemyTreasure | None) -> dict[str, object] | None:
    if value is None:
        return None
    payload = {"编号": value.treasure_id, "名称": value.name, "权柄": value.authority}
    if value.returned_quantity:
        return {
            **payload, "返还名称": value.returned_name, "返还品级": value.returned_grade,
            "返还数量": value.returned_quantity,
        }
    return {**payload, "额外成丹": value.extra_output}


def _payload_activation(value: object) -> AlchemyTreasure | None:
    if value is None:
        return None
    raw = require_mapping(value, "炼丹事务.先天灵宝")
    identity = (
        payload_text(raw.get("编号"), "炼丹事务.先天灵宝.编号"),
        payload_text(raw.get("名称"), "炼丹事务.先天灵宝.名称"),
        payload_text(raw.get("权柄"), "炼丹事务.先天灵宝.权柄"),
    )
    if "额外成丹" in raw:
        return AlchemyTreasure(*identity, extra_output=payload_positive_int(
            raw["额外成丹"], "炼丹事务.先天灵宝.额外成丹",
        ))
    if "返还数量" in raw:
        return AlchemyTreasure(
            *identity,
            returned_grade=payload_text(raw.get("返还品级"), "炼丹事务.先天灵宝.返还品级"),
            returned_name=payload_text(raw.get("返还名称"), "炼丹事务.先天灵宝.返还名称"),
            returned_quantity=payload_positive_int(raw["返还数量"], "炼丹事务.先天灵宝.返还数量"),
        )
    return AlchemyTreasure(*identity, historical_summary=payload_text(
        raw.get("结果"), "炼丹事务.先天灵宝.结果",
    ))


def _payload_materials(
    value: object,
    asset: AssetService,
    data: JsonDataService,
    label: str,
) -> tuple[AlchemyMaterial, ...]:
    if not isinstance(value, Sequence) or isinstance(value, (str, bytes)):
        raise TypeError(f"炼丹事务.{label }必须是数组")
    return tuple(_payload_material(raw, asset, data, label) for raw in value)


def _payload_material(
    value: object,
    asset: AssetService,
    data: JsonDataService,
    label: str,
) -> AlchemyMaterial | None:
    if value is None:
        return None
    raw = require_mapping(value, f"炼丹事务.{label }")
    item_id = payload_text(raw.get("编号"), f"炼丹事务.{label }.编号")
    grade = asset.grade(payload_text(raw.get("品级"), f"炼丹事务.{label }.品级"))
    category = payload_text(raw.get("类别"), f"炼丹事务.{label }.类别")
    return AlchemyMaterial(
        item_id,
        entity_name(data, item_id),
        grade.grade_id,
        grade.name,
        payload_text(raw.get("用途"), f"炼丹事务.{label }.用途"),
        category,
        payload_text(raw.get("关系"), f"炼丹事务.{label }.关系"),
        payload_positive_int(raw.get("数量"), f"炼丹事务.{label }.数量"),
    )


__all__ = ["AlchemyService"]
