"""一次性清理宗门旧数据：灵藏、万珍殿、宗门战与个人贡献。

默认只统计，不写库；加 --apply 才会在备份后执行。
"""

from __future__ import annotations

import argparse
import asyncio
import shutil
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from game.core.database import DatabaseService, StateAddress, StateMutation, SharedEntityMutation, TransactionCommand


OLD_SHARED_TYPES = ("宗门灵藏", "宗门万珍殿", "宗门战")


def _backup(path: Path) -> Path:
    root = Path("_输出") / "备份"
    root.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    target = root / f"game-宗门旧数据-{stamp}.db"
    shutil.copy2(path, target)
    for suffix in ("-wal", "-shm"):
        side = Path(str(path) + suffix)
        if side.exists():
            shutil.copy2(side, Path(str(target) + suffix))
    return target


async def _run(path: Path, apply: bool) -> None:
    database = DatabaseService(path)
    database.initialize()
    try:
        shared = []
        for entity_type in OLD_SHARED_TYPES:
            shared.extend(await database.list_shared_entities(entity_type))
        characters = []
        for user_id, _ in await database.list_state_values("character", "main"):
            snapshot = await database.get(StateAddress(user_id, "character", "main"))
            if snapshot is not None:
                characters.append(snapshot)
        contributions = [
            snapshot for snapshot in characters
            if int(snapshot.value.get("宗门贡献") or 0) > 0
        ]
        print(f"旧共享实体 {len(shared)} 条；有贡献的人物 {len(contributions)} 人")
        if not apply:
            return
        backup = _backup(path)
        print(f"已备份到 {backup}")
        operations = [
            SharedEntityMutation(record.entity_type, record.entity_id, None, record.version)
            for record in shared
        ]
        for snapshot in contributions:
            value = dict(snapshot.value)
            value["宗门贡献"] = 0
            operations.append(
                StateMutation(
                    snapshot.address.user_id,
                    snapshot.address.state_type,
                    snapshot.address.state_key,
                    value,
                    snapshot.version,
                )
            )
        if operations:
            await database.commit(
                TransactionCommand(
                    "system",
                    f"宗门旧数据清理:{datetime.now().isoformat()}",
                    "宗门旧数据清理",
                    tuple(operations),
                    {"实体": len(shared), "人物": len(contributions)},
                )
            )
        print("清理完成")
    finally:
        database.close()


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--database", default="database/game.db")
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    asyncio.run(_run(Path(args.database), args.apply))


if __name__ == "__main__":
    main()
