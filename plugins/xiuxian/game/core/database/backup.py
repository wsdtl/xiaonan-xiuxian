"""正式资产库的定时备份。

核心逻辑在 `launch.db_backup`——只读源库、用 SQLite backup API 落一致性副本、
校验不过进 `quarantine/`、按时间戳保留最近若干份，这些都只该有一份实现。
这里固定资产库自己的提示语与任务名，免得再抄一遍备份逻辑。
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from pathlib import Path

from launch.db_backup import (
    BACKUP_INTERVAL_SECONDS,
    KEEP_BACKUPS,
    backup_database,
    start_backup as _start_backup,
)


def start_backup(
    source: Path | str, *, validate: Callable[[Path], bool]
) -> asyncio.Task | None:
    """在事件循环里挂资产库的周期备份任务；没有运行中的循环时返回 None。"""

    return _start_backup(
        source,
        validate=validate,
        warn_text="资产库备份失败，主服务继续运行",
        task_name="save-backup",
    )


__all__ = ["BACKUP_INTERVAL_SECONDS", "KEEP_BACKUPS", "backup_database", "start_backup"]
