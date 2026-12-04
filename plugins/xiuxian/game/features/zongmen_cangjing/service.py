"""藏经阁查询和借阅编排。"""

from __future__ import annotations

from collections.abc import Mapping
from math import ceil

from plugins.xiuxian.game.core.sect_library import (
    SectBorrowResult,
    SectLibraryConflictError,
    SectLibraryError,
    SectLibraryMembershipError,
    SectLibraryService,
    SectTechniqueLookupError,
)
from plugins.xiuxian.game.core.character import CharacterCultivationError, CharacterService, CharacterStateError
from plugins.xiuxian.game.core.data import (
    JsonDataService,
    nonempty_text,
    positive_int,
)
from plugins.xiuxian.game.core.location import LocationError, LocationService
from plugins.xiuxian.game.core.player_state import PlayerStateService, PlayerStateError
from plugins.xiuxian.game.core.database import LocationMutation
from plugins.xiuxian.game.core.sect import SectService
from plugins.xiuxian.game.features.sect_facility_buttons import project_dungeon_buttons
from plugins.xiuxian.game.core.data import require_mapping
from ...core.service_base import InitializedService

from ..sect_access import require_cave
from .failures import (
    LibraryRequestConflict, LibraryStateChanged, LibraryUnknown, TechniqueLookup,
    BranchSyntax, BorrowSyntax, DuplicateTechnique, LibraryFailure, NoSlot,
    NotMember, PageInvalid, ParkRestriction, SlotInvalid, SlotOverLimit, StateLimited,
)
from .contracts import (
    CangjingAction,
    CangjingEntry,
    CangjingFeatureError,
    CangjingPage,
)


