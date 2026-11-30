"""宗门关系玩法：解析目标、校验同处和生成宗门页面。"""

from __future__ import annotations

from plugins.xiuxian.game.core.data import JsonDataService
from .contracts import (
    SectAction,
    SectEntry,
    SectFeatureError,
    SectMemberView,
    SectOperationResult,
    SectPage,
)

import math
from datetime import datetime, timezone

from plugins.xiuxian.game.core.character import (
    CharacterPublicProfile,
    CharacterService,
    CharacterStateError,
    select_profile,
)
from plugins.xiuxian.game.core.location import LocationService
from plugins.xiuxian.game.core.player_state import PlayerStateService
from plugins.xiuxian.game.core.sect import (
    InvitationMissing,
    NotMember,
    NotSurface,
    SectChanged,
    SectConflictError,
    SectFailure,
    SectService,
    TargetBusy,
    TargetMissing,
    TargetNotFound,
)
from plugins.xiuxian.game.core.sect_progress import SectProgressService
from plugins.xiuxian.game.core.database import StateMutation
from plugins.xiuxian.game.core.world import WorldService

from .presentation import actions, load_presentation


async def load_profiles(
    character: CharacterService,
    user_ids: tuple[str, ...],
    error: type[Exception],
) -> tuple[CharacterPublicProfile, ...]:
    """批量读取公开档案；数量对不上说明宗门成员已经变化。"""

    profiles = await character.public_profiles(user_ids)
    if len(profiles) != len(user_ids):
        raise error("sect_changed")
    return profiles


async def require_cave(
    sect: SectService,
    location: LocationService,
    game_user_id: str,
    *,
    error: type[Exception],
    facility: str,
    error_kinds: bool = False,
) -> None:
    """要求已入宗且当前位于本宗芥子空间。"""

    member = await sect.membership(game_user_id)
    if member is None:
        if error_kinds:
            raise error(kind="未入宗门")
        raise error("尚未加入宗门")
    current_sect = await sect.sect(member.sect_id)
    current = await location.current(game_user_id)
    if (
        current_sect is None
        or current.space_type != "芥子空间"
        or current.space_id != current_sect.space_id
    ):
        if error_kinds:
            raise error(kind="园区限制")
        raise error(f"只有在本宗芥子空间才能使用{facility}")


