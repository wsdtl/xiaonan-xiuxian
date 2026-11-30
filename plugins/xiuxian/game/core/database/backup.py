"""正式资产库的定时备份：只读源库，用 SQLite backup API 落一份一致性副本。"""

from __future__ import annotations

import asyncio
import sqlite3
from collections.abc import Callable
from contextlib import closing
from datetime import datetime
from pathlib import Path
from tempfile import NamedTemporaryFile

from launch import C, logger

BACKUP_INTERVAL_SECONDS = 6 * 3600
KEEP_BACKUPS = 14


def backup_database(
    source: Path | str, *, validate: Callable[[Path], bool], keep: int = KEEP_BACKUPS
) -> Path | None:
    """复制并校验资产库，异常副本进入独立目录。"""

    if keep < 1:
        raise ValueError("备份至少保留一份")
    source_path = Path(source).resolve()
    if not source_path.is_file():
        return None
    target_dir = source_path.parent / "backups"
    target_dir.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=target_dir, suffix=".tmp", delete=False) as temporary:
        pending = Path(temporary.name)
    try:
        with closing(sqlite3.connect(
            f"{source_path.as_uri()}?mode=ro", uri=True, timeout=5
        )) as source_connection, closing(sqlite3.connect(pending, timeout=5)) as target_connection:
            source_connection.backup(target_connection)
        archive = target_dir if validate(pending) else target_dir / "quarantine"
        archive.mkdir(exist_ok=True)
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
        target = archive / f"{source_path.stem}-{stamp}.db"
        pending.replace(target)
    finally:
        pending.unlink(missing_ok=True)
    backups = sorted(archive.glob(f"{source_path.stem}-*.db"))
    for old in backups[:-keep]:
        old.unlink(missing_ok=True)
    return target


def start_backup(
    source: Path | str, *, validate: Callable[[Path], bool]
) -> asyncio.Task | None:
    """在事件循环里挂一个后台备份任务；没有运行中的循环时返回 None。"""

    source_path = Path(source)
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        return None

    async def _run() -> None:
        while True:
            await asyncio.sleep(BACKUP_INTERVAL_SECONDS)
            try:
                await asyncio.to_thread(backup_database, source_path, validate=validate)
            except Exception:  # noqa: BLE001 - 备份失败不能拖垮主服务
                logger.opt(colors=True).warning(
                    C.join(C.warn("资产库备份失败，主服务继续运行"))
                )

    return loop.create_task(_run(), name="save-backup")


__all__ = ["BACKUP_INTERVAL_SECONDS", "KEEP_BACKUPS", "backup_database", "start_backup"]