class CangjingFeature(InitializedService):
    """只编排藏经阁核心，不拥有功法或宗门关系。"""

    def __init__(
        self,
        data: JsonDataService,
        library: SectLibraryService,
        sect: SectService,
        character: CharacterService,
        location: LocationService,
        player_state: PlayerStateService,
    ) -> None:
        super().__init__(
            "藏经阁玩法尚未初始化",
            "藏经阁玩法已经初始化",
        )
        self._data = data
        self._library = library
        self._sect = sect
        self._character = character
        self._location = location
        self._player_state = player_state
        self._buttons: tuple[Mapping[str, str], ...] = ()
        self._page_limit = 0
        self._guard_rule = ""

    def initialize(self) -> None:
        self._require_uninitialized()
        if not self._library.status().initialized:
            raise RuntimeError("藏经阁核心必须先于藏经阁玩法启动")
        rule = require_mapping(
            self._data.dataset("藏经阁借阅规则").get("藏经阁"), "藏经阁规则"
        )
        borrowing = require_mapping(rule.get("借阅"), "藏经阁.借阅")
        self._page_limit = self._data.page_limit()
        self._guard_rule = nonempty_text(
            borrowing.get("状态守卫"), "藏经阁.借阅.状态守卫"
        )
        self._buttons = project_dungeon_buttons(
            self._data.dataset("藏经阁页面按钮").get("按钮"), "藏经阁按钮"
        )

        self._initialized = True

    def page_actions(self, value: CangjingPage) -> tuple[CangjingAction, ...]:
        variables = {"上一页": str(value.page - 1), "下一页": str(value.page + 1)}
        conditions = {""}
        if value.page > 1:
            conditions.add("有上一页")
        if value.page < value.page_count:
            conditions.add("有下一页")
        return tuple(
            CangjingAction(
                button["编号"],
                button["条件"],
                button["命令"].format_map(variables),
                button["行为"],
                button["样式"],
            )
            for button in self._buttons
            if button["条件"] in conditions
        )

    async def enter(
        self, game_user_id: str, request_id: str, raw_message: str
    ) -> CangjingEntry:
        """解析藏经阁根命令；分支与参数合规只由本玩法判定。"""

        parts = str(raw_message or "").strip().split(maxsplit=1)
        if not parts:
            return CangjingEntry(page=await self.page(game_user_id, 1))
        action = parts[0]
        rest = parts[1].strip() if len(parts) > 1 else ""
        if action.isdecimal():
            page = _positive_parameter(action, PageInvalid)
            return CangjingEntry(page=await self.page(game_user_id, page))
        if action != "借阅":
            raise BranchSyntax()
        words = rest.split()
        if not words or len(words) > 2:
            raise BorrowSyntax()
        identifier = words[0]
        if len(words) == 1:
            slots = await self.borrow_slots(game_user_id)
            if slots < 1:
                raise NoSlot()
            try:
                technique = await self._library.resolve_technique(game_user_id, identifier)
            except SectLibraryError as exc:
                raise _borrow_error(exc) from exc
            return CangjingEntry(technique=technique, slots=slots)
        slot = _positive_parameter(words[1], SlotInvalid)
        return CangjingEntry(
            borrowed=await self.borrow(game_user_id, request_id, identifier, slot),
        )

    async def borrow_slots(self, game_user_id: str) -> int:
        """先确认在洞天且可行动，再返回可借入的功法槽数量。"""

        if not self._initialized:
            raise RuntimeError("藏经阁玩法尚未初始化")
        await self._require_cave(game_user_id)
        result = await self._player_state.authorize(game_user_id, self._guard_rule)
        if not result.allowed:
            raise StateLimited()
        return int(self._character.assembly_limits().get("功法", 0))

    async def page(self, game_user_id: str, page: int = 1) -> CangjingPage:
        await self._require_cave(game_user_id)
        page_number = positive_int(page, "藏经阁页码", CangjingFeatureError)
        try:
            view = await self._library.view(game_user_id)
        except SectLibraryError as exc:
            raise _borrow_error(exc) from exc
        page_count = max(1, ceil(len(view.techniques) / self._page_limit))
        current = min(page_number, page_count)
        offset = (current - 1) * self._page_limit
        return CangjingPage(
            current,
            page_count,
            len(view.techniques),
            view.techniques[offset : offset + self._page_limit],
        )

    async def _require_cave(self, game_user_id: str) -> None:
        try:
            await require_cave(
                self._sect, self._location, game_user_id,
                error=CangjingFeatureError,
            )
        except LocationError as exc:
            raise LibraryUnknown() from exc

    async def borrow(
        self, game_user_id: str, request_id: str, identifier: str, slot: int
    ) -> SectBorrowResult:
        try:
            replay = await self._library.replay_borrow(
                game_user_id, request_id, identifier, slot
            )
            if replay is not None:
                return replay
            guards = await self._player_state.plan_guard(game_user_id, self._guard_rule)
            location = await self._location.current(game_user_id)
            target = await self._library.borrow_target(game_user_id, identifier, slot)
            sect = await self._sect.sect(target.member.sect_id)
            if (
                sect is None
                or location.space_type != "芥子空间"
                or location.space_id != sect.space_id
            ):
                raise ParkRestriction()
            plan = await self._character.plan_borrow_slot(
                game_user_id,
                slot,
                target.technique.content_id,
                target.technique.grade_id,
                target.member.sect_id,
            )
            operations = self._player_state.merge_guard(guards, plan.operations)
            return await self._library.commit_borrow(
                game_user_id,
                request_id,
                identifier,
                target,
                slot,
                (
                    *operations,
                    LocationMutation(
                        game_user_id,
                        location.xy,
                        location.version,
                        location.space_type,
                        location.space_id,
                        check_only=True,
                    ),
                ),
            )
        except (CharacterStateError, SectLibraryError, PlayerStateError, LocationError) as exc:
            try:
                replay = await self._library.replay_borrow(
                    game_user_id, request_id, identifier, slot
                )
            except SectLibraryError as replay_error:
                raise _borrow_error(replay_error) from replay_error
            if replay is not None:
                return replay
            raise _borrow_error(exc) from exc


def _positive_parameter(value: str, error: type[LibraryFailure]) -> int:
    try:
        number = int(value) if value.isdecimal() else 0
    except ValueError:
        number = 0
    if number < 1:
        raise error()
    return number


def _borrow_error(error: Exception) -> CangjingFeatureError:
    if isinstance(error, SectTechniqueLookupError):
        return TechniqueLookup(error.query, error.matches)
    if isinstance(error, SectLibraryMembershipError):
        return NotMember()
    if isinstance(error, SectLibraryConflictError):
        return LibraryRequestConflict() if error.request_conflict else LibraryStateChanged()
    if isinstance(error, PlayerStateError):
        return StateLimited()
    if isinstance(error, CharacterCultivationError) and error.reason in {"槽位超限", "功法重复"}:
        if error.reason == "槽位超限":
            return SlotOverLimit()
        return DuplicateTechnique()
    return LibraryUnknown()


__all__ = ["CangjingFeature"]
