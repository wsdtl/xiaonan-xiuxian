"""天道后台生命周期注册。"""

from __future__ import annotations


from game.app import current_game_services
from launch import C, OnEvent, Scheduler, logger
from launch.message_events import subscribe_message_events, unsubscribe_message_events

from .console import service


@Scheduler.job("interval", minutes=30, id="cleanup_runtime_logs")
async def cleanup_runtime_logs() -> None:
    """清理消息流水，并让游戏本体自带的保留任务跑一次。"""

    try:
        service.cleanup()
    except Exception as error:  # noqa: BLE001 - 后台清理失败不能挡住核心保留
        logger.warning(f"消息流水清理失败：{type(error).__name__}: {error}")
    try:
        report = await current_game_services().features.maintenance.run_due()
    except Exception as error:  # noqa: BLE001 - 定时任务不能顶掉服务
        logger.warning(f"历史数据保留任务失败：{type(error).__name__}: {error}")
        return
    if report.receipts or report.activity_keys:
        logger.info(
            "历史数据保留："
            f"回执 {report.receipts} 条、活动键 {report.activity_keys} 条"
        )


@OnEvent.connect(priority=180)
async def start_heavenly_dao_console() -> None:
    if not service.auth.configured:
        logger.opt(colors=True).info(C.warn("天道后台未配置密码，消息服务保持关闭"))
        return
    await service.start()
    subscribe_message_events(service.handle_event)
    logger.opt(colors=True).info(C.ok("天道后台消息服务已启动"))


@OnEvent.disconnect(priority=180)
async def stop_heavenly_dao_console() -> None:
    unsubscribe_message_events(service.handle_event)
    await service.shutdown()
    logger.opt(colors=True).info(C.warn("天道后台消息服务已关闭"))


__all__ = []
