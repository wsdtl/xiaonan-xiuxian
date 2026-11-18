"""全局角色解析、会合校验与队伍核心编排。"""

from __future__ import annotations

import math
from datetime import datetime, timezone

from game.core.character import CharacterPublicProfile, CharacterService
from game.core.data import JsonDataService
from game.core.location import LocationError, LocationService
from game.core.player_state import PlayerStateService
from game.core.team import TeamError, TeamInvitation, TeamService

from .contracts import (
    TeamAction,
    TeamCopy,
    TeamEntry,
    TeamFeatureError,
    TeamInvitationView,
    TeamMemberView,
    TeamOperationResult,
    TeamPage,
)
from .presentation import actions, load_presentation


class TeamFeature:
    def __init__(
        self,
        data: JsonDataService,
        team: TeamService,
        character: CharacterService,
        location: LocationService,
        player_state: PlayerStateService,
    ) -> None:
        self._data = data
        self._team = team
        self._character = character
        self._location = location
        self._player_state = player_state
        self._copy: TeamCopy | None = None
        self._buttons = ()

    def initialize(self) -> None:
        if self._copy is not None:
            raise RuntimeError("队伍玩法微服务已经初始化")
        if not self._team.status().initialized:
            raise RuntimeError("队伍核心必须先于队伍玩法启动")
        self._copy, self._buttons = load_presentation(self._data)

    def copy(self) -> TeamCopy:
        if self._copy is None:
            raise RuntimeError("队伍玩法微服务尚未初始化")
        return self._copy

    def page_actions(self, value: TeamPage | str) -> tuple[TeamAction, ...]:
        """按页面取动作。传页名字符串时只取该页动作（格式错误页没有成员上下文）。"""

        self.copy()
        page = value if isinstance(value, str) else value.page
        result = actions(self._buttons, page)
        if isinstance(value, str):
            return result
        if len(value.members) >= value.maximum_players:
            return tuple(
                action for action in result if "invite" not in action.action_id
            )
        return result

    async def page(self, game_user_id: str, *, now: datetime | None = None) -> TeamPage:
        self.copy()
        current_time = _utc(now)
        try:
            membership = await self._team.membership(game_user_id)
            invitation = await self._team.pending_invitation(
                game_user_id, now=current_time
            )
        except TeamError as exc:
            raise TeamFeatureError(exc.code) from exc
        if membership is None:
            if invitation is not None and not invitation.expired:
                inviter = await self._profile(invitation.inviter_user_id)
                remaining = max(
                    1,
                    math.ceil(
                        (invitation.expires_at - current_time).total_seconds() / 60
                    ),
                )
                return TeamPage(
                    "待处理邀请",
                    self._team.status().maximum_players,
                    invitation=TeamInvitationView(inviter.name, remaining),
                )
            return TeamPage("未组队", self._team.status().maximum_players)
        profiles = await self._profiles(membership.team.member_user_ids)
        by_user = {profile.game_user_id: profile for profile in profiles}
        members = tuple(
            TeamMemberView(
                member,
                by_user[member].name,
                "队长" if member == membership.team.leader_user_id else "队员",
            )
            for member in membership.team.member_user_ids
        )
        return TeamPage(
            (
                "队长"
                if membership.game_user_id == membership.team.leader_user_id
                else "队员"
            ),
            self._team.status().maximum_players,
            members,
        )

    async def enter(
        self, game_user_id: str, request_id: str, raw_message: str
    ) -> TeamEntry:
        """解析队伍根命令；分支与参数合规只由本玩法判定。"""

        parts = str(raw_message or "").strip().split(maxsplit=1)
        if not parts:
            return TeamEntry("page", page=await self.page(game_user_id))
        action = parts[0]
        target = parts[1].strip() if len(parts) == 2 else ""
        if action == "邀请" and target:
            result = await self.invite(game_user_id, target, request_id)
        elif action == "接受" and not target:
            result = await self.accept(game_user_id, request_id)
        elif action == "拒绝" and not target:
            result = await self.reject(game_user_id, request_id)
        elif action == "离开" and not target:
            result = await self.leave(game_user_id, request_id)
        elif action == "请离" and target:
            result = await self.kick(game_user_id, target, request_id)
        elif action == "移交" and target:
            result = await self.transfer(game_user_id, target, request_id)
        elif action == "解散" and not target:
            result = await self.disband(game_user_id, request_id)
        else:
            return TeamEntry("format")
        return TeamEntry("operation", operation=result)

    async def _operation_replay(self, user: str, request: str, business: str, action: str, target: str = ""):
        try:
            profile = await self._resolve_invitee(user, target) if target else None
            parameters = {"目标": profile.game_user_id} if profile else {}
            saved = await self._team.committed_operation(user, request, business, parameters)
            if saved is None:
                return None
            target_id = str(saved.get("邀请者") or "")
            if business == "队伍邀请":
                target_id = str(saved["邀请结果"]["目标"])
            elif profile is not None:
                target_id = profile.game_user_id
            name = (await self._profile(target_id)).name if target_id else ""
            return TeamOperationResult(action, name, await self.page(user))
        except TeamError as exc:
            raise TeamFeatureError(exc.code) from exc

    async def invite(
        self, game_user_id: str, target: str, request_id: str
    ) -> TeamOperationResult:
        replay = await self._operation_replay(game_user_id, request_id, "队伍邀请", "邀请", target)
        if replay is not None:
            return replay
        await self._require_mutable(game_user_id)
        profile = await self._resolve_invitee(game_user_id, target)
        await self._require_mutable(profile.game_user_id, target=True)
        try:
            await self._team.invite(game_user_id, profile.game_user_id, request_id)
        except TeamError as exc:
            raise TeamFeatureError(exc.code) from exc
        return TeamOperationResult("邀请", profile.name, await self.page(game_user_id))

    async def accept(self, game_user_id: str, request_id: str) -> TeamOperationResult:
        replay = await self._operation_replay(game_user_id, request_id, "接受队伍邀请", "接受")
        if replay is not None:
            return replay
        await self._require_mutable(game_user_id)
        invitation = await self._active_invitation(game_user_id)
        inviter = await self._profile(invitation.inviter_user_id)
        profile = await self._profile(game_user_id)
        try:
            arrival = await self._location.plan_rendezvous(
                game_user_id, invitation.inviter_user_id, profile.realm_id)
        except LocationError as exc:
            raise TeamFeatureError("cannot_reach_leader") from exc
        try:
            await self._team.accept(game_user_id, request_id, arrival_operations=arrival)
        except TeamError as exc:
            raise TeamFeatureError(exc.code) from exc
        return TeamOperationResult("接受", inviter.name, await self.page(game_user_id))

    async def reject(self, game_user_id: str, request_id: str) -> TeamOperationResult:
        replay = await self._operation_replay(game_user_id, request_id, "拒绝队伍邀请", "拒绝")
        if replay is not None:
            return replay
        invitation = await self._active_invitation(game_user_id, allow_expired=True)
        inviter = await self._profile(invitation.inviter_user_id)
        try:
            await self._team.reject(game_user_id, request_id)
        except TeamError as exc:
            raise TeamFeatureError(exc.code) from exc
        return TeamOperationResult("拒绝", inviter.name, await self.page(game_user_id))

    async def leave(self, game_user_id: str, request_id: str) -> TeamOperationResult:
        replay = await self._operation_replay(game_user_id, request_id, "离开队伍", "离开")
        if replay is not None:
            return replay
        await self._require_mutable(game_user_id)
        try:
            await self._team.leave(game_user_id, request_id)
        except TeamError as exc:
            raise TeamFeatureError(exc.code) from exc
        return TeamOperationResult("离开", "", await self.page(game_user_id))

    async def kick(
        self, game_user_id: str, target: str, request_id: str
    ) -> TeamOperationResult:
        replay = await self._operation_replay(game_user_id, request_id, "请离队伍成员", "请离", target)
        if replay is not None:
            return replay
        await self._require_mutable(game_user_id)
        profile = await self._resolve_member(game_user_id, target)
        try:
            await self._team.kick(game_user_id, profile.game_user_id, request_id)
        except TeamError as exc:
            raise TeamFeatureError(exc.code) from exc
        return TeamOperationResult("请离", profile.name, await self.page(game_user_id))

    async def transfer(
        self, game_user_id: str, target: str, request_id: str
    ) -> TeamOperationResult:
        replay = await self._operation_replay(game_user_id, request_id, "移交队长", "移交", target)
        if replay is not None:
            return replay
        await self._require_mutable(game_user_id)
        profile = await self._resolve_member(game_user_id, target)
        try:
            await self._team.transfer(game_user_id, profile.game_user_id, request_id)
        except TeamError as exc:
            raise TeamFeatureError(exc.code) from exc
        return TeamOperationResult("移交", profile.name, await self.page(game_user_id))

    async def disband(self, game_user_id: str, request_id: str) -> TeamOperationResult:
        replay = await self._operation_replay(game_user_id, request_id, "解散队伍", "解散")
        if replay is not None:
            return replay
        await self._require_mutable(game_user_id)
        try:
            await self._team.disband(game_user_id, request_id)
        except TeamError as exc:
            raise TeamFeatureError(exc.code) from exc
        return TeamOperationResult("解散", "", await self.page(game_user_id))

    async def _active_invitation(
        self, game_user_id: str, *, allow_expired: bool = False
    ) -> TeamInvitation:
        try:
            invitation = await self._team.pending_invitation(game_user_id)
        except TeamError as exc:
            raise TeamFeatureError(exc.code) from exc
        if invitation is None:
            raise TeamFeatureError("invitation_missing")
        if invitation.expired and not allow_expired:
            raise TeamFeatureError("invitation_expired")
        return invitation

    async def _resolve_invitee(
        self, game_user_id: str, query: str
    ) -> CharacterPublicProfile:
        normalized = str(query or "").strip()
        if not normalized:
            raise TeamFeatureError("target_missing")
        # 邀请不限制距离：先按全局姓名找，也支持用户编号。
        found = await self._character.find_by_name(normalized)
        if found:
            profiles = await self._profiles((found,))
            if profiles:
                return profiles[0]
        profiles = await self._profiles((normalized,))
        if profiles:
            return profiles[0]
        raise TeamFeatureError("target_not_found")

    async def _resolve_member(
        self, game_user_id: str, query: str
    ) -> CharacterPublicProfile:
        normalized = str(query or "").strip()
        if not normalized:
            raise TeamFeatureError("target_missing")
        try:
            membership = await self._team.membership(game_user_id)
        except TeamError as exc:
            raise TeamFeatureError(exc.code) from exc
        if membership is None:
            raise TeamFeatureError("not_grouped")
        profiles = await self._profiles(membership.team.member_user_ids)
        exact_id = next(
            (profile for profile in profiles if profile.game_user_id == normalized),
            None,
        )
        if exact_id is not None:
            return exact_id
        matches = tuple(profile for profile in profiles if profile.name == normalized)
        if not matches:
            raise TeamFeatureError("target_not_member")
        if len(matches) > 1:
            raise TeamFeatureError("target_ambiguous")
        return matches[0]

    async def _require_mutable(
        self, game_user_id: str, *, target: bool = False
    ) -> None:
        guard = await self._player_state.authorize(game_user_id, self._team.state_guard_rule())
        if not guard.allowed:
            raise TeamFeatureError("target_busy" if target else "actor_busy")

    async def _profile(self, game_user_id: str) -> CharacterPublicProfile:
        profiles = await self._profiles((game_user_id,))
        if not profiles:
            raise TeamFeatureError("target_not_found")
        return profiles[0]

    async def _profiles(
        self, user_ids: tuple[str, ...]
    ) -> tuple[CharacterPublicProfile, ...]:
        profiles = await self._character.public_profiles(user_ids)
        if len(profiles) != len(user_ids):
            raise TeamFeatureError("team_changed")
        return profiles


def _utc(value: datetime | None) -> datetime:
    current = value or datetime.now(timezone.utc)
    if current.tzinfo is None:
        return current.replace(tzinfo=timezone.utc)
    return current.astimezone(timezone.utc)


__all__ = ["TeamFeature"]
