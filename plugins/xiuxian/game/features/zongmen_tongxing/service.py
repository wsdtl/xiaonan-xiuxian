"""宗门同行玩法：召集、主动加入和成员管理。"""

from __future__ import annotations

from .failures import (
    ActorBusy, CannotRemoveLeader, FellowshipConflict, FollowFull, FollowNotStarted, FollowUnknown, LeaderCannotLeave, NotFollowing, NotLeader, NotMember, NotSameLocation, TargetAmbiguous, TargetMissing, TargetNotFound, TargetNotFollowing,
)
from .contracts import (
    SectFollowAction,
    SectFollowEntry,
    SectFollowFeatureError,
    SectFollowMemberView,
    SectFollowPage,
    SectFollowResult,
)

from plugins.xiuxian.game.core.character import CharacterPublicProfile, CharacterService
from plugins.xiuxian.game.core.data import JsonDataService
from plugins.xiuxian.game.core.location import LocationService
from plugins.xiuxian.game.core.player_state import PlayerStateService
from plugins.xiuxian.game.core.sect import SectConflictError, SectService
from plugins.xiuxian.game.core.team import TeamService
from plugins.xiuxian.game.features.zongmen.service import load_profiles

from .presentation import actions, load_buttons


class SectFollowFeature:
    def __init__(
        self,
        data: JsonDataService,
        sect: SectService,
        character: CharacterService,
        location: LocationService,
        player_state: PlayerStateService,
        team: TeamService,
    ) -> None:
        self._data = data
        self._sect = sect
        self._character = character
        self._location = location
        self._player_state = player_state
        self._team = team
        self._buttons = None

    def initialize(self) -> None:
        if self._buttons is not None:
            raise RuntimeError("宗门同行玩法微服务已经初始化")
        if not self._sect.status().initialized:
            raise RuntimeError("宗门核心必须先于宗门同行玩法启动")
        self._buttons = load_buttons(self._data)

    def page_actions(self, page: str) -> tuple[SectFollowAction, ...]:
        if self._buttons is None:
            raise RuntimeError("宗门同行玩法微服务尚未初始化")
        return actions(self._buttons, page)

    async def page(self, game_user_id: str) -> SectFollowPage:
        member = await self._sect.membership(game_user_id)
        if member is None:
            raise NotMember()
        sect = await self._sect.sect(member.sect_id)
        if sect is None:
            raise FollowUnknown()
        group = await self._sect.follow(member.sect_id)
        if group is None:
            return SectFollowPage(
                "宗主未召集" if member.role == "宗主" else "等待召集",
                sect.name,
                maximum_members=self._sect.status().maximum_followers,
            )
        profiles = await load_profiles(
            self._character, group.member_user_ids, SectFollowFeatureError
        )
        names = {profile.game_user_id: profile.name for profile in profiles}
        if game_user_id == group.leader_user_id:
            page = "宗主"
        elif game_user_id in group.member_user_ids:
            page = "同行中"
        else:
            page = "可加入"
        return SectFollowPage(
            page,
            sect.name,
            names.get(group.leader_user_id, group.leader_user_id),
            tuple(
                SectFollowMemberView(
                    member_id,
                    names.get(member_id, member_id),
                    "宗主" if member_id == group.leader_user_id else "同行成员",
                )
                for member_id in group.member_user_ids
            ),
            self._sect.status().maximum_followers,
        )

    async def enter(
        self, game_user_id: str, request_id: str, raw_message: str
    ) -> SectFollowEntry:
        """解析宗门同行根命令；分支与参数合规只由本玩法判定。"""

        parts = str(raw_message or "").strip().split(maxsplit=1)
        if not parts:
            return SectFollowEntry("page", page=await self.page(game_user_id))
        action = parts[0]
        target = parts[1].strip() if len(parts) == 2 else ""
        if action == "召集" and not target:
            result = await self.assemble(game_user_id, request_id)
        elif action == "加入" and not target:
            result = await self.join(game_user_id, request_id)
        elif action == "离开" and not target:
            result = await self.leave(game_user_id, request_id)
        elif action == "请离" and target:
            result = await self.kick(game_user_id, target, request_id)
        elif action == "解散" and not target:
            result = await self.disband(game_user_id, request_id)
        else:
            return SectFollowEntry("format")
        return SectFollowEntry("result", result=result)

    async def _result_page(self, game_user_id: str) -> SectFollowPage | None:
        """操作事实独立于当前宗门；退宗后仍可返回已提交结果。"""
        try:
            return await self.page(game_user_id)
        except SectFollowFeatureError as exc:
            if not isinstance(exc, NotMember):
                raise
            return None

    async def _operation_replay(self, user, request, operation, action, target=""):
        profile = None
        if target:
            identifier = await self._character.find_by_name(target) or target
            profiles = await load_profiles(
                self._character, (identifier,), SectFollowFeatureError
            )
            if not profiles:
                raise TargetNotFound()
            profile = profiles[0]
        try:
            saved = await self._sect.committed_operation(user, request,
                {"操作": operation, "参数": {"target": profile.game_user_id} if profile else {}})
        except SectConflictError as exc:
            raise _follow_failure(exc.code) from exc
        return None if saved is None else SectFollowResult(action, profile.name if profile else "", await self._result_page(user))

    async def assemble(self, game_user_id: str, request_id: str) -> SectFollowResult:
        replay = await self._operation_replay(game_user_id, request_id, "assemble", "召集")
        if replay is not None:
            return replay
        await self._require_mutable(game_user_id)
        await self._require_not_in_team(game_user_id)
        try:
            await self._sect.assemble(game_user_id, request_id)
        except SectConflictError as exc:
            raise _follow_failure(exc.code) from exc
        return SectFollowResult("召集", "", await self._result_page(game_user_id))

    async def join(self, game_user_id: str, request_id: str) -> SectFollowResult:
        replay = await self._operation_replay(game_user_id, request_id, "join_follow", "加入")
        if replay is not None:
            return replay
        await self._require_mutable(game_user_id)
        await self._require_not_in_team(game_user_id)
        member = await self._sect.membership(game_user_id)
        if member is None:
            raise NotMember()
        group = await self._sect.follow(member.sect_id)
        if group is None:
            raise FollowNotStarted()
        await self._require_same_location(game_user_id, group.leader_user_id)
        try:
            await self._sect.join_follow(game_user_id, request_id)
        except SectConflictError as exc:
            raise _follow_failure(exc.code) from exc
        return SectFollowResult("加入", "", await self._result_page(game_user_id))

    async def leave(self, game_user_id: str, request_id: str) -> SectFollowResult:
        replay = await self._operation_replay(game_user_id, request_id, "leave_follow", "离开")
        if replay is not None:
            return replay
        await self._require_mutable(game_user_id)
        try:
            await self._sect.leave_follow(game_user_id, request_id)
        except SectConflictError as exc:
            raise _follow_failure(exc.code) from exc
        return SectFollowResult("离开", "", await self._result_page(game_user_id))

    async def kick(
        self, game_user_id: str, target: str, request_id: str
    ) -> SectFollowResult:
        replay = await self._operation_replay(game_user_id, request_id, "kick_follow", "请离", target)
        if replay is not None:
            return replay
        await self._require_mutable(game_user_id)
        profile = await self._resolve_follow_member(game_user_id, target)
        await self._require_mutable(profile.game_user_id)
        try:
            await self._sect.kick_follow(game_user_id, profile.game_user_id, request_id)
        except SectConflictError as exc:
            raise _follow_failure(exc.code) from exc
        return SectFollowResult("请离", profile.name, await self._result_page(game_user_id))

    async def disband(self, game_user_id: str, request_id: str) -> SectFollowResult:
        replay = await self._operation_replay(game_user_id, request_id, "disband_follow", "解散")
        if replay is not None:
            return replay
        await self._require_mutable(game_user_id)
        try:
            await self._sect.disband_follow(game_user_id, request_id)
        except SectConflictError as exc:
            raise _follow_failure(exc.code) from exc
        return SectFollowResult("解散", "", await self._result_page(game_user_id))

    async def _resolve_follow_member(
        self, game_user_id: str, query: str
    ) -> CharacterPublicProfile:
        membership = await self._sect.follow_membership(game_user_id)
        if membership is None:
            raise NotFollowing()
        normalized = str(query or "").strip()
        if not normalized:
            raise TargetMissing()
        profiles = await load_profiles(
            self._character, membership.member_user_ids, SectFollowFeatureError
        )
        exact = next(
            (value for value in profiles if value.game_user_id == normalized), None
        )
        if exact is not None:
            return exact
        matches = tuple(value for value in profiles if value.name == normalized)
        if not matches:
            raise TargetNotFollowing()
        if len(matches) > 1:
            raise TargetAmbiguous()
        return matches[0]

    async def _require_mutable(self, game_user_id: str) -> None:
        guard = await self._player_state.authorize(
            game_user_id, "自主空闲或休息且可行动"
        )
        if not guard.allowed:
            raise ActorBusy()

    async def _require_not_in_team(self, game_user_id: str) -> None:
        if await self._team.membership(game_user_id) is not None:
            raise FellowshipConflict()

    async def _require_same_location(self, first: str, second: str) -> None:
        first_location = await self._location.current(first)
        second_location = await self._location.current(second)
        if not self._location.same_place(first_location, second_location):
            raise NotSameLocation()


__all__ = ["SectFollowFeature"]

def _follow_failure(code: str):
    from .failures import (
        CannotRemoveLeader, FollowFull, FollowUnknown, LeaderCannotLeave,
        NotLeader, TargetNotFollowing,
    )

    if code == "follow_full":
        return FollowFull()
    if code == "not_leader":
        return NotLeader()
    if code == "follow_leader_cannot_leave":
        return LeaderCannotLeave()
    if code == "cannot_remove_leader":
        return CannotRemoveLeader()
    if code == "target_not_member":
        return TargetNotFollowing()
    return FollowUnknown()
