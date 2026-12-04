"""命令框架守卫所需的游戏准入判断。"""

from dataclasses import dataclass

from launch import C, logger
from plugins.xiuxian.game.core.database import DatabaseService
from plugins.xiuxian.game.core.hosting import HostingService
from plugins.xiuxian.game.core.player_state import (
    PlayerStateService,
    PlayerStateSnapshot,
    StateGuardFailure,
    StateGuardFailureKind,
)


@dataclass(frozen=True)
class AccessResult:
    reason: str = ""
    failures: tuple[StateGuardFailure, ...] = ()
    allowed: bool = False
    fixed: bool = False


def _hosting_from_snapshot(snapshot: PlayerStateSnapshot | None) -> bool:
    """快照里「控制」槽为「托管中」即为托管；没有快照按非托管。

    畸形快照照常抛 KeyError / AttributeError：准入守卫靠外层异常路径失败即拒绝，
    需要「读不到按非托管」的调用方用 is_hosting。
    """

    if snapshot is None:
        return False
    return snapshot.states["控制"].name == "托管中"


class CommandAdmission:
    """命令入口共用的回放、托管与人物状态准入。"""

    def __init__(
        self, database: DatabaseService, player_state: PlayerStateService, hosting: HostingService
    ) -> None:
        self._database = database
        self._player_state = player_state
        self._hosting = hosting

    async def is_hosting(self, game_user_id: str) -> bool:
        """读玩家状态快照判断是否托管中；读不到状态按非托管。"""

        try:
            snapshot = await self._player_state.current(game_user_id)
        except Exception:  # noqa: BLE001 - 读不到状态就按非托管处理
            return False
        try:
            return _hosting_from_snapshot(snapshot)
        except (KeyError, AttributeError):
            return False

    async def authorize_command(
        self,
        *,
        game_user_id: str,
        request_id: str,
        rule_name: str,
        hosting_metadata: object,
    ) -> AccessResult:
        if rule_name != "始终可用" and request_id:
            try:
                committed = await self._database.committed_transaction(game_user_id, request_id)
            except Exception as error:  # noqa: BLE001 - 读不到原请求事实就拒绝执行
                logger.opt(exception=error).warning("读取原请求事实失败,拒绝执行")
                return AccessResult("检查失败", fixed=True)
            if committed is not None:
                # 只跳过当前准入；业务入口仍须核验原操作、目标和参数，不能重新执行。
                return AccessResult(allowed=True)
        snapshot = None
        if isinstance(hosting_metadata, dict):
            try:
                snapshot = await self._player_state.current(game_user_id)
            except Exception as error:  # noqa: BLE001 - 读不到原请求事实就拒绝执行
                logger.opt(colors=True, exception=error).warning(
                    C.warn("读取玩家状态失败,跳过托管检查") + f" user_id={game_user_id}"
                )
        try:
            if isinstance(hosting_metadata, dict) and _hosting_from_snapshot(snapshot):
                phase = str(hosting_metadata.get("phase") or "")
                activity = str(hosting_metadata.get("activity") or "")
                allowed = await self._hosting.authorize_execution(
                    game_user_id=game_user_id,
                    request_id=request_id,
                    activity=activity,
                    phase=phase,
                )
                # 托管计划自己发起的步骤放行；玩家手动发“开始/进度”命令时，
                # 只有当前行为已经在该活动里才允许——那是查进度，不是另起一局。
                # 手动“结束”仍只允许计划发起，避免绕过托管提前结算。
                viewing = (
                    phase == "start"
                    and self._hosting.matches_activity_state(
                        activity, snapshot.states["行为"].state_id
                    )
                )
                if allowed or viewing:
                    return AccessResult(allowed=True)
                return AccessResult("托管限制", fixed=True)
            result = await self._player_state.authorize(game_user_id, rule_name)
        except Exception as error:  # noqa: BLE001 - guard failures must fail closed
            # 失败即拒绝是对的，但不能像以前那样把异常吞掉：库里一旦读不出状态，服务端
            # 日志里必须留下原文，否则只能看到一句「请稍后重试」而查不到真正原因。
            logger.opt(colors=True, exception=error).warning(
                C.warn("状态守卫失败,按失败即拒绝处理")
                + f" user_id={game_user_id } rule={rule_name }"
            )
            return AccessResult("检查失败", fixed=True)
        return AccessResult(result.reason, result.failures, result.allowed)


__all__ = ["AccessResult", "CommandAdmission", "StateGuardFailure", "StateGuardFailureKind"]
