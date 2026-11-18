"""炼制入口编排；炼器、炼丹和炼阵公式仍归各自核心。"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class _SheshiAction:
    """炼制回执上的动作，字段名与 CommandAction 契约一致。"""

    action_id: str
    label: str
    command: str
    behavior: str
    style: str


from game.core.formation import FormationChoiceError

from game.core.sect_facilities import (
    SectForgingPreview,
    SectAlchemyPreview,
    SectFormationPreview,
    SectCraftResult,
    SectFacilityPage,
    SectFacilityError,
    SectFacilityService,
)

from collections.abc import Mapping, Sequence

from game.core.data import JsonDataError, JsonDataService


class SectFacilityFeatureError(RuntimeError):
    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


class SectFacilityFeature:
    def __init__(self, data: JsonDataService, facilities: SectFacilityService) -> None:
        self._data = data
        self._facilities = facilities
        self._copy: Mapping[str, Mapping[str, str]] | None = None
        self._alchemy_categories: tuple[str, ...] = ()

    def initialize(self) -> None:
        if self._copy is not None:
            raise RuntimeError("炼制玩法已经初始化")
        common = self._data.dataset("炼制通用文案").get("炼制通用")
        if not isinstance(common, Mapping):
            raise JsonDataError("炼制展示缺少通用.json")
        raw = {
            "通用": common.get("通用"),
            "错误": common.get("错误"),
        }
        texts = {
            "百炼堂": self._data.dataset("百炼堂页面文案").get("文本"),
            "丹鼎阁": self._data.dataset("丹鼎阁页面文案").get("文本"),
            "演阵台": self._data.dataset("演阵台页面文案").get("文本"),
        }
        button_rows = {
            "百炼堂": self._data.dataset("百炼堂页面按钮").get("按钮") or (),
            "丹鼎阁": self._data.dataset("丹鼎阁页面按钮").get("按钮") or (),
            "演阵台": self._data.dataset("演阵台页面按钮").get("按钮") or (),
        }
        buttons: list[Mapping[str, object]] = []
        for name in ("百炼堂", "丹鼎阁", "演阵台"):
            section = texts[name]
            if not isinstance(section, Mapping):
                raise JsonDataError(f"{name}展示缺少文本.json")
            raw[name] = section
            rows = button_rows[name]
            if not isinstance(rows, Sequence) or isinstance(rows, (str, bytes)):
                raise JsonDataError(f"{name}按钮必须是字典列表")
            buttons.extend(row for row in rows if isinstance(row, Mapping))
        self._format_buttons = tuple(
            (
                str(row["页面"]),
                str(row["编号"]),
                str(row["名称"]),
                str(row["命令"]),
                str(row["行为"]),
                str(row["样式"]),
            )
            for row in buttons
        )
        paging = self._data.dataset("炼丹展示").get("炼丹-分页")
        if not isinstance(paging, Mapping):
            raise JsonDataError("炼丹展示缺少炼丹-分页")
        categories = paging.get("分类顺序")
        if not isinstance(categories, Sequence) or isinstance(categories, (str, bytes)):
            raise JsonDataError("炼丹分页.分类顺序必须是数组")
        self._alchemy_categories = tuple(
            str(value or "").strip() for value in categories
        )
        if any(not value for value in self._alchemy_categories):
            raise JsonDataError("炼丹分页.分类顺序不能包含空值")
        self._copy = raw

    def alchemy_categories(self) -> tuple[str, ...]:
        return self._alchemy_categories

    def grades(self, facility: str = "炼阵") -> tuple[str, ...]:
        """这一设施支持哪些品级（黄品/玄品/…）：核心自己声明的，页面照印不自己造。

        品级选项来自核心公开结果，页面使用完整品级名，由玩法层提供给触发层。
        """

        return tuple(self._facilities.facility(facility).supported_grades)

    def formation_catalog(self) -> tuple[tuple[str, str], ...]:
        """全部阵法（编号, 名称）——页面在核心列不出个人阵法时退回的那份总目。"""

        return tuple(
            sorted(
                (str(key), str(value.get("名称") or ""))
                for key, value in self._data.entities("阵法").items()
            )
        )

    def format_actions(self, page: str) -> tuple[object, ...]:
        """格式与提示类回执的动作：只给该设施页面的「查看帮助」。"""

        return tuple(
            _SheshiAction(entry_id, entry_name, command, behavior, style)
            for (
                page_id,
                entry_id,
                entry_name,
                command,
                behavior,
                style,
            ) in self._format_buttons
            if page_id == page
        )

    def copy(self) -> Mapping[str, Mapping[str, str]]:
        if self._copy is None:
            raise RuntimeError("炼制玩法尚未初始化")
        return self._copy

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
        except FormationChoiceError:
            raise
        except (SectFacilityError, ValueError) as exc:
            raise SectFacilityFeatureError(str(exc)) from exc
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
                    raise SectFacilityError("炼阵必须指定品级")
                return await self._facilities.preview_formation(
                    game_user_id, identifier, grade, investments
                )
        except FormationChoiceError:
            raise
        except (SectFacilityError, ValueError) as exc:
            raise SectFacilityFeatureError(str(exc)) from exc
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
        except (SectFacilityError, ValueError) as exc:
            raise SectFacilityFeatureError(str(exc)) from exc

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
        except FormationChoiceError:
            raise
        except (SectFacilityError, ValueError) as exc:
            raise SectFacilityFeatureError(str(exc)) from exc
        raise SectFacilityFeatureError("未知炼制")


__all__ = ["SectFacilityFeature", "SectFacilityFeatureError"]
