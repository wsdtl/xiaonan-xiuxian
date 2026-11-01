"""一次性迁移历史闭关结算：补齐血气上限、精神上限、神魂、神魂上限。

历史结算产生于神魂字段加入之前，缺字段无法按当前契约读取。
本脚本只改 player_state 里的 retreat_settlement，不动其它状态；
默认 dry-run，加 --apply 才写库，并在写前备份。

    .venv/Scripts/python.exe -X utf8 tools/维护/迁移闭关结算资源.py
    .venv/Scripts/python.exe -X utf8 tools/维护/迁移闭关结算资源.py --apply
"""

from __future__ import annotations

import argparse
import json
import sqlite3
import shutil
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DB = ROOT / "database" / "game.db"
BACKUP = ROOT / "_输出" / "备份" / "game.db.before_retreat_resource_migration"


def _fill(row: dict[str, object]) -> bool:
    changed = False
    health = float(row.get("血气") or 0)
    spirit = float(row.get("精神") or 0)
    if "血气上限" not in row:
        row["血气上限"] = max(health, 1.0)
        changed = True
    if "精神上限" not in row:
        row["精神上限"] = max(spirit, 1.0)
        changed = True
    if "神魂" not in row:
        row["神魂"] = 0.0
        changed = True
    if "神魂上限" not in row:
        row["神魂上限"] = max(float(row.get("神魂") or 0), 1.0)
        changed = True
    return changed


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    if not DB.exists():
        raise SystemExit(f"数据库不存在：{DB}")
    if args.apply:
        BACKUP.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(DB, BACKUP)

    connection = sqlite3.connect(DB)
    changed_rows = 0
    changed_characters = 0
    try:
        now = datetime.now(UTC).isoformat()
        records = list(
            connection.execute("select user_id, state_json, version from player_state")
        )
        for user_id, state_json, version in records:
            state = json.loads(state_json)
            dirty = False
            for key, holder in state.items():
                if not key.startswith("retreat_settlement/"):
                    continue
                value = holder.get("value", {})
                for result in value.get("用户结果", []):
                    for row in result.get("角色", []):
                        if _fill(row):
                            dirty = True
                            changed_characters += 1
            if not dirty:
                continue
            changed_rows += 1
            if args.apply:
                connection.execute(
                    "update player_state set state_json=?, version=?, updated_at=? "
                    "where user_id=?",
                    (json.dumps(state, ensure_ascii=False), version + 1, now, user_id),
                )
        if args.apply:
            connection.commit()
    finally:
        connection.close()
    print(f"结算记录：{changed_rows}，角色行：{changed_characters}")
    print("已写库" if args.apply else "dry-run，未写库")
    if args.apply:
        print(f"备份：{BACKUP}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
