"""阵法浏览、审材与炼阵玩法编排。"""

from __future__ import annotations

from collections.abc import Awaitable, Mapping
from typing import TypeVar

from plugins.xiuxian.game.core.formation import (
    fixed_grade_text,
    FormationOverview,
    FormationPreview,
    FormationResult,
    FormationError,
    FormationMaterialError,
    FormationService,
)
from plugins.xiuxian.game.core.asset import AssetService, InventoryChangeError, ItemRefError
from plugins.xiuxian.game.core.item_catalog import MATERIAL_CATEGORIES
from plugins.xiuxian.game.item_reference import parse_item_ref
from ...core.service_base import InitializedService

from .contracts import FormationCraftFeatureError, FormationEntry, FormationRequest

_Result = TypeVar("_Result")


class FormationCraftFeature(InitializedService):
    """编排阵法目录、预览与个人炼制。"""

    def __init__(
        self, formation: FormationService, asset: AssetService
    ) -> None:
        super().__init__(
            "炼阵玩法尚未初始化",
            "炼阵玩法已经初始化",
        )
        self._formation = formation
        self._asset = asset

    def initialize(self) -> None:
        self._require_uninitialized()
        if not self._formation.status().initialized:
            raise RuntimeError("阵法核心必须先于炼阵玩法启动")
        self._initialized = True

    def grade_prefix(self, value: str) -> str:
        """用资产核心的品级表将名称、简称或编号规范为全名。"""

        return self._asset.grade(value).name

    async def enter(
        self, game_user_id: str, request_id: str, raw_message: str
    ) -> FormationEntry:
        """解析炼阵根命令；分支与参数合规只由本玩法判定。"""

        query = str(raw_message or "").strip()
        if not query:
            return FormationEntry(
                "overview", overview=await self.overview(game_user_id)
            )
        request = self._request(query)
        identifier, grade, investments = request.identifier, request.grade, request.investments
        try:
            result = await self._formation.form(game_user_id, request_id, identifier, grade, investments)
        except FormationMaterialError:
            return FormationEntry(
                "preview",
                preview=await self.preview(game_user_id, identifier, grade, investments),
                spirit_stone_unit=self._asset.spirit_stone_unit_grade_name(),
            )
        except FormationError as exc:
            raise self._failure(exc) from exc
        return FormationEntry("completed", result=result)

    async def enter_catalog(
        self, game_user_id: str, raw_message: str
    ) -> FormationEntry:
        query = str(raw_message or "").strip()
        if not query:
            return FormationEntry(
                "overview", overview=await self.overview(game_user_id)
            )
        # 六位阵法编号和带两位品级的编号都可直接查详情。
        if query.isdecimal() and len(query) not in {6, 8}:
            try:
                page = int(query)
            except ValueError as exc:
                raise FormationCraftFeatureError(reason="目录格式", player_text="写法:炼阵目录 [页码].") from exc
            if page < 1:
                raise FormationCraftFeatureError(reason="目录格式", player_text="写法:炼阵目录 [页码].")
            return FormationEntry(
                "overview", overview=await self.overview(game_user_id, page)
            )
        request = self._request(query)
        identifier, grade, investments = request.identifier, request.grade, request.investments
        return FormationEntry(
            "preview",
            preview=await self.preview(game_user_id, identifier, grade, investments),
            spirit_stone_unit=self._asset.spirit_stone_unit_grade_name(),
        )

    def _request(self, query: str) -> FormationRequest:
        parts = str(query or "").strip().split()
        if len(parts) == 1 and parts[0]:
            try:
                ref = parse_item_ref(parts[0])
            except ItemRefError:
                ref = None
            if ref is not None and (ref.grade or ref.item):
                try:
                    grade = self.grade_prefix(ref.grade or "01")
                except InventoryChangeError:
                    grade = ""
                if grade:
                    investments = None
                    if ref.extra:
                        try:
                            investments = {name: int(amount) for name, amount in ref.extra}
                        except ValueError as exc:
                            raise FormationCraftFeatureError(
                                reason="三相投入无效",
                                player_text="三相投入必须是非负整数.",
                            ) from exc
                    return FormationRequest(identifier=ref.item, grade=grade, investments=investments)
        if len(parts) in {2, 5}:
            identifier, grade_word, tail = parts[0], parts[1], parts[2:]
        elif len(parts) in {1, 4}:
            prefix, identifier = self._split_prefix(parts[0])
            grade_word, tail = prefix or "黄品", parts[1:]
        else:
            raise FormationCraftFeatureError(reason="炼阵格式", player_text="写法:炼阵 品级阵法名 [兽宝 灵矿 灵植].")
        try:
            grade = self.grade_prefix(grade_word)
        except InventoryChangeError as exc:
            grades = tuple(item.name for item in self._asset.grades())
            raise FormationCraftFeatureError(
                reason="品级无效", player_text=f"阵法品级必须是 {', '.join(grades)}.", grades=grades,
            ) from exc
        investments = None
        if tail:
            unbounded_grade = self._formation.unbounded_grade_name()
            if grade != unbounded_grade:
                grades = self._formation.fixed_grade_names()
                raise FormationCraftFeatureError(
                    reason="固定品级不能追加", player_text=fixed_grade_text(unbounded_grade, grades),
                    name=unbounded_grade,
                    grades=grades,
                )
            try:
                values = tuple(int(value) for value in tail)
            except ValueError as exc:
                raise FormationCraftFeatureError(reason="三相要求正整数", player_text="三相投入必须是正整数.") from exc
            if any(value < 1 for value in values):
                raise FormationCraftFeatureError(reason="三相要求正整数", player_text="三相投入必须是正整数.")
            investments = dict(zip(MATERIAL_CATEGORIES, values, strict=True))
        return FormationRequest(identifier=identifier, grade=grade, investments=investments)

    def _split_prefix(self, head: str) -> tuple[str, str]:
        for length in (2, 1):
            if len(head) > length:
                candidate = head[:length]
                try:
                    self.grade_prefix(candidate)
                    return candidate, head[length:]
                except InventoryChangeError:
                    continue
        return "", head

    async def overview(self, game_user_id: str, page: int = 1) -> FormationOverview:
        return await self._call(self._formation.overview(game_user_id, page))

    async def preview(
        self,
        game_user_id: str,
        identifier: str,
        grade: str,
        investments: Mapping[str, int] | None = None,
    ) -> FormationPreview:
        return await self._call(
            self._formation.preview(game_user_id, identifier, grade, investments)
        )

    async def form(
        self,
        game_user_id: str,
        request_id: str,
        identifier: str,
        grade: str,
        investments: Mapping[str, int] | None = None,
    ) -> FormationResult:
        return await self._call(
            self._formation.form(
                game_user_id, request_id, identifier, grade, investments
            )
        )

    async def _call(self, awaitable: Awaitable[_Result]) -> _Result:
        try:
            return await awaitable
        except FormationError as exc:
            raise self._failure(exc) from exc


    @staticmethod
    def _failure(error: FormationError) -> FormationCraftFeatureError:
        return FormationCraftFeatureError(
            str(error), reason=error.reason, name=error.name, player_text=error.player_text,
            limit=error.limit,
            grades=error.grades, minimum=error.minimum,
        )


__all__ = ["FormationCraftFeature"]
