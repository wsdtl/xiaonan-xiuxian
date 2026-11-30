"""全局角色解析、会合校验与队伍核心编排。"""

from __future__ import annotations

import math
from datetime import datetime

from plugins.xiuxian.game.core.activity_shared import utc
from plugins.xiuxian.game.core.character import (
    CharacterPublicProfile,
    CharacterService,
    select_profile,
)
from plugins.xiuxian.game.core.data import JsonDataService
from plugins.xiuxian.game.core.location import LocationError, LocationService
from plugins.xiuxian.game.core.player_state import PlayerStateService
from plugins.xiuxian.game.core.team import TeamError, TeamInvitation, TeamService

from .contracts import (
    TeamAction,
    TeamEntry,
    TeamFeatureError,
    TeamInvitationView,
    TeamMemberView,
    TeamOperationResult,
    TeamPage,
)
from .failures import (
    AlreadyGrouped, ActorBusy, CannotInviteSelf, CannotReachLeader, CannotRemoveLeader, CannotTransferSelf, InvitationExpired, InvitationMissing, MemberCannotStart, NotGrouped, NotLeader, PendingInvitationExists, TargetAmbiguous, TargetBusy, TargetGrouped, MissingTarget, TargetNotFound, TargetNotMember, TeamChanged, TeamFull,
)
from .presentation import actions, load_buttons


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
        self._buttons = None

    def initialize(self) -> None:
        if self._buttons is not None:
            raise RuntimeError("队伍玩法微服务已经初始化")
        if not self._team.status().initialized:
            raise RuntimeError("队伍核心必须先于队伍玩法启动")
        self._buttons = load_buttons(self._data)

    def page_actions(self, value: TeamPage) -> tuple[TeamAction, ...]:
        if self._buttons is None:
            raise RuntimeError("队伍玩法微服务尚未初始化")
        result = actions(self._buttons, value.page)
        if len(value.members) >= value.maximum_players:
            return tuple(
                action for action in result if "invite" not in action.action_id
            )
        return result

    async def page(self, game_user_id: str, *, now: datetime | None = None) -> TeamPage:
        if self._buttons is None:
            raise RuntimeError("队伍玩法微服务尚未初始化")
        current_time = utc(now, naive="assume")
        try:
            membership = await self._team.membership(game_user_id)
            invitation = await self._team.pending_invitation(
                game_user_id, now=current_time
            )
        except TeamError as exc:
            raise _team_failure(exc.code) from exc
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
                    invitation=TeamInvitationView(invitation.inviter_user_id, inviter.name, remaining),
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
            raise _team_failure(exc.code) from exc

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
            raise _team_failure(exc.code) from exc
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
            raise CannotReachLeader() from exc
        try:
            await self._team.accept(game_user_id, request_id, arrival_operations=arrival)
        except TeamError as exc:
            raise _team_failure(exc.code) from exc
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
            raise _team_failure(exc.code) from exc
        return TeamOperationResult("拒绝", inviter.name, await self.page(game_user_id))

    async def leave(self, game_user_id: str, request_id: str) -> TeamOperationResult:
        replay = await self._operation_replay(game_user_id, request_id, "离开队伍", "离开")
        if replay is not None:
            return replay
        await self._require_mutable(game_user_id)
        try:
            await self._team.leave(game_user_id, request_id)
        except TeamError as exc:
            raise _team_failure(exc.code) from exc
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
            raise _team_failure(exc.code) from exc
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
            raise _team_failure(exc.code) from exc
        return TeamOperationResult("移交", profile.name, await self.page(game_user_id))

    async def disband(self, game_user_id: str, request_id: str) -> TeamOperationResult:
        replay = await self._operation_replay(game_user_id, request_id, "解散队伍", "解散")
        if replay is not None:
            return replay
        await self._require_mutable(game_user_id)
        try:
            await self._team.disband(game_user_id, request_id)
        except TeamError as exc:
            raise _team_failure(exc.code) from exc
        return TeamOperationResult("解散", "", await self.page(game_user_id))

    async def _active_invitation(
        self, game_user_id: str, *, allow_expired: bool = False
    ) -> TeamInvitation:
        try:
            invitation = await self._team.pending_invitation(game_user_id)
        except TeamError as exc:
            raise _team_failure(exc.code) from exc
        if invitation is None:
            raise InvitationMissing()
        if invitation.expired and not allow_expired:
            raise InvitationExpired()
        return invitation

    async def _resolve_invitee(
        self, game_user_id: str, query: str
    ) -> CharacterPublicProfile:
        normalized = str(query or "").strip()
        if not normalized:
            raise MissingTarget()
        # 邀请不限制距离：先按全局姓名找，也支持用户编号。
        found = await self._character.find_by_name(normalized)
        if found:
            profiles = await self._profiles((found,))
            if profiles:
                return profiles[0]
        profiles = await self._profiles((normalized,))
        if profiles:
            return profiles[0]
        raise TargetNotFound()

    async def _resolve_member(
        self, game_user_id: str, query: str
    ) -> CharacterPublicProfile:
        normalized = str(query or "").strip()
        if not normalized:
            raise MissingTarget()
        try:
            membership = await self._team.membership(game_user_id)
        except TeamError as exc:
            raise _team_failure(exc.code) from exc
        if membership is None:
            raise NotGrouped()
        profiles = await self._profiles(membership.team.member_user_ids)
        return select_profile(
            profiles,
            normalized,
            error=TeamFeatureError,
            missing="target_missing",
            not_found="target_not_member",
            ambiguous="target_ambiguous",
        )

    async def _require_mutable(
        self, game_user_id: str, *, target: bool = False
    ) -> None:
        guard = await self._player_state.authorize(game_user_id, self._team.state_guard_rule())
        if not guard.allowed:
            raise TargetBusy() if target else ActorBusy()

    async def _profile(self, game_user_id: str) -> CharacterPublicProfile:
        profiles = await self._profiles((game_user_id,))
        if not profiles:
            raise TargetNotFound()
        return profiles[0]

    async def _profiles(
        self, user_ids: tuple[str, ...]
    ) -> tuple[CharacterPublicProfile, ...]:
        profiles = await self._character.public_profiles(user_ids)
        if len(profiles) != len(user_ids):
            raise TeamChanged()
        return profiles


__all__ = ["TeamFeature"]


def _team_failure(code: str):
    from .failures import (
        AlreadyGrouped, CannotInviteSelf, CannotRemoveLeader, CannotTransferSelf,
        InvitationExpired, InvitationMissing, MemberCannotStart, NotGrouped,
        NotLeader, PendingInvitationExists, TargetAmbiguous, TargetBusy,
        TargetGrouped, MissingTarget, TargetNotFound, TargetNotMember,
        TeamChanged, TeamFull,
    )
    mapping = {
        "target_missing": MissingTarget,
        "target_not_found": TargetNotFound,
        "target_ambiguous": TargetAmbiguous,
        "cannot_invite_self": CannotInviteSelf,
        "target_busy": TargetBusy,
        "actor_busy": lambda: TeamChanged(),
        "not_grouped": NotGrouped,
        "already_grouped": AlreadyGrouped,
        "target_grouped": TargetGrouped,
        "not_leader": NotLeader,
        "target_not_member": TargetNotMember,
        "cannot_remove_leader": CannotRemoveLeader,
        "cannot_transfer_self": CannotTransferSelf,
        "team_full": TeamFull,
        "pending_invitation_exists": PendingInvitationExists,
        "invitation_missing": InvitationMissing,
        "invitation_expired": InvitationExpired,
        "member_cannot_start": MemberCannotStart,
    }
    return mapping.get(code, TeamChanged)()
