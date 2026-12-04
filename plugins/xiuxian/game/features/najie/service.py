"""纳戒大类、小类和分页编排。"""

from __future__ import annotations

from math import ceil

from ...core.service_base import InitializedService
from plugins.xiuxian.game.core.asset import (
    AssetCategory,
    AssetEntry,
    AssetService,
    AssetSnapshot,
    AssetSortRules,
    AssetStateError,
)

from .failures import CategoryMissing, FormatError, PageInvalid, PageOutOfRange
from .contracts import (
    SpiritStoneGrade,
    SpiritStoneView,
    NajieCategorySummary,
    NajieEntry,
    NajieHome,
    NajiePage,
    NajieQueryError,
    NajieStateError,
    NajieSubcategorySummary,
    NajieViewResult,
)


class NajieFeature(InitializedService):
    """只组合资产视图，不拥有任何资产写权限。"""

    def __init__(self, assets: AssetService) -> None:
        super().__init__(
            "纳戒玩法微服务尚未初始化",
            "纳戒玩法微服务已经初始化",
        )
        self._assets = assets

    def initialize(self) -> None:
        self._require_uninitialized()
        if not self._assets.status().initialized:
            raise RuntimeError("玩家资产核心微服务必须先于纳戒玩法启动")
        self._initialized = True

    async def enter_query(self, game_user_id: str, raw_message: str) -> NajieViewResult:
        """解析纳戒根命令；分支与页码合规由本玩法判定。"""

        query = tuple(str(raw_message or "").split())
        if not query:
            return NajieViewResult("home", home=await self.home(game_user_id))
        if len(query) == 1:
            return NajieViewResult(
                "page", page=await self._leaf_page(game_user_id, query[0], 1)
            )
        if len(query) == 2:
            return NajieViewResult(
                "page",
                page=await self._leaf_page(
                    game_user_id, query[0], self._page_number(query[1])
                ),
            )
        raise FormatError()

    async def _leaf_page(
        self, game_user_id: str, leaf_name: str, page: int
    ) -> NajiePage:
        normalized = str(leaf_name or "").strip()
        if normalized == "武器":
            result = await self._weapon_page(game_user_id, page)
            if result is not None:
                return result
        snapshot = await self._snapshot(game_user_id, subcategory=normalized)
        for category in snapshot.categories:
            for subcategory in category.subcategories:
                if subcategory.name == normalized:
                    return self._page_from_snapshot(
                        snapshot, category.name, subcategory.name, page
                    )
        raise CategoryMissing(
            "未知大类", "", normalized,
            tuple(
                subcategory.name
                for category in snapshot.categories
                for subcategory in category.subcategories
            ),
        )

    def _page_number(self, value: str) -> int:
        if not value.isdecimal():
            raise PageInvalid()
        try:
            page = int(value)
        except ValueError as exc:
            raise PageInvalid() from exc
        if page < 1:
            raise PageInvalid()
        return page

    async def home(self, game_user_id: str) -> NajieHome:
        snapshot = await self._snapshot(game_user_id)
        return NajieHome(
            tuple(
                _category_summary(snapshot, category)
                for category in snapshot.categories
            )
        )

    async def spirit_stone(self, game_user_id: str) -> SpiritStoneView:
        """只看灵石：总当量与各品级数量，不拉纳戒全表。"""

        if not self._initialized:
            raise RuntimeError("纳戒玩法微服务尚未初始化")
        stacks = await self._assets.inventory_stacks(
            game_user_id, self._assets.SPIRIT_STONE_ID
        )
        units = self._assets.spirit_stone_units()
        grades = tuple(
            SpiritStoneGrade(
                grade_id=stack.grade.grade_id,
                grade_name=stack.grade.name,
                quantity=stack.quantity,
                units=stack.quantity * units[stack.grade.grade_id],
            )
            for stack in stacks
            if stack.quantity > 0
        )
        return SpiritStoneView(
            total_units=sum(grade.units for grade in grades), grades=grades
        )

    async def page(
        self,
        game_user_id: str,
        category_name: str,
        subcategory_name: str,
        page: int = 1,
    ) -> NajiePage:
        if category_name == subcategory_name == "武器":
            result = await self._weapon_page(game_user_id, page)
            if result is not None:
                return result
        snapshot = await self._snapshot(game_user_id, subcategory=subcategory_name)
        return self._page_from_snapshot(snapshot, category_name, subcategory_name, page)

    async def _weapon_page(self, owner: str, page: int) -> NajiePage | None:
        if isinstance(page, bool) or not isinstance(page, int) or page < 1:
            raise PageInvalid()
        limit, total, entries = await self._assets.weapon_inventory_page(owner, page)
        if not total:
            return None
        pages = ceil(total / limit)
        if page > pages:
            raise PageOutOfRange("武器", page, pages)
        offset = (page - 1) * limit
        return NajiePage(
            category="武器", subcategory="武器", icon="game.dagger", page=page,
            total_pages=pages, entry_count=total, total_quantity=total,
            start_index=offset + 1, end_index=offset + len(entries),
            entries=tuple(_entry_view(entry) for entry in entries),
        )

    def _page_from_snapshot(
        self,
        snapshot: AssetSnapshot,
        category_name: str,
        subcategory_name: str,
        page: int,
    ) -> NajiePage:
        category = _category(snapshot, category_name)
        if subcategory_name not in {
            subcategory.name for subcategory in category.subcategories
        }:
            raise CategoryMissing(
                "未知分项", category.name, subcategory_name,
                tuple(subcategory.name for subcategory in category.subcategories),
            )
        if isinstance(page, bool) or not isinstance(page, int) or page < 1:
            raise PageInvalid()
        entries = _sorted_entries(
            tuple(
                entry
                for entry in snapshot.entries
                if entry.category == category.name
                and entry.subcategory == subcategory_name
            ),
            snapshot.sort_rules,
        )
        total_pages = max(1, ceil(len(entries) / snapshot.page_limit))
        if page > total_pages:
            raise PageOutOfRange(subcategory_name, page, total_pages)
        offset = (page - 1) * snapshot.page_limit
        page_entries = entries[offset : offset + snapshot.page_limit]
        return NajiePage(
            category=category.name,
            subcategory=subcategory_name,
            icon=category.icon,
            page=page,
            total_pages=total_pages,
            entry_count=len(entries),
            total_quantity=sum(entry.quantity for entry in entries),
            start_index=offset + 1 if page_entries else 0,
            end_index=offset + len(page_entries),
            entries=tuple(_entry_view(entry) for entry in page_entries),
        )

    async def _snapshot(self, game_user_id: str, *, subcategory: str = "") -> AssetSnapshot:
        if not self._initialized:
            raise RuntimeError("纳戒玩法微服务尚未初始化")
        try:
            return await self._assets.snapshot(game_user_id, subcategory=subcategory)
        except AssetStateError as exc:
            raise NajieStateError(str(exc)) from exc