class SectFeature:
    def __init__(
        self,
        data: JsonDataService,
        sect: SectService,
        character: CharacterService,
        location: LocationService,
        world: WorldService,
        player_state: PlayerStateService,
        progress: SectProgressService | None = None,
    ) -> None:
        self._data = data
        self._sect = sect
        self._character = character
        self._location = location
        self._world = world
        self._player_state = player_state
        self._progress = progress
        self._buttons = None

    def initialize(self) -> None:
        if self._buttons is not None:
            raise RuntimeError("宗门玩法微服务已经初始化")
        if not self._sect.status().initialized:
            raise RuntimeError("宗门核心必须先于宗门玩法启动")
        self._buttons = load_presentation(self._data)

    def page_actions(self, page: str) -> tuple[SectAction, ...]:
        if self._buttons is None:
            raise RuntimeError("宗门玩法微服务尚未初始化")
        return actions(self._buttons, page)

    async def page(self, game_user_id: str, *, now: datetime | None = None) -> SectPage:
        invitation = await self._sect.pending_invitation(game_user_id, now=now)
        member = await self._sect.membership(game_user_id)
        if member is None:
            if invitation is not None and not invitation.expired:
                current = now or datetime.now(timezone.utc)
                remaining = max(
                    1, math.ceil((invitation.expires_at - current).total_seconds() / 60)
                )
                inviter = await self._profile(invitation.inviter_user_id)
                return SectPage(
                    "待处理邀请",
                    invitation_name=invitation.sect_name,
                    invitation_inviter_name=inviter.name,
                    invitation_minutes=remaining,
                )
            return SectPage("未加入")
        sect = await self._sect.sect(member.sect_id)
        if sect is None:
            raise SectChanged()
        members = await self._sect.members(member.sect_id)
        profiles = await self._character.public_profiles(
            tuple(value.game_user_id for value in members)
        )
        names = {value.game_user_id: value.name for value in profiles}
        progress = (
            await self._progress.snapshot(member.sect_id) if self._progress else None
        )
        return SectPage(
            member.role,
            sect.name,
            names.get(sect.leader_user_id, sect.leader_user_id),
            f"芥子空间 · {sect .space_name }",
            sect.space_id,
            space_name=sect.space_name,
            members=tuple(
                SectMemberView(
                    value.game_user_id,
                    names.get(value.game_user_id, value.game_user_id),
                    value.role,
                )
                for value in members
            ),
            sect_level=progress.level if progress else 0,
            maximum_sect_level=progress.maximum_level if progress else 0,
            total_contribution=progress.total_contribution if progress else 0,
            next_level_contribution=(
                progress.next_level_contribution if progress else None
            ),
            remaining_contribution=(
                progress.remaining_contribution if progress else None
            ),
            production_multiplier=progress.production_multiplier if progress else 1.0,
            gathering_multiplier=progress.gathering_multiplier if progress else 1.0,
            facility_cost_multiplier=(
                progress.facility_cost_multiplier if progress else 1.0
            ),
        )

    async def enter(
        self, game_user_id: str, request_id: str, raw_message: str
    ) -> SectEntry:
        """解析宗门根命令；分支与参数合规只由本玩法判定。"""

        parts = str(raw_message or "").strip().split(maxsplit=2)
        if not parts:
            return SectEntry("page", page=await self.page(game_user_id))
        action = parts[0]
        target = parts[1].strip() if len(parts) >= 2 else ""
        extra = parts[2].strip() if len(parts) == 3 else ""
        if action == "创建" and target and not extra:
            result = await self.create(game_user_id, request_id, target)
        elif action == "邀请" and target and not extra:
            result = await self.invite(game_user_id, target, request_id)
        elif action == "拒绝" and not target:
            result = await self.reject(game_user_id, request_id)
        elif action == "逐出" and target and not extra:
            result = await self.kick(game_user_id, target, request_id)
        elif action == "任命长老" and target and not extra:
            result = await self.appoint_elder(game_user_id, target, request_id)
        elif action == "罢免长老" and target and not extra:
            result = await self.remove_elder(game_user_id, target, request_id)
        elif action == "转让" and target and not extra:
            result = await self.transfer(game_user_id, target, request_id)
        elif action == "解散" and not target:
            result = await self.disband(game_user_id, request_id)
        else:
            return SectEntry("format")
        return SectEntry("operation", operation=result)

    async def _operation_replay(self, user, request, operation, action, *, target="", name=""):
        try:
            profile = await self._resolve_nearby(user, target) if target else None
            parameters = {"target": profile.game_user_id} if profile else {"name": name} if operation == "create" else {}
            saved = await self._sect.committed_operation(user, request,
                {"操作": operation, "参数": parameters}, inferred_anchor=operation == "create")
            if saved is None:
                return None
            display = profile.name if profile else ""
            if operation in {"create", "accept"}:
                display = str(saved["宗门结果"]["名称"])
            elif operation == "reject":
                display = (await self._profile(str(saved["邀请者"]))).name
            return SectOperationResult(action, display, await self.page(user))
        except SectFailure:
            raise
        except SectConflictError as exc:
            raise SectChanged() from exc

    async def create(
        self, game_user_id: str, request_id: str, name: str
    ) -> SectOperationResult:
        replay = await self._operation_replay(game_user_id, request_id, "create", "创建", name=name)
        if replay is not None:
            return replay
        current = await self._location.current(game_user_id)
        if current.space_type != "地表":
            raise NotSurface()
        try:
            sect = await self._sect.create(game_user_id, request_id, name, current.xy)
        except SectFailure:
            raise
        except SectConflictError as exc:
            raise SectChanged() from exc
        return SectOperationResult("创建", sect.name, await self.page(game_user_id))

    async def invite(
        self, game_user_id: str, target: str, request_id: str
    ) -> SectOperationResult:
        replay = await self._operation_replay(game_user_id, request_id, "invite", "邀请", target=target)
        if replay is not None:
            return replay
        profile = await self._resolve_nearby(game_user_id, target)
        await self._require_mutable(profile.game_user_id)
        try:
            await self._sect.invite(game_user_id, profile.game_user_id, request_id)
        except SectFailure:
            raise
        except SectConflictError as exc:
            raise SectChanged() from exc
        return SectOperationResult("邀请", profile.name, await self.page(game_user_id))

    async def accept(self, game_user_id: str, request_id: str) -> SectOperationResult:
        replay = await self._operation_replay(game_user_id, request_id, "accept", "接受")
        if replay is not None:
            return replay
        invitation = await self._sect.pending_invitation(game_user_id)
        if invitation is None:
            raise InvitationMissing()
        try:
            await self._sect.accept(game_user_id, request_id)
        except SectFailure:
            raise
        except SectConflictError as exc:
            raise SectChanged() from exc
        return SectOperationResult(
            "接受", invitation.sect_name, await self.page(game_user_id)
        )

    async def reject(self, game_user_id: str, request_id: str) -> SectOperationResult:
        replay = await self._operation_replay(game_user_id, request_id, "reject", "拒绝")
        if replay is not None:
            return replay
        invitation = await self._sect.pending_invitation(game_user_id)
        if invitation is None:
            raise InvitationMissing()
        inviter = await self._profile(invitation.inviter_user_id)
        try:
            await self._sect.reject(game_user_id, request_id)
        except SectFailure:
            raise
        except SectConflictError as exc:
            raise SectChanged() from exc
        return SectOperationResult("拒绝", inviter.name, await self.page(game_user_id))

    async def leave(self, game_user_id: str, request_id: str) -> SectOperationResult:
        replay = await self._operation_replay(game_user_id, request_id, "leave", "退出")
        if replay is not None:
            return replay
        try:
            operations = await self._plan_clear_borrowed(game_user_id)
            await self._sect.leave(game_user_id, request_id, operations=operations)
        except SectFailure:
            raise
        except SectConflictError as exc:
            raise SectChanged() from exc
        return SectOperationResult("退出", "", await self.page(game_user_id))

    async def kick(
        self, game_user_id: str, target: str, request_id: str
    ) -> SectOperationResult:
        replay = await self._operation_replay(game_user_id, request_id, "kick", "逐出", target=target)
        if replay is not None:
            return replay
        member = await self._resolve_member(game_user_id, target)
        try:
            operations = await self._plan_clear_borrowed(member.game_user_id)
            await self._sect.kick(game_user_id, member.game_user_id, request_id, operations=operations)
        except SectFailure:
            raise
        except SectConflictError as exc:
            raise SectChanged() from exc
        return SectOperationResult("逐出", member.name, await self.page(game_user_id))

    async def transfer(
        self, game_user_id: str, target: str, request_id: str
    ) -> SectOperationResult:
        replay = await self._operation_replay(game_user_id, request_id, "transfer", "转让", target=target)
        if replay is not None:
            return replay
        member = await self._resolve_member(game_user_id, target)
        try:
            await self._sect.transfer(game_user_id, member.game_user_id, request_id)
        except SectFailure:
            raise
        except SectConflictError as exc:
            raise SectChanged() from exc
        return SectOperationResult("转让", member.name, await self.page(game_user_id))

    async def appoint_elder(
        self, game_user_id: str, target: str, request_id: str
    ) -> SectOperationResult:
        replay = await self._operation_replay(game_user_id, request_id, "appoint_elder", "任命长老", target=target)
        if replay is not None:
            return replay
        member = await self._resolve_member(game_user_id, target)
        try:
            await self._sect.appoint_elder(
                game_user_id, member.game_user_id, request_id
            )
        except SectFailure:
            raise
        except SectConflictError as exc:
            raise SectChanged() from exc
        return SectOperationResult(
            "任命长老", member.name, await self.page(game_user_id)
        )

    async def remove_elder(
        self, game_user_id: str, target: str, request_id: str
    ) -> SectOperationResult:
        replay = await self._operation_replay(game_user_id, request_id, "remove_elder", "罢免长老", target=target)
        if replay is not None:
            return replay
        member = await self._resolve_member(game_user_id, target)
        try:
            await self._sect.remove_elder(game_user_id, member.game_user_id, request_id)
        except SectFailure:
            raise
        except SectConflictError as exc:
            raise SectChanged() from exc
        return SectOperationResult(
            "罢免长老", member.name, await self.page(game_user_id)
        )

    async def disband(self, game_user_id: str, request_id: str) -> SectOperationResult:
        replay = await self._operation_replay(game_user_id, request_id, "disband", "解散")
        if replay is not None:
            return replay
        member = await self._sect.membership(game_user_id)
        if member is None:
            raise NotMember()
        sect = await self._sect.sect(member.sect_id)
        if sect is None:
            raise SectChanged()
        members = await self._sect.members(member.sect_id)
        try:
            operations = []
            for value in members:
                operations.extend(await self._plan_clear_borrowed(value.game_user_id))
            await self._sect.disband(
                game_user_id, request_id, operations=operations, expected_version=sect.version
            )
        except SectFailure:
            raise
        except SectConflictError as exc:
            raise SectChanged() from exc
        return SectOperationResult("解散", "", await self.page(game_user_id))

    async def _plan_clear_borrowed(self, game_user_id: str) -> tuple[StateMutation, ...]:
        """人物核心规划还原，由宗门关系变更的同一事务提交。"""
        try:
            plan = await self._character.plan_restore_borrowed(game_user_id)
        except CharacterStateError as exc:
            raise SectChanged() from exc
        return plan.operations

    async def _resolve_nearby(
        self, game_user_id: str, query: str
    ) -> CharacterPublicProfile:
        normalized = str(query or "").strip()
        if not normalized:
            raise TargetMissing()
        found = await self._character.find_by_name(normalized)
        if found:
            profiles = await load_profiles(
                self._character, (found,), SectFeatureError
            )
            if profiles:
                return profiles[0]
        profiles = await load_profiles(
            self._character, (normalized,), SectFeatureError
        )
        if profiles:
            return profiles[0]
        raise TargetNotFound()

    async def _resolve_member(
        self, game_user_id: str, query: str
    ) -> CharacterPublicProfile:
        member = await self._sect.membership(game_user_id)
        if member is None:
            raise NotMember()
        normalized = str(query or "").strip()
        if not normalized:
            raise TargetMissing()
        profiles = await load_profiles(
            self._character,
            tuple(
                value.game_user_id for value in await self._sect.members(member.sect_id)
            ),
            SectFeatureError,
        )
        return select_profile(
            profiles,
            normalized,
            error=SectFeatureError,
            missing="target_missing",
            not_found="target_not_member",
            ambiguous="target_ambiguous",
        )

    async def _profile(self, game_user_id: str) -> CharacterPublicProfile:
        profiles = await load_profiles(
            self._character, (game_user_id,), SectFeatureError
        )
        return profiles[0]

    async def _require_mutable(self, game_user_id: str) -> None:
        result = await self._player_state.authorize(
            game_user_id, "自主空闲或休息且可行动"
        )
        if not result.allowed:
            raise TargetBusy()


__all__ = ["SectFeature"]
