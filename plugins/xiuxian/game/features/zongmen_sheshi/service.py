"""炼制入口编排；炼器、炼丹和炼阵公式仍归各自核心。"""

from __future__ import annotations

from plugins.xiuxian.game.core.alchemy import AlchemyError
from plugins.xiuxian.game.core.forging import ForgingError
from plugins.xiuxian.game.core.formation import FormationError
from plugins.xiuxian.game.core.sect_facilities import (
    SectForgingPreview,
    SectAlchemyPreview,
    SectFormationPreview,
    SectCraftResult,
    SectFacilityPage,
    SectFacilityError,
    SectFacilityService,
)

from collections.abc import Mapping

from plugins.xiuxian.game.core.data import JsonDataService


from .failures import (
    FacilityFailure, FacilityGradeLimited, FacilityRequestConflict, FacilityStateChanged,
    FacilityUnknown, FixedGrade, FormationMissing, GradeInvalid, LawMissing, MaterialShort,
    MissingGrade, MissingName, NotMember, PageInvalid, PageLimit, ParkOnly, RecipeMissing,
    StonesShort, ThreePhasesBelow, ThreePhasesInvalid,
)


class SectFacilityFeatureError(RuntimeError):
    def __init__(
        self, detail: str = "", *, reason: str = "", limit: int = 0,
        available: int = 0, required: int = 0, name: str = "",
        minimum: tuple[tuple[str, int], ...] = (), grades: tuple[str, ...] = (),
    ) -> None:
        super().__init__(detail or reason)
        self.reason = reason
        self.limit = limit
        self.available = available
        self.required = required
        self.name = name
        self.minimum = minimum
        self.grades = grades

    @classmethod
    def from_domain(cls, error: ValueError):
        from .failures import failure_for_domain

        return failure_for_domain(error)


class SectFacilityFeature:
    def __init__(self, data: JsonDataService, facilities: SectFacilityService) -> None:
        self._data = data
        self._facilities = facilities
        self._alchemy_categories: tuple[str, ...] | None = None

    def initialize(self) -> None:
        if self._alchemy_categories is not None:
            raise RuntimeError("炼制玩法已经初始化")
        self._alchemy_categories = self._facilities.alchemy_categories()

    def alchemy_categories(self) -> tuple[str, ...]:
        return self._alchemy_categories or ()

    def grades(self, facility: str = "炼阵") -> tuple[str, ...]:
        """这一设施支持哪些品级（黄品/玄品/…）：核心自己声明的，页面照印不自己造。

        品级选项来自核心公开结果，页面使用完整品级名，由玩法层提供给触发层。
        """

        return tuple(self._facilities.facility(facility).supported_grades)

    def formation_investment_grade(self) -> str:
        return self._facilities.formation_investment_grade()

    def formation_catalog(self) -> tuple[tuple[str, str], ...]:
        """全部阵法（编号, 名称）——页面在核心列不出个人阵法时退回的那份总目。"""

        return tuple(
            sorted(
                (str(key), str(value.get("名称") or ""))
                for key, value in self._data.entities("阵法").items()
            )
        )

    async def page(
        self,
        facility: str,
        game_user_id: str,
        section: str = "",
        page: int = 1,
    ) -> SectFacilityPage:
        try:
            if facility == "炼器":
                return await self._facilities.forging_page(game_user_id, section, page)
            if facility == "炼丹":
                return await self._facilities.alchemy_page(game_user_id, section, page)
            if facility == "炼阵":
                return await self._facilities.formation_page(game_user_id, page)
        except ValueError as exc:
            raise SectFacilityFeatureError.from_domain(exc) from exc
        raise SectFacilityFeatureError("未知炼制")

    async def preview(
        self,
        facility: str,
        game_user_id: str,
        identifier: str,
        grade: str = "",
        investments: Mapping[str, int] | None = None,
    ) -> SectForgingPreview | SectAlchemyPreview | SectFormationPreview:
        try:
            if facility == "炼器":
                return await self._facilities.preview_forging(game_user_id, identifier)
            if facility == "炼丹":
                return await self._facilities.preview_alchemy(
                    game_user_id, identifier, grade or "黄品"
                )
            if facility == "炼阵":
                if not grade:
                    raise SectFacilityError("炼阵必须指定品级", reason="缺少品级")
                return await self._facilities.preview_formation(
                    game_user_id, identifier, grade, investments
                )
        except ValueError as exc:
            raise SectFacilityFeatureError.from_domain(exc) from exc
        raise SectFacilityFeatureError("未知炼制")

    async def replay(
        self,
        facility: str,
        game_user_id: str,
        request_id: str,
        identifier: str,
        grade: str = "",
        investments: Mapping[str, int] | None = None,
    ) -> SectCraftResult | None:
        try:
            return await self._facilities.replay_craft(
                game_user_id,
                request_id,
                facility,
                identifier,
                grade or ("黄品" if facility == "炼丹" else ""),
                investments,
            )
        except ValueError as exc:
            raise SectFacilityFeatureError.from_domain(exc) from exc

    async def craft(
        self,
        facility: str,
        game_user_id: str,
        request_id: str,
        identifier: str,
        grade: str = "",
        investments: Mapping[str, int] | None = None,
    ) -> SectCraftResult:
        try:
            if facility == "炼器":
                return await self._facilities.forge(
                    game_user_id, request_id, identifier
                )
            if facility == "炼丹":
                return await self._facilities.refine(
                    game_user_id, request_id, identifier, grade or "黄品"
                )
            if facility == "炼阵":
                return await self._facilities.form(
                    game_user_id, request_id, identifier, grade, investments
                )
        except ValueError as exc:
            raise SectFacilityFeatureError.from_domain(exc) from exc
        raise SectFacilityFeatureError("未知炼制")


__all__ = ["SectFacilityFeature", "SectFacilityFeatureError"]
