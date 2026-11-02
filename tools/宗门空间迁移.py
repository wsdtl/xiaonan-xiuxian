"""把旧宗门实体迁到空间编号/开辟坐标。只跑一次。"""

from __future__ import annotations

import argparse
import asyncio
import shutil
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in __import__("sys").path:
    __import__("sys").path.insert(0, str(ROOT))

from game.core.database import (
    DatabaseService,
    SharedEntityMutation,
    TransactionCommand,
)


async def run(path: Path, apply: bool) -> None:
    db = DatabaseService(path)
    db.initialize()
    try:
        rows = await db.list_shared_entities("宗门")
        changes = []
        for row in rows:
            value = dict(row.value)
            if "空间编号" in value and "开辟坐标" in value:
                continue
            anchor = value.get("入口坐标") or (15, 16)
            value["空间编号"] = str(value.get("名称") or "")
            value["开辟坐标"] = [int(anchor[0]), int(anchor[1])]
            value.pop("洞天编号", None)
            value.pop("入口坐标", None)
            changes.append(
                SharedEntityMutation("宗门", row.entity_id, value, row.version)
            )
        print(f"需迁移宗门 {len(changes)} 个")
        if not apply or not changes:
            return
        backup_root = Path("_输出") / "备份"
        backup_root.mkdir(parents=True, exist_ok=True)
        backup = backup_root / f"game-宗门空间迁移-{datetime.now():%Y%m%d-%H%M%S}.db"
        shutil.copy2(path, backup)
        await db.commit(
            TransactionCommand(
                "system",
                f"宗门空间迁移:{datetime.now().isoformat()}",
                "宗门空间迁移",
                tuple(changes),
                {"宗门": len(changes)},
            )
        )
        print(f"已迁移，备份 {backup}")
    finally:
        db.close()


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--database", default="database/game.db")
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    asyncio.run(run(Path(args.database), args.apply))


if __name__ == "__main__":
    main()
