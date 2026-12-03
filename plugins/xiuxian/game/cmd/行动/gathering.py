"""采集命令共用编排：推送、继续按钮、错误页与渲染（采药、采矿共用）。"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from datetime import datetime

from plugins.xiuxian.game.app import current_game_services
from plugins.xiuxian.game.features._gathering import GatheringFeature, GatheringFeatureError
from launch import logger
from launch.adapter import MessageContext, ReplyTarget
from plugins.xiuxian.game.paths import current
from message import Header
from plugins.xiuxian.game.features._gathering import GatheringFailure, GatheringUnknown

from ..access_guard import is_hosting
from ..message_dispatch import build_player_markdown, send_player_markdown, send_player_message
from ..system_dispatch import send_system_message
from .timing import wait_until
from . import gathering_reply as reply

#: 到点推送用的后台任务；持有强引用，避免被 GC 提前回收。
_TASKS: set[asyncio.Task] = set()


@dataclass(frozen=True)
class GatheringCommandBinding:
    """一套采集命令除命令词/帮助外的可配项。"""

    kind: str
    feature_attr: str
    sticker: str


async def _push_result(
    binding: GatheringCommandBinding,
    feature: GatheringFeature,
    game_user_id: str,
    request_id: str,
    target: ReplyTarget,
    ends_at: datetime,
    session_id: str,
) -> None:
    """到点结算并主动推送结果页；进程重启丢掉任务时，玩家再发命令仍可手动结束。"""

    try:
        await wait_until(ends_at)
        settlement = await feature.settle(
            game_user_id,
            f"{request_id}:到点",
            now=ends_at,
            expected_session_id=session_id,
        )
        message = build_player_markdown(
            reply.settlement_values(feature, settlement),
            "采集-结束",
            Header(enabled=False),
        )
        await send_system_message(
            message,
            target,
            request_id=f"{request_id}:到点",
            proactive=True,
        )
    except Exception:  # noqa: BLE001 - 推送失败不拖垮命令
        logger.exception("采集到点结算或推送失败")


def _schedule(
    binding: GatheringCommandBinding,
    feature: GatheringFeature,
    game_user_id: str,
    request_id: str,
    target: ReplyTarget,
    ends_at: datetime,
    session_id: str,
) -> None:
    task = asyncio.create_task(
        _push_result(
            binding, feature, game_user_id, request_id, target, ends_at, session_id
        )
    )
    _TASKS.add(task)
    task.add_done_callback(_TASKS.discard)


async def render(
    binding: GatheringCommandBinding,
    game_user_id: str,
    message_context: MessageContext,
    *,
    exiting: bool,
) -> None:
    services = current_game_services()
    feature = getattr(services.features, binding.feature_attr)
    kind = binding.kind
    # 托管与主动是两条路：托管只发开始页，不发表情、不发倒计时、不起到点推送，
    # 开始时也不参与主动保底（use_pity=False，读写都不碰保底状态）。
    hosting = await is_hosting(game_user_id)
    try:
        execution_guard = None
        if hosting and not exiting:
            execution_guard = await services.features.tuoguan.plan_execution_guard(
                game_user_id=game_user_id,
                request_id=message_context.request_id,
                activity=binding.kind,
                phase="start",
            )
        entry = await (
            feature.exit(game_user_id, message_context.request_id)
            if exiting
            else feature.enter_bare(
                game_user_id, message_context.request_id,
                use_pity=not hosting, execution_guard=execution_guard,
            )
        )
    except GatheringFeatureError as exc:
        failure = exc if isinstance(exc, GatheringFailure) else GatheringUnknown(kind)
        if isinstance(failure, GatheringUnknown):
            logger.exception("采集操作失败: 用户 {} 请求 {}", game_user_id, message_context.request_id)
        await send_player_markdown(
            {"原因": failure.text()},
            exit_key="采集-失败",
        )
        return
    if entry.kind == "started" and entry.started is not None:
        if hosting:
            await send_player_markdown(
                reply.started_values(entry.started, entry.started.maximum_ends_at),
                exit_key="采集-开始",
            )
            return
        # 主动触发：先甩表情，再报倒计时与保底，到点主动推结果页（下面挂「继续<命令>」）。
        started = entry.started
        # 到点 = 开始时间 + 主动秒数；整场结束时间是几百轮的托管时长，不能拿来当主动计时。
        ends_at = feature.active_ends_at(started)
        try:
            try:
                await send_player_message(
                    build_player_markdown(
                        {"图片": current().static_dir / binding.sticker.removeprefix("static/")},
                        "活动-开场", Header(enabled=False),
                    )
                )
            except Exception:  # noqa: BLE001 - 图片失败不挡倒计时与到点推送
                pass
            await send_player_markdown(
                reply.countdown_values(started),
                exit_key="采集-倒计时",
                header=Header(enabled=False),
            )
        finally:
            _schedule(
                binding,
                feature,
                game_user_id,
                message_context.request_id,
                message_context.reply_target,
                ends_at,
                started.session_id,
            )
    elif entry.kind == "progress" and entry.progress is not None:
        values = reply.progress_values(feature, entry.progress, hosting=hosting)
        await send_player_markdown(
            values,
            exit_key="采集-进行中",
        )
    elif entry.kind == "settlement" and entry.settlement is not None:
        await send_player_markdown(
            reply.settlement_values(feature, entry.settlement),
            exit_key="采集-结束",
        )


__all__ = ["GatheringCommandBinding", "render"]
