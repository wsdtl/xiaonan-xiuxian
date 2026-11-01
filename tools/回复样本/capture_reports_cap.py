import asyncio, pathlib, sys
from datetime import datetime, timedelta, timezone
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2] / "_输出" / "回复样本"))
import harness
from game.core.database import StateAddress, StateMutation, TransactionCommand
from game.core.exploration import ExplorationStartCommand
BASE = pathlib.Path(__file__).resolve().parents[2] / "_输出" / "回复样本"
OUT = BASE / "reports-cap-snippet.md"
FENCE = chr(96) * 3

async def heal(services, uid, tag):
    snap = await services.core.database.get(StateAddress(uid, "character", "main"))
    value = dict(snap.value)
    res = dict(value.get("资源") or {})
    for key in ("血气", "精神", "神魂"):
        maximum = float(dict(value.get("属性") or {}).get(f"{key}上限") or 0)
        if maximum > 0:
            res[key] = maximum
    value["资源"] = res
    await services.core.database.commit(TransactionCommand(uid, f"测试恢复:{uid}:{tag}", "测试恢复", (StateMutation(uid, "character", "main", value, snap.version),), {}))


async def main():
    services = await harness.build()
    for uid, name in (("P:报队甲", "报队甲"), ("P:报队乙", "报队乙")):
        await harness.ensure_character(services, uid, name)
    await services.core.team.invite("P:报队甲", "P:报队乙", "报队邀")
    await services.core.team.accept("P:报队乙", "报队接")
    for i in range(6):
        await heal(services, "P:报队甲", i)
        await heal(services, "P:报队乙", i)
        await services.core.exploration.start(ExplorationStartCommand("P:报队甲", f"报队战{i}", ("P:报队甲", "P:报队乙"), started_at=datetime.now(timezone.utc) - timedelta(minutes=2)))
        await harness.run("P:报队甲", "结束探险")
    result = await harness.run("P:报队甲", "战报")
    lines = ["## 5. 组队五条上限", "", "玩家：P:报队甲　命令：战报", "", FENCE + "text"]
    for reply in result.replies:
        lines.append(str(getattr(reply.message, "content", reply.message)))
    lines += [FENCE, ""]
    OUT.write_text("\n".join(lines), encoding="utf-8")
    print("WROTE", OUT)

asyncio.run(main())