def _category(snapshot: AssetSnapshot, name: str) -> AssetCategory:
    normalized = str(name or "").strip()
    try:
        return next(
            category for category in snapshot.categories if category.name == normalized
        )
    except StopIteration as exc:
        raise NajieQueryError(
            "未知大类",
            query=normalized,
            candidates=tuple(category.name for category in snapshot.categories),
        ) from exc


def _category_summary(
    snapshot: AssetSnapshot, category: AssetCategory
) -> NajieCategorySummary:
    entries = tuple(
        entry for entry in snapshot.entries if entry.category == category.name
    )
    subcategories = tuple(
        NajieSubcategorySummary(
            subcategory.name,
            sum(entry.subcategory == subcategory.name for entry in entries),
            sum(
                entry.quantity
                for entry in entries
                if entry.subcategory == subcategory.name
            ),
        )
        for subcategory in category.subcategories
    )
    return NajieCategorySummary(
        category.name,
        category.icon,
        len(entries),
        sum(entry.quantity for entry in entries),
        subcategories,
    )


def _sorted_entries(
    entries: tuple[AssetEntry, ...], rules: AssetSortRules
) -> tuple[AssetEntry, ...]:
    if entries and entries[0].category == "阵藏" and entries[0].grade_id == "05":
        return tuple(
            sorted(
                entries,
                key=lambda entry: (entry.updated_at, entry.instance_key),
                reverse=rules.holy_formation_newest_first,
            )
        )

    ordered = sorted(entries, key=lambda entry: entry.instance_key)
    ordered.sort(
        key=lambda entry: entry.content_id,
        reverse=rules.content_id_descending,
    )
    ordered.sort(
        key=lambda entry: int(entry.grade_id or 0),
        reverse=rules.grade_descending,
    )
    if rules.equipped_first:
        ordered.sort(key=lambda entry: bool(entry.equipped_slots), reverse=True)
    return tuple(ordered)


def _entry_view(entry: AssetEntry) -> NajieEntry:
    return NajieEntry(
        category=entry.category,
        content_id=entry.content_id,
        name=entry.name,
        grade_id=entry.grade_id,
        grade_name=entry.grade_name,
        quantity=entry.quantity,
        equipped_slots=entry.equipped_slots,
        material_total=entry.material_total,
        instance_id=entry.instance_key if entry.category == "武器" else "",
        stage=entry.stage if entry.category == "武器" else "",
        level=entry.level,
    )


__all__ = ["NajieFeature"]
