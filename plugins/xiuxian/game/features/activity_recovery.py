"""启动恢复：清理没有进程内 timer 的主动活动。

主动采药/采矿/探险/闭关的到点任务是 asyncio 内存任务；进程重启后任务丢失。
启动时只把仍在这些主动行为、且不处于托管中的玩家转入行为定义的结束状态；不补结算、不补奖励。
托管计划有独立的持久化调度器，由托管 runtime 恢复，不能在这里清掉。
"""

from __future__ import annotations

from launch import logger
from launch.log import C

from plugins.xiuxian.game.core.database import DatabaseService, TransactionCommand
from plugins.xiuxian.game.core.player_state import (
    STATE_KEY,
    STATE_TYPE,
    PlayerStateService,
)

async def recover_orphaned_active_actions(
    database: DatabaseService,
    player_state: PlayerStateService,
    *,
    active_behavior_ids: frozenset[str],
    hosting_control_id: str,
) -> None:
    """把重启后遗留的非托管主动行为转入结束状态。"""

    recovered = 0
    async for batch in database.iter_player_states(STATE_TYPE, STATE_KEY):
        current = player_state.parse_records(batch)
        for snapshot in current:
            behavior = snapshot.states.get("行为")
            control = snapshot.states.get("控制")
            if behavior is None or behavior.state_id not in active_behavior_ids:
                continue
            if control is not None and control.state_id == hosting_control_id:
                continue
            request_id = f"startup-recover-{snapshot.game_user_id}-{snapshot.version}"
            try:
                plan = await player_state.plan_finish_behavior(
                    snapshot.game_user_id, snapshot=snapshot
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
            C.ok(f"启动恢复主动活动 {recovered} 人")
        )


__all__ = ["recover_orphaned_active_actions"]
