"""辅助路由身份库的周期备份。

身份库归辅助路由自己所有，备份也跟自己的生命周期走：服务启动时挂后台任务，
每 6 小时用 SQLite backup API 落一份一致性副本，保留最近 14 份。
测试模式（GAME_TEST_MODE=1）和临时路径不备份；备份失败只记日志，不影响主服务。
"""

from __future__ import annotations

import asyncio
import os
import tempfile
from pathlib import Path

from launch import C, logger
from launch.config import config
from launch.db_backup import (
    BACKUP_INTERVAL_SECONDS,
    KEEP_BACKUPS,
    backup_database as _backup_database,
    integrity_ok,
    start_backup as _start_backup,
)


def _temporary_roots() -> tuple[Path, ...]:
    """自动备份要跳过的临时根：系统临时目录与项目测试目录。"""

    roots: list[Path] = []
    project_root = config.base_dir.resolve()
    for candidate in (Path(tempfile.gettempdir()), project_root / "_输出" / "临时"):
        try:
            resolved = candidate.resolve()
        except OSError:
            continue
        # 某些测试/宿主会把 TEMP 指到项目根；此时项目根不能当临时目录，
        # 否则正式身份库会被误判成测试路径而永远不备份。
        if resolved == project_root:
            continue
        roots.append(resolved)
    return tuple(roots)


def should_backup(source: Path | str) -> bool:
    """自动备份是否应该运行：测试模式与临时路径都跳过。"""

    if os.environ.get("GAME_TEST_MODE") == "1":
        return False
    try:
        resolved = Path(source).expanduser().resolve()
    except OSError:
        return False
    for root in _temporary_roots():
        try:
            resolved.relative_to(root)
        except ValueError:
            continue
        return False
    return True


def backup_database(source: Path | str, *, keep: int = KEEP_BACKUPS) -> Path | None:
    """用 SQLite backup API 复制身份库；源库不存在时返回 None。

    复制件先写同目录临时文件，复制完成并自查通过后才换成正式文件名；
    旧备份按时间戳保留最近 keep 份。核心逻辑在 `launch.db_backup`。
    """

    return _backup_database(source, validate=integrity_ok, keep=keep)


def start_backup(source: Path | str, *, keep: int = KEEP_BACKUPS) -> asyncio.Task | None:
    """在事件循环里挂周期备份任务；跳过条件成立或没有循环时返回 None。"""

    if not should_backup(source):
        return None
    return _start_backup(
        source,
        validate=integrity_ok,
        keep=keep,
        warn_text="辅助路由身份库备份失败，主服务继续运行",
        task_name="assist-router-backup",
    )


async def stop_backup(task: asyncio.Task | None) -> None:
    """取消周期备份任务；任务不存在或已结束时直接返回。"""

    if task is None or task.done():
        return
    task.cancel()
    try:
        await task
    except asyncio.CancelledError:
        pass
    except Exception:  # noqa: BLE001 - 关闭阶段不能因备份失败中断
        logger.opt(colors=True).warning(
            C.join(C.warn("辅助路由身份库备份任务退出失败"))
        )


__all__ = [
    "BACKUP_INTERVAL_SECONDS",
    "KEEP_BACKUPS",
    "backup_database",
    "should_backup",
    "start_backup",
    "stop_backup",
]
