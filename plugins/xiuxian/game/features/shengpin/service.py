"""基础物品升品的玩法编排：解析、报价、事务与炼制缺口方案。"""

from __future__ import annotations

from plugins.xiuxian.game.core.database import replay_after_race

from collections.abc import Mapping

from plugins.xiuxian.game.core.alchemy import AlchemyError, AlchemyService
from plugins.xiuxian.game.core.asset import AssetService, AssetStateError
from plugins.xiuxian.game.core.asset import ItemRefError, parse_item_ref
from plugins.xiuxian.game.core.data import JsonDataError, JsonDataService, positive_int
from plugins.xiuxian.game.core.database import (
    DatabaseService,
    IdempotencyConflictError,
    StateConflictError,
    TransactionCommand,
)
from plugins.xiuxian.game.core.forging import ForgingError, ForgingService
from plugins.xiuxian.game.core.item_catalog import MATERIAL_CATEGORY_SET
from plugins.xiuxian.game.core.formation import FormationError, FormationService
from plugins.xiuxian.game.core.promotion import (
    MaterialRequirement,
    PromotionError,
    PromotionService,
)
from plugins.xiuxian.game.core.world import CRAFT_KINDS

from .contracts import CraftingPlan, MaterialPlanView, ShengpinError, ShengpinResult
from .failures import (
    BaseAmbiguous, BaseNotFound, FormationCount, FormationSyntax, MissingBase, MissingTargetGrade, PlanCategorySyntax, PlanMaterialSyntax, PlanSyntax, PlanUnsupported, QuantitySyntax, SourceSyntax, StockChanged, Syntax, UpgradeRequestConflict, UpgradeUnknown, UnknownTargetGrade,
)


