import asyncio, pathlib, sys
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2] / "_输出" / "回复样本"))
import harness
from launch.adapter.local import dispatch
BASE = pathlib.Path(__file__).resolve().parents[2] / "_输出" / "回复样本"
OUT = BASE / "replay-snippet.md"
FENCE = chr(96) * 3

async def main():
    services = await harness.build()
    await harness.ensure_character(services, "P:返工重放", "返工重放")
    await harness.run("P:返工重放", "探险")
    event = "返工重放:固定结算"
    await dispatch(user_id="P:返工重放", raw_message="结束探险", event_id=event)
    result = await dispatch(user_id="P:返工重放", raw_message="结束探险", event_id=event)
    lines = ["## 17. 旧结算重放", "", "玩家：P:返工重放　命令：结束探险（同一事件）", "", FENCE + "text"]
    for reply in result.replies:
        lines.append(str(getattr(reply.message, "content", reply.message)))
    lines += [FENCE, ""]
    OUT.write_text("\n".join(lines), encoding="utf-8")
    print("WROTE", OUT)

asyncio.run(main())
