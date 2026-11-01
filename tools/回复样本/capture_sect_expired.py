import asyncio, pathlib, sys
from datetime import datetime, timedelta, timezone
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2] / "_输出" / "回复样本"))
import harness
from game.core.database import SharedEntityMutation, TransactionCommand
BASE = pathlib.Path(__file__).resolve().parents[2] / "_输出" / "回复样本"
OUT = BASE / "sect-expired-snippet.md"
FENCE = chr(96) * 3

async def expire(services, uid):
    records = await services.core.database.list_shared_entities("宗门战")
    active = [r for r in records if r.value.get("状态") == "待应战"]
    if not active:
        return
    record = max(active, key=lambda r: r.updated_at)
    value = dict(record.value)
    value["过期时间"] = (datetime.now(timezone.utc) - timedelta(seconds=1)).isoformat()
    await services.core.database.commit(TransactionCommand(uid, "返工过期:" + record.entity_id, "返工过期", (SharedEntityMutation("宗门战", record.entity_id, value, record.version),), {}))

async def main():
    services = await harness.build()
    await harness.run("P:返工甲", "宗门战 对手宗 10")
    await expire(services, "P:返工甲")
    result = await harness.run("P:返工乙", "宗门战 接受")
    lines = ["## 24. 战书过期", "", "玩家：P:返工乙　命令：宗门战 接受", "", FENCE + "text"]
    for reply in result.replies:
        lines.append(str(getattr(reply.message, "content", reply.message)))
    lines += [FENCE, ""]
    OUT.write_text("\n".join(lines), encoding="utf-8")
    print("WROTE", OUT)

asyncio.run(main())