class ShengpinFeature:
    """只编排升品核心与资产核心，不直接读写 SQLite。"""

    def __init__(
        self,
        data: JsonDataService,
        asset: AssetService,
        database: DatabaseService,
        promotion: PromotionService,
        alchemy: AlchemyService,
        forging: ForgingService,
        formation: FormationService,
    ) -> None:
        self._data = data
        self._asset = asset
        self._database = database
        self._promotion = promotion
        self._alchemy = alchemy
        self._forging = forging
        self._formation = formation
        self._initialized = False

    def initialize(self) -> None:
        if self._initialized:
            raise RuntimeError("升品玩法已经初始化")
        for ready, label in (
            (self._data.status().loaded, "JSON 数据微服务"),
            (self._asset.status().initialized, "玩家资产核心"),
            (self._database.status().initialized, "核心数据库"),
            (self._promotion.status().initialized, "升品核心"),
            (self._alchemy.status().initialized, "炼丹核心"),
            (self._forging.status().initialized, "炼器核心"),
            (self._formation.status().initialized, "阵法核心"),
        ):
            if not ready:
                raise RuntimeError(f"{label }必须先于升品玩法启动")
        self._initialized = True

    async def enter_upgrade(
        self, game_user_id: str, request_id: str, raw_message: str
    ) -> ShengpinResult:
        """解析升品根命令；分支与参数合规由本玩法判定。"""

        parts = str(raw_message or "").split()
        if len(parts) not in (2, 3):
            raise Syntax()
        quantity = self._quantity(parts[2]) if len(parts) == 3 else 1
        return await self.upgrade_from_text(
            game_user_id, request_id, parts[0], parts[1], quantity
        )

    async def enter_plan(
        self, game_user_id: str, raw_message: str
    ) -> CraftingPlan | MaterialPlanView:
        """解析升品方案；分支与参数合规由本玩法判定。"""

        parts = str(raw_message or "").split()
        if not parts:
            raise PlanSyntax()
        kind = parts[0]
        if kind in CRAFT_KINDS:
            if len(parts) not in (2, 3):
                raise PlanCategorySyntax()
            quantity = self._quantity(parts[2]) if len(parts) == 3 else 1
            return await self.plan_crafting(game_user_id, kind, parts[1], quantity)
        if kind in MATERIAL_CATEGORY_SET:
            if len(parts) == 3:
                item_text, target_text, quantity_text = "", parts[1], parts[2]
            elif len(parts) == 4:
                item_text, target_text, quantity_text = parts[1], parts[2], parts[3]
            else:
                raise PlanMaterialSyntax()
            return await self.plan_material(
                game_user_id,
                kind,
                item_text,
                target_text,
                self._quantity(quantity_text),
            )
        raise PlanUnsupported()

    def _quantity(self, text: str) -> int:
        try:
            value = int(text)
        except ValueError as exc:
            raise QuantitySyntax() from exc
        if value < 1:
            raise QuantitySyntax()
        return value

    async def upgrade_from_text(
        self,
        game_user_id: str,
        request_id: str,
        source_text: str,
        target_text: str,
        quantity: int = 1,
    ) -> ShengpinResult:
        item_id, source_grade = self._resolve_source(source_text)
        target = self._resolve_target(target_text)
        return await self.upgrade(
            game_user_id, request_id, item_id, source_grade, target.grade_id, quantity
        )

    @replay_after_race()
    async def upgrade(
        self,
        game_user_id: str,
        request_id: str,
        item_id: str,
        source_grade_id: str,
        target_grade_id: str,
        quantity: int = 1,
    ) -> ShengpinResult:
        self._require_initialized()
        positive_int(quantity, "升品数量", error=ShengpinError)
        committed = await self._database.committed_transaction(game_user_id, request_id)
        if committed is not None:
            if committed.receipt.business_type not in {"物品升品", "物品升阶"}:
                raise UpgradeRequestConflict()
            payload = committed.payload
            if (
                str(payload.get("物品编号") or "") != item_id
                or str(payload.get("来源品级") or "") != source_grade_id
                or str(payload.get("目标品级") or "") != target_grade_id
                or int(payload.get("数量") or 0) != quantity
            ):
                raise UpgradeRequestConflict()
            return self._result_from_payload(payload, replayed=True)
        try:
            plan = await self._promotion.plan_upgrade(
                game_user_id, item_id, source_grade_id, target_grade_id, quantity
            )
        except PromotionError as exc:
            raise UpgradeUnknown() from exc
        line = plan.lines[0]
        payload = {
            "物品编号": line.item_id,
            "物品名称": line.item_name,
            "来源品级": line.source_grade_id,
            "来源品级名": line.source_grade_name,
            "目标品级": line.target_grade_id,
            "目标品级名": line.target_grade_name,
            "数量": line.quantity,
            "单件消耗": line.unit_cost,
            "总消耗": line.total_cost,
            "升品前灵石": plan.spirit_stone_before,
            "升品后灵石": plan.spirit_stone_after,
        }
        try:
            receipt = await self._database.commit(
                TransactionCommand(
                    game_user_id,
                    request_id,
                    "物品升品",
                    plan.operations,
                    payload,
                )
            )
        except StateConflictError as exc:
            raise StockChanged() from exc
        except IdempotencyConflictError as exc:
            raise UpgradeRequestConflict() from exc
        return ShengpinResult(
            line.item_id,
            line.item_name,
            line.source_grade_id,
            line.source_grade_name,
            line.target_grade_id,
            line.target_grade_name,
            line.quantity,
            line.unit_cost,
            line.total_cost,
            plan.spirit_stone_before,
            plan.spirit_stone_after,
            receipt.replayed,
        )

    async def plan_crafting(
        self, game_user_id: str, kind: str, identifier: str, quantity: int = 1
    ) -> CraftingPlan:
        self._require_initialized()
        grade_id = ""
        try:
            if kind == "炼丹":
                recipe = self._alchemy.recipe(identifier)
                item_id, name = recipe.medicine_id, recipe.name
                requirements = self._alchemy.requirements(item_id, quantity)
            elif kind == "炼器":
                law = self._forging.law(identifier)
                item_id, name = law.law_id, law.name
                requirements = self._forging.requirements(item_id, quantity)
            elif kind == "炼阵":
                if type(quantity) is not int or quantity != 1:
                    raise FormationCount()
                grade, formation_ref = self._formation_grade_and_ref(identifier)
                formation = self._formation.definition(formation_ref)
                item_id, name = formation.formation_id, formation.name
                grade_id = grade.grade_id
                requirements = self._formation.requirements(item_id, grade_id, quantity)
            else:
                raise PlanUnsupported()
        except (AlchemyError, ForgingError, FormationError, JsonDataError) as exc:
            raise UpgradeUnknown() from exc
        try:
            plan = await self._promotion.plan_requirements(game_user_id, requirements)
        except PromotionError as exc:
            raise UpgradeUnknown() from exc
        return CraftingPlan(kind, name, plan, item_id, quantity, grade_id)

    async def plan_material(
        self,
        game_user_id: str,
        category: str,
        item_text: str,
        target_text: str,
        quantity: int = 1,
    ) -> MaterialPlanView:
        self._require_initialized()
        target = self._resolve_target(target_text)
        item_id = self.resolve_item_id(item_text, category) if item_text else ""
        requirement = MaterialRequirement(category, item_id, quantity, target.grade_id)
        try:
            plan = await self._promotion.plan_requirements(game_user_id, (requirement,))
        except PromotionError as exc:
            raise UpgradeUnknown() from exc
        return MaterialPlanView(category, target.grade_id, target.name, plan)

    def resolve_item_id(self, text: str, category: str = "") -> str:
        wanted = str(text or "").strip()
        if not wanted:
            raise MissingBase()
        if wanted.isdigit():
            return wanted
        matches = [
            item_id
            for item_id, value in self._data.entities("基础物品").items()
            if str(value.get("名称") or "") == wanted
            and (
                not category
                or self._data.entity_record("基础物品", item_id).number_category
                == category
            )
        ]
        if not matches:
            raise BaseNotFound(wanted)
        if len(matches) > 1:
            raise BaseAmbiguous(wanted)
        return matches[0]

    def _formation_grade_and_ref(self, text: str):
        grades = {grade.name: grade.grade_id for grade in self._asset.grades()}
        grades.update(
            {
                grade.name.removesuffix("品"): grade.grade_id
                for grade in self._asset.grades()
            }
        )
        try:
            ref = parse_item_ref(text, grades=grades)
        except ItemRefError as exc:
            raise UpgradeUnknown() from exc
        if not ref.grade:
            raise FormationSyntax()
        return self._asset.grade(ref.grade), ref.item

    def _resolve_source(self, text: str) -> tuple[str, str]:
        grades = {grade.name: grade.grade_id for grade in self._asset.grades()}
        grades.update(
            {
                grade.name.removesuffix("品"): grade.grade_id
                for grade in self._asset.grades()
            }
        )
        try:
            ref = parse_item_ref(text, grades=grades)
        except ItemRefError as exc:
            raise UpgradeUnknown() from exc
        if not ref.grade:
            raise SourceSyntax()
        grade = self._asset.grade(ref.grade)
        return self.resolve_item_id(ref.item), grade.grade_id

    def _resolve_target(self, text: str):
        normalized = str(text or "").strip()
        if not normalized:
            raise MissingTargetGrade()
        try:
            return self._asset.grade(normalized)
        except (AssetStateError, JsonDataError, ValueError) as exc:
            raise UnknownTargetGrade(normalized) from exc

    def _result_from_payload(
        self, payload: Mapping[str, object], *, replayed: bool
    ) -> ShengpinResult:
        return ShengpinResult(
            str(payload.get("物品编号") or ""),
            str(payload.get("物品名称") or ""),
            str(payload.get("来源品级") or ""),
            str(payload.get("来源品级名") or ""),
            str(payload.get("目标品级") or ""),
            str(payload.get("目标品级名") or ""),
            int(payload.get("数量") or 0),
            int(payload.get("单件消耗") or 0),
            int(payload.get("总消耗") or 0),
            int(payload.get("升品前灵石", payload.get("升阶前灵石")) or 0),
            int(payload.get("升品后灵石", payload.get("升阶后灵石")) or 0),
            replayed,
        )

    def _require_initialized(self) -> None:
        if not self._initialized:
            raise RuntimeError("升品玩法尚未初始化")


__all__ = ["ShengpinFeature"]
