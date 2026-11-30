"""启动恢复：清理没有进程内 timer 的主动活动。

主动采药/采矿/探险/闭关的到点任务是 asyncio 内存任务；进程重启后任务丢失。
启动时只把仍在这些主动行为、且不处于托管中的玩家退回空闲；不补结算、不补奖励。
托管计划有独立的持久化调度器，由托管 runtime 恢复，不能在这里清掉。
"""

from __future__ import annotations

from launch import OnEvent, logger
from launch.log import C

from plugins.xiuxian.game.core.database import TransactionCommand
from plugins.xiuxian.game.core.player_state import STATE_TYPE, StateTransitionCommand

#: 四个主动活动的行为状态；与 data/玩法/行动/*/规则/*.json 的“行为状态”一致。
_ACTIVE_BEHAVIOR_IDS = frozenset({"520010", "520011", "520004", "520003"})
#: 所有四类行为的“结束后”都是空闲；仍按状态实体读取，避免把别的行为误清。
_IDLE_BEHAVIOR_ID = "520001"
#: 托管中的控制状态；托管行为归托管 runtime 管，不能在这里释放。
_HOSTING_CONTROL_ID = "520009"


@OnEvent.connect(priority=900)
async def recover_orphaned_active_actions() -> None:
    """把重启后遗留的非托管主动行为退回空闲。"""

    from plugins.xiuxian.game.app import current_game_services

    services = current_game_services()
    database = services.core.database
    player_state = services.core.player_state
    snapshots = await database.scan_state_types((STATE_TYPE,))
    user_ids = tuple({snapshot.address.game_user_id for snapshot in snapshots})
    if not user_ids:
        return

    current = await player_state.current_many(user_ids)
    recovered = 0
    for snapshot in current:
        behavior = snapshot.states.get("行为")
        control = snapshot.states.get("控制")
        if behavior is None or behavior.state_id not in _ACTIVE_BEHAVIOR_IDS:
            continue
        if control is not None and control.state_id == _HOSTING_CONTROL_ID:
            continue
        request_id = f"startup-recover-{snapshot.game_user_id}-{snapshot.version}"
        try:
            plan = await player_state.plan_transition(
                StateTransitionCommand(
                    snapshot.game_user_id,
                    request_id,
                    "行为",
                    _IDLE_BEHAVIOR_ID,
                    {},
                    expected_version=snapshot.version,
                ),
                snapshot=snapshot,
            )
            await database.commit(
                TransactionCommand(
                    snapshot.game_user_id,
                    request_id,
                    "启动恢复:主动活动回空闲",
                    (plan.mutation,),
                    {"原行为": behavior.state_id},
                )
            )
            recovered += 1
        except Exception as error:  # noqa: BLE001 - 单个坏档不能阻止其它玩家恢复
            logger.opt(colors=True, exception=error).warning(
                C.warn("启动恢复主动活动失败")
                + f" user_id={snapshot.game_user_id}"
            )
    if recovered:
        logger.opt(colors=True).success(
            C.ok(f"启动恢复主动活动 {recovered} 人回空闲")
        )


__all__ = ["recover_orphaned_active_actions"]
