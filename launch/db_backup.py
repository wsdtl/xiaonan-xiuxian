"""SQLite 库的一致性备份（框架层）。

资产库与身份库都要「只读源库、用 SQLite backup API 落一份一致性副本」，
核心逻辑只有这一份。差异由调用方注入：

- `validate`：副本要不要归档到 `quarantine/`，由调用方判定；
- `interval_seconds` / `warn_text` / `task_name`：周期与提示语按调用方给。

用法：

    from launch.db_backup import backup_database, start_backup

    path = backup_database(db_path, validate=my_check)
    task = start_backup(db_path, validate=my_check, warn_text="资产库备份失败")
"""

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
BACKUP_DIR_NAME = "backups"
QUARANTINE_DIR_NAME = "quarantine"


def integrity_ok(path: Path | str) -> bool:
    """以只读连接跑 `PRAGMA integrity_check`；异常或非 ok 都算失败。"""

    try:
        with closing(
            sqlite3.connect(f"{Path(path).as_uri()}?mode=ro", uri=True, timeout=5)
        ) as connection:
            row = connection.execute("PRAGMA integrity_check").fetchone()
    except sqlite3.Error:
        return False
    return bool(row) and str(row[0]).lower() == "ok"


def backup_database(
    source: Path | str,
    *,
    validate: Callable[[Path], bool],
    keep: int = KEEP_BACKUPS,
) -> Path | None:
    """复制一份一致性副本；校验不过的进 `quarantine/`，只留最近 `keep` 份。

    源库不存在时返回 None。副本先写成同目录临时文件，校验通过后才换成正式文件名。
    """

    if keep < 1:
        raise ValueError("备份至少保留一份")
    source_path = Path(source).resolve()
    if not source_path.is_file():
        return None
    target_dir = source_path.parent / BACKUP_DIR_NAME
    target_dir.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=target_dir, suffix=".tmp", delete=False) as temporary:
        pending = Path(temporary.name)
    try:
        with closing(
            sqlite3.connect(f"{source_path.as_uri()}?mode=ro", uri=True, timeout=5)
        ) as source_connection, closing(
            sqlite3.connect(pending, timeout=5)
        ) as target_connection:
            source_connection.backup(target_connection)
        archive = target_dir if validate(pending) else target_dir / QUARANTINE_DIR_NAME
        archive.mkdir(exist_ok=True)
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
        target = archive / f"{source_path.stem}-{stamp}.db"
        pending.replace(target)
    finally:
        pending.unlink(missing_ok=True)
    _prune(archive, source_path.stem, keep)
    return target


def start_backup(
    source: Path | str,
    *,
    validate: Callable[[Path], bool],
    keep: int = KEEP_BACKUPS,
    interval_seconds: float = BACKUP_INTERVAL_SECONDS,
    warn_text: str = "数据库备份失败，主服务继续运行",
    task_name: str = "db-backup",
) -> asyncio.Task | None:
    """在事件循环里挂周期备份任务；没有运行中的循环时返回 None。"""

    source_path = Path(source)
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        return None

    async def _run() -> None:
        while True:
            await asyncio.sleep(interval_seconds)
            try:
                await asyncio.to_thread(
                    backup_database, source_path, validate=validate, keep=keep
                )
            except Exception:  # noqa: BLE001 - 备份失败不能拖垮主服务
                logger.opt(colors=True).warning(C.join(C.warn(warn_text)))

    return loop.create_task(_run(), name=task_name)


def _prune(directory: Path, stem: str, keep: int) -> None:
    """同一目录下同名库的备份只留最近 keep 份。"""

    backups = sorted(directory.glob(f"{stem}-*.db"))
    for old in backups[:-keep]:
        old.unlink(missing_ok=True)


__all__ = [
    "BACKUP_DIR_NAME",
    "BACKUP_INTERVAL_SECONDS",
    "KEEP_BACKUPS",
    "QUARANTINE_DIR_NAME",
    "backup_database",
    "integrity_ok",
    "start_backup",
]
